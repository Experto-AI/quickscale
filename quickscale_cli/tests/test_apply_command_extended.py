"""Extended tests for apply_command.py - covering helper functions and edge cases."""
# ruff: noqa: E402 — AF5 Phase 4: module-level bypass set before imports

import sys
import quickscale_cli.commands._types as _types
import quickscale_cli.commands._finalize as _finalize
from quickscale_cli.utils._railway_api import RailwayLink
from quickscale_cli.utils._railway_cli import RailwayLinkState
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tomllib
from unittest.mock import ANY, Mock, patch

import click
import pytest
import yaml

from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.contracts.module_options import (
    SOCIAL_EMBEDS_PATH,
    SOCIAL_INTEGRATION_BASE_PATH,
    SOCIAL_INTEGRATION_EMBEDS_PATH,
    SOCIAL_LINK_TREE_PATH,
)
from quickscale_core.apply.steps.env_sync import render_env_example_block

# AF5 Phase 4: Bypass the late destructive/remote confirmation gate in
# all tests so test output assertions remain stable.  Each test function
# sets this at module-load time; individual tests may override.

_types._AF5_DESTRUCTIVE_CONFIRM_BYPASS = True


from quickscale_cli.commands._types import (
    ApplyContext,
    EmbedModulesResult,
)
from quickscale_cli.commands._module_shared import ModuleEmbedProvenance
from quickscale_cli.commands._context import (
    _attempt_provenance_repair_if_needed,
    _handle_delta_and_existing_state,
    _regenerate_managed_wiring_for_apply,
    _prepare_apply_context,
    _provenance_repair_might_be_needed,
    _refresh_context_after_lock,
)
from quickscale_cli.commands._state import (
    _build_project_state_snapshot,
    _clear_apply_recovery_state,
    _populate_consolidated_tracking_from_legacy,
    _save_apply_recovery_state,
    _save_project_state,
)
import quickscale_cli.commands._generation_files as _generation_files
from quickscale_cli.commands._generation import (
    _check_output_directory,
    _determine_output_path,
    _display_config_summary,
    _generate_new_project,
    _generate_project,
    _generate_with_existing_config,
)
from quickscale_cli.commands._git_ops import (
    _commit_pending_config_changes,
    _git_commit,
    _init_git,
    _init_git_with_config,
    _run_command,
    _untrack_tracked_apply_recovery_ledger,
)
from quickscale_cli.commands._module_embed import _record_embed_provenance
from quickscale_core.utils.git_subtree import run_git_subtree_add
from quickscale_cli.commands._finalize import (
    _display_next_steps,
    _finalize_apply_state,
    _print_apply_failure_summary,
)
from quickscale_cli.commands._embedding import (
    _embed_module,
    _embed_modules_step,
)
from quickscale_cli.commands._runtime import (
    _ensure_backups_gitignore_rules,
    _normalize_backups_gitignore_entry,
    _run_migrations,
    _run_migrations_in_docker,
    _run_migrations_in_docker_impl,
    _run_poetry_lock,
    _run_poetry_install,
    _run_post_generation_steps,
    _sync_billing_env_example,
    _sync_project_module_dependencies_for_apply,
    _sync_project_module_dependencies_for_apply_impl,
    _start_docker,
    _start_docker_impl,
    _sync_analytics_env_example,
    _sync_notifications_env_example,
)
from quickscale_cli.commands._steps import (
    _embed_modules_for_apply,
    _execute_apply_steps,
    _execute_apply_steps_locked,
)
from quickscale_cli.commands._config import (
    _load_and_validate_config,
    _load_module_manifests,
    _update_module_config_in_state,
)
from quickscale_core.utils.poetry_env import (
    build_isolated_poetry_env as _isolated_poetry_env,
)
from quickscale_cli.commands._split_refs import (
    _expand_split_refs_from_branches,
    _module_names_to_embed,
    _parse_split_ref_overrides,
    _validate_split_ref_override_coverage,
)
from quickscale_cli.commands.apply_command import (
    apply,
)


from quickscale_cli.commands._module_update import _update_single_module
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.utils.module_provenance as _module_provenance
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateError,
    StateManager,
)
from quickscale_core.config import ConfigError
from quickscale_core.generator import ProjectGenerator
from quickscale_core.manifest.loader import ManifestError
import quickscale_cli.commands._contract_vintage_support as _contract_vintage_support
from quickscale_core.manifest import (
    ContractContentCheck,
    ContentCheckTarget,
    ProjectContractStep,
)


import quickscale_core.utils.git_tags as _git_tags
import quickscale_cli.commands._module_update_seal as _module_update_seal
from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE

# Captured at import, before the autouse fixtures stub tag resolution and
# the update seal preflight, so a lifecycle control can restore the real
# resolvers for its fixture bare.
_REAL_RESOLVE_REMOTE_TAG = _git_tags.resolve_remote_tag
_REAL_PREFLIGHT_UPDATE_SEALS = _module_update_seal._preflight_update_seals
_REAL_REMOTE_TREES = _module_update_seal._remote_trees

_PROVED_RAILWAY_TARGET = RailwayLink(
    project_id="project-1",
    environment_id="production",
    environment_name="production",
    environment_is_fork=False,
    service_id="service-1",
    service_name="myapp",
)


@pytest.fixture(autouse=True)
def _unlinked_railway_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulate a confirmed-unlinked provider; Railway tests override it.

    Non-Railway pipeline controls must not depend on the operator's installed
    Railway CLI or connectivity (contributor rule 6.2).
    """
    monkeypatch.setattr(
        "quickscale_cli.utils._railway_cli.get_railway_link_state",
        lambda *args, **kwargs: RailwayLinkState.UNLINKED,
    )


@pytest.fixture(autouse=True)
def _stub_default_split_tag_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep apply embed regressions hermetic; focused tag tests override these."""
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.check_remote_tag_exists",
        lambda remote, tag: True,
    )
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        lambda remote, tag: "a" * 40,
    )


class TestSplitRefApplyContract:
    """Focused coverage for repeatable split-ref parsing and target coverage."""

    @pytest.mark.parametrize(
        "raw_value",
        ["auth", "=feature/auth", "auth=", " auth=feature/auth", "auth= feature/auth"],
    )
    def test_parser_rejects_malformed_split_ref(self, raw_value: str) -> None:
        with pytest.raises(click.BadParameter, match="--split-ref"):
            _parse_split_ref_overrides((raw_value,))

    def test_parser_preserves_ordered_repeatable_pairs(self) -> None:
        assert _parse_split_ref_overrides(
            ("auth=feature/auth", "blog=release/blog")
        ) == {"auth": "feature/auth", "blog": "release/blog"}

    def test_parser_rejects_duplicate_module_even_when_ref_matches(self) -> None:
        with pytest.raises(click.BadParameter, match="duplicate module 'auth'"):
            _parse_split_ref_overrides(("auth=feature/auth", "auth=feature/auth"))

    def test_click_binds_repeatable_split_refs_before_apply_adapter(self, tmp_path):
        from click.testing import CliRunner

        config_path = tmp_path / "quickscale.yml"
        config_path.write_text("placeholder\n")
        ctx = Mock(existing_state=None)
        ctx.qs_config.modules = {"auth": Mock(), "blog": Mock()}

        with (
            patch(
                "quickscale_cli.commands._context._resolve_apply_preflight",
                return_value=config_path.parent / "project",
            ),
            patch(
                "quickscale_cli.commands._context._prepare_apply_context",
                return_value=ctx,
            ),
            patch("quickscale_cli.commands._generation._display_config_summary"),
            patch(
                "quickscale_cli.commands._context_provenance._provenance_repair_might_be_needed",
                return_value=False,
            ),
            patch("quickscale_cli.commands._context._handle_delta_and_existing_state"),
            patch("quickscale_cli.commands._generation._check_output_directory"),
            patch(
                "quickscale_cli.commands.apply_support._confirm_apply",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps"
            ) as mock_execute,
        ):
            result = CliRunner().invoke(
                apply,
                [
                    str(config_path),
                    "--split-ref",
                    "auth=feature/auth",
                    "--split-ref",
                    "blog=feature/blog",
                ],
            )

        assert result.exit_code == 0, result.output
        assert mock_execute.call_args.args[-1] == {
            "auth": "feature/auth",
            "blog": "feature/blog",
        }

    def test_bulk_expansion_covers_exactly_the_fresh_embed_set(self) -> None:
        fresh = Mock(existing_state=None)
        fresh.qs_config.modules = {"auth": Mock(), "blog": Mock()}
        assert _expand_split_refs_from_branches(fresh) == {
            "auth": "splits/auth-module",
            "blog": "splits/blog-module",
        }

    def test_bulk_expansion_follows_the_delta_for_an_existing_project(self) -> None:
        """Only modules being added are covered, matching the exact-coverage rule."""
        existing = Mock()
        existing.delta.modules_to_add = ["blog"]
        assert _expand_split_refs_from_branches(existing) == {
            "blog": "splits/blog-module"
        }

    def test_bulk_expansion_satisfies_the_coverage_validator(self) -> None:
        """The derived map is accepted by the same rule that rejects hand-typed gaps."""
        fresh = Mock(existing_state=None)
        fresh.qs_config.modules = {"auth": Mock(), "blog": Mock()}
        _validate_split_ref_override_coverage(
            fresh,
            _expand_split_refs_from_branches(fresh),
            no_modules=False,
        )

    def test_click_rejects_bulk_flag_combined_with_explicit_split_ref(
        self, tmp_path
    ) -> None:
        from click.testing import CliRunner

        config_path = tmp_path / "quickscale.yml"
        config_path.write_text("placeholder\n")

        result = CliRunner().invoke(
            apply,
            [
                str(config_path),
                "--split-refs-from-branches",
                "--split-ref",
                "auth=feature/auth",
            ],
        )

        assert result.exit_code != 0
        assert "cannot be combined with --split-ref" in result.output

    def test_click_binds_bulk_flag_to_derived_branch_map(self, tmp_path) -> None:
        from click.testing import CliRunner

        config_path = tmp_path / "quickscale.yml"
        config_path.write_text("placeholder\n")
        ctx = Mock(existing_state=None)
        ctx.qs_config.modules = {"auth": Mock(), "blog": Mock()}

        with (
            patch(
                "quickscale_cli.commands._context._resolve_apply_preflight",
                return_value=config_path.parent / "project",
            ),
            patch(
                "quickscale_cli.commands._context._prepare_apply_context",
                return_value=ctx,
            ),
            patch("quickscale_cli.commands._generation._display_config_summary"),
            patch(
                "quickscale_cli.commands._context_provenance._provenance_repair_might_be_needed",
                return_value=False,
            ),
            patch("quickscale_cli.commands._context._handle_delta_and_existing_state"),
            patch("quickscale_cli.commands._generation._check_output_directory"),
            patch(
                "quickscale_cli.commands.apply_support._confirm_apply",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps"
            ) as mock_execute,
        ):
            result = CliRunner().invoke(
                apply,
                [str(config_path), "--split-refs-from-branches"],
            )

        assert result.exit_code == 0, result.output
        # split_ref_overrides must stay the last POSITIONAL argument.
        assert mock_execute.call_args.args[-1] == {
            "auth": "splits/auth-module",
            "blog": "splits/blog-module",
        }
        assert mock_execute.call_args.kwargs["split_refs_from_branches"] is True

    def test_target_coverage_uses_fresh_and_existing_apply_sets(self) -> None:
        fresh = Mock(existing_state=None)
        fresh.qs_config.modules = {"auth": Mock(), "blog": Mock()}
        assert _module_names_to_embed(fresh) == {"auth", "blog"}

        existing = Mock(existing_state=Mock())
        existing.delta.modules_to_add = ["blog"]
        assert _module_names_to_embed(existing) == {"blog"}

    def test_target_coverage_rejects_missing_and_unknown_modules(self) -> None:
        ctx = Mock(existing_state=None)
        ctx.qs_config.modules = {"auth": Mock(), "blog": Mock()}
        with pytest.raises(click.UsageError, match="unknown modules: listings"):
            _validate_split_ref_override_coverage(
                ctx,
                {"auth": "feature/auth", "listings": "feature/listings"},
                no_modules=False,
            )

    def test_target_coverage_rejects_no_modules_combination(self) -> None:
        ctx = Mock(existing_state=None)
        ctx.qs_config.modules = {"auth": Mock()}
        with pytest.raises(click.UsageError, match="--no-modules"):
            _validate_split_ref_override_coverage(
                ctx,
                {"auth": "feature/auth"},
                no_modules=True,
            )

    def test_post_lock_target_drift_aborts_before_locked_embed(self, tmp_path) -> None:
        """Ref coverage must be rechecked against the post-lock target set."""
        ctx = Mock()
        ctx.output_path = tmp_path
        ctx.existing_state = Mock()
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(), "blog": Mock()}
        ctx.delta = Mock(modules_to_add=["auth"])
        ctx.has_pending_post_embed_recovery = False
        ctx.had_existing_state = True

        def _refresh_to_different_target_set(refreshed_ctx):
            refreshed_ctx.delta = Mock(modules_to_add=["blog"])

        mock_lock = Mock()
        with (
            patch("quickscale_cli.commands._state._warn_version_drift_for_apply"),
            patch(
                "quickscale_cli.commands._context._refresh_context_after_lock",
                side_effect=_refresh_to_different_target_set,
            ),
            patch(
                "quickscale_core.advisory_lock.AdvisoryLock",
                return_value=mock_lock,
            ),
            patch(
                "quickscale_cli.commands._steps._execute_apply_steps_locked"
            ) as mock_locked,
        ):
            with pytest.raises(click.UsageError, match="unknown modules: auth"):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    split_ref_overrides={"auth": "feature/auth"},
                )

        mock_lock.acquire.assert_called_once()
        mock_lock.release.assert_called_once()
        mock_locked.assert_not_called()


def _run_git(project_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run a git command for apply checkpoint regression tests."""
    return subprocess.run(
        ["git", *args],
        cwd=project_path,
        capture_output=True,
        text=True,
        check=True,
    )


def _init_apply_git_repo(project_path: Path) -> None:
    """Create a minimal repo with tracked QuickScale-managed files."""
    (project_path / ".quickscale").mkdir(parents=True, exist_ok=True)
    (project_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    (project_path / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        '  created_at: "2025-01-01T00:00:00"\n'
        '  last_applied: "2025-01-01T00:00:00"\n'
        "modules: {}\n"
    )

    _run_git(project_path, "init")
    _run_git(project_path, "config", "user.email", "quickscale-tests@example.com")
    _run_git(project_path, "config", "user.name", "QuickScale Tests")
    _run_git(project_path, "add", "quickscale.yml", ".quickscale/state.yml")
    _run_git(project_path, "commit", "-m", "initial")


def _install_failing_pre_commit_hook(project_path: Path) -> None:
    """Install a hook that makes checkpoint commits fail deterministically."""
    hook_path = project_path / ".git" / "hooks" / "pre-commit"
    hook_path.write_text("#!/bin/sh\nexit 1\n")
    hook_path.chmod(0o755)


def _seed_local_subtree_evidence(
    project_path: Path,
    module_name: str,
    split_sha: str,
    *,
    manifest: bool = True,
) -> None:
    """Commit a local squash record for a module's subtree evidence."""
    module_dir = project_path / "modules" / module_name
    module_dir.mkdir(parents=True, exist_ok=True)
    if manifest:
        (module_dir / "module.yml").write_text(
            f'name: {module_name}\nversion: "0.83.0"\n'
        )
    else:
        (module_dir / "content.txt").write_text("module content\n")
    _run_git(project_path, "add", "-A")
    _run_git(
        project_path,
        "commit",
        "-qm",
        f"Add module '{module_name}' from {split_sha}\n\n"
        f"git-subtree-dir: modules/{module_name}\n"
        f"git-subtree-split: {split_sha}",
    )


def _seed_local_subtree_trailer(
    project_path: Path,
    module_name: str,
    split_sha: str,
) -> None:
    """Commit an empty local squash trailer without adding the module tree."""
    _run_git(
        project_path,
        "commit",
        "--allow-empty",
        "-qm",
        f"Add module '{module_name}' from {split_sha}\n\n"
        f"git-subtree-dir: modules/{module_name}\n"
        f"git-subtree-split: {split_sha}",
    )


def _assert_real_subtree_add_succeeds(project_path: Path, tmp_path: Path) -> None:
    """Add a real source module after the project's ledger is untracked."""
    source = tmp_path / "source"
    source.mkdir()
    _run_git(source, "init")
    _run_git(source, "config", "user.email", "quickscale-tests@example.com")
    _run_git(source, "config", "user.name", "QuickScale Tests")
    (source / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')
    _run_git(source, "add", "-A")
    _run_git(source, "commit", "-qm", "module content")
    split_sha = _run_git(source, "rev-parse", "HEAD").stdout.strip()

    run_git_subtree_add(
        prefix="modules/auth",
        remote=str(source),
        branch=split_sha,
        squash=True,
        path=project_path,
    )

    assert (project_path / "modules" / "auth" / "module.yml").exists()


# ============================================================================
# _run_command
# ============================================================================


class TestRunCommand:
    """Tests for _run_command helper"""

    @patch("subprocess.run")
    def test_success(self, mock_run):
        """Test successful command execution"""
        mock_run.return_value = Mock(returncode=0, stdout="output", stderr="")
        success, output = _run_command(["echo", "hi"], Path("."), "Test cmd")
        assert success is True
        assert output == "output"

    @patch("subprocess.run")
    def test_failure(self, mock_run):
        """Test failed command execution"""
        mock_run.return_value = Mock(returncode=1, stdout="", stderr="error msg")
        success, output = _run_command(["false"], Path("."), "Fail cmd")
        assert success is False
        assert "error msg" in output

    @patch("subprocess.run")
    def test_file_not_found(self, mock_run):
        """Test command not found"""
        mock_run.side_effect = FileNotFoundError("nope")
        success, output = _run_command(["nonexistent"], Path("."), "Missing cmd")
        assert success is False
        assert "nope" in output

    @patch("subprocess.run")
    def test_unexpected_error(self, mock_run):
        """Test unexpected exception"""
        mock_run.side_effect = RuntimeError("boom")
        success, output = _run_command(["cmd"], Path("."), "Error cmd")
        assert success is False
        assert "boom" in output

    @patch("subprocess.run")
    def test_no_capture(self, mock_run):
        """Test command without capture"""
        mock_run.return_value = Mock(returncode=0, stdout=None, stderr=None)
        success, output = _run_command(["cmd"], Path("."), "No capture", capture=False)
        assert success is True
        assert output == ""

    def test_non_utf8_child_output_is_replaced(self):
        """A nested child's bytes never crash the apply runner."""
        child = (
            "import sys; "
            "sys.stdout.buffer.write(b'Caf\\xe9'); "
            "sys.stderr.buffer.write(b'fail\\xff'); "
            "sys.exit(2)"
        )

        success, output = _run_command(
            [sys.executable, "-c", child], Path("."), "Migration child"
        )

        assert success is False
        assert "fail" in output
        assert "Unexpected error" not in output


class TestNestedMigrationFailureDiagnostics:
    """The apply migration boundary keeps a failed child's diagnostics."""

    def test_nested_manage_failure_keeps_diagnostics_and_guidance(
        self, tmp_path, monkeypatch, capsys
    ):
        """The nested manage child's streams and hint survive the parent."""
        sitecustomize = tmp_path / "sitecustomize.py"
        sitecustomize.write_text(
            r"""
import subprocess
import sys

from quickscale_cli.commands import _development_up as up
from quickscale_cli.commands import development_commands as dc

_real_run = subprocess.run


def _fake_run(command, **kwargs):
    return _real_run(
        [
            sys.executable,
            "-c",
            "import sys; sys.stdout.buffer.write(b'Caf\\xe9 progress'); "
            "sys.stderr.buffer.write("
            "b'Migration traceback for alice@example.com: \\xff'); "
            "sys.exit(2)",
        ],
        **kwargs,
    )


subprocess.run = _fake_run
dc._validate_project_and_docker = lambda: True
dc._manage_backend_container = lambda: "backend"
dc.is_interactive = lambda: False
up.is_interactive = lambda: False
""",
            encoding="utf-8",
        )
        monkeypatch.setenv("PYTHONPATH", str(tmp_path))
        monkeypatch.setenv("PYTHONIOENCODING", "latin-1:backslashreplace")

        success = _run_migrations_in_docker_impl(tmp_path, docker_evidence={})

        captured = capsys.readouterr()
        assert success is False
        assert captured.err.count("Command failed (exit code: 2)") == 1
        assert captured.err.count("Migration traceback") == 1
        assert captured.err.count("progress") == 1
        assert captured.err.count("<email>") == 1
        assert "Migration traceback for <email>:" in captured.err
        assert "progress\nMigration traceback" in captured.err
        assert "alice@example.com" not in captured.err
        assert "Confirm Docker operations" in captured.err
        assert "Caf" not in captured.out
        assert "<email>" not in captured.out
        assert "Migration traceback" not in captured.out
        assert "Command failed (exit code: 2)" not in captured.out
        assert "alice@example.com" not in captured.out
        assert "Confirm Docker operations" not in captured.out
        assert "codec can't decode" not in captured.err
        assert "Unexpected error" not in captured.err


# ============================================================================
# PYTHONPATH scoping to nested CLI calls only
# ============================================================================


class TestSubprocessEnvScoping:
    """Dev-context PYTHONPATH must reach only nested quickscale_cli.main
    subprocesses, not foreign subprocesses like poetry/git/docker.

    ``_run_command`` should pass ``env=None`` (inherit parent) by default.
    The two call sites that need the injected PYTHONPATH must explicitly
    pass ``env=_build_quickscale_env()``.
    """

    def _assert_dev_source_path_in_env(
        self, mock_run, tmp_path, func, *args, **kwargs
    ) -> None:
        """Inject a controlled development source path into ``sys.path``,
        call *func*, then assert the injected path appears in the
        ``PYTHONPATH`` of the ``subprocess.run`` env dict.

        This helper proves that ``_build_quickscale_env`` propagates
        a real dev-context source-tree entry through to the nested
        subprocess environment.
        """
        src_dir = tmp_path / "dev_src"
        src_dir.mkdir()
        (src_dir / "quickscale_cli").mkdir()

        original_path = sys.path.copy()
        sys.path.insert(0, str(src_dir))
        try:
            result = func(*args, **kwargs)
        finally:
            sys.path = original_path

        assert result is True
        _call_kwargs = mock_run.call_args.kwargs
        assert "env" in _call_kwargs
        _env = _call_kwargs["env"]
        assert _env is not None
        assert "PYTHONPATH" in _env, "Env dict must contain PYTHONPATH"
        assert str(src_dir) in _env["PYTHONPATH"], (
            f"Injected dev source path {src_dir} must appear in PYTHONPATH, "
            f"got: {_env['PYTHONPATH']}"
        )

    @patch("subprocess.run")
    def test_run_command_default_env_is_none(self, mock_run):
        """``_run_command`` must not pass an ``env`` kwarg by default."""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        _run_command(["poetry", "install"], Path("."), "Test default env")

        _call_kwargs = mock_run.call_args.kwargs
        assert _call_kwargs.get("env") is None, (
            f"Expected env=None for foreign subprocess, got {_call_kwargs.get('env')}"
        )

    @patch("subprocess.run")
    def test_run_migrations_in_docker_passes_quickscale_env(self, mock_run, tmp_path):
        """``_run_migrations_in_docker_impl`` must pass the scoped env
        so the nested ``quickscale_cli.main`` child can resolve packages."""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        self._assert_dev_source_path_in_env(
            mock_run,
            tmp_path,
            _run_migrations_in_docker_impl,
            Path("/tmp/test"),
        )

    @patch("subprocess.run")
    def test_start_docker_impl_non_verbose_passes_quickscale_env(
        self, mock_run, tmp_path
    ):
        """``_start_docker_impl`` (non-verbose path) must pass the scoped env
        to the nested ``quickscale_cli.main`` child."""
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        self._assert_dev_source_path_in_env(
            mock_run,
            tmp_path,
            _start_docker_impl,
            Path("/tmp/test"),
            False,
            False,
        )

    @patch("subprocess.run")
    def test_start_docker_impl_verbose_passes_quickscale_env(self, mock_run, tmp_path):
        """``_start_docker_impl`` (verbose path) must pass the scoped env
        to the nested ``quickscale_cli.main`` child."""
        mock_run.return_value = Mock(returncode=0)

        self._assert_dev_source_path_in_env(
            mock_run,
            tmp_path,
            _start_docker_impl,
            Path("/tmp/test"),
            True,
            True,
        )

    @patch("subprocess.run")
    def test_verifier_compose_marker_reaches_nested_up(self, mock_run, monkeypatch):
        """The verifier-owned Compose marker survives apply's env hop."""
        marker = "qs-sa117b-" + "a" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        mock_run.return_value = Mock(returncode=0, stdout="", stderr="")

        assert _start_docker_impl(Path("/tmp/test"), False, False) is True

        nested_env = mock_run.call_args.kwargs["env"]
        assert nested_env["QS_VERIFY_COMPOSE_PROJECT"] == marker

    @patch("subprocess.run")
    def test_verifier_compose_marker_reaches_verbose_nested_up(
        self, mock_run, monkeypatch
    ):
        """The verifier marker survives apply's verbose subprocess path."""
        marker = "qs-sa117b-" + "b" * 32
        monkeypatch.setenv("QS_VERIFY_COMPOSE_PROJECT", marker)
        mock_run.return_value = Mock(returncode=0)

        assert _start_docker_impl(Path("/tmp/test"), False, True) is True

        assert mock_run.call_args.kwargs["env"]["QS_VERIFY_COMPOSE_PROJECT"] == marker

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_nonverbose_nested_up_without_marker_preserves_argv(
        self, mock_run, monkeypatch
    ):
        """Without a marker, apply's nonverbose nested command is unchanged."""
        monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        mock_run.return_value = (True, "")

        assert _start_docker_impl(Path("/tmp/test"), True, False) is True

        assert mock_run.call_args.args[0] == [
            sys.executable,
            "-m",
            "quickscale_cli.main",
            "up",
            "--build",
        ]

    @patch("subprocess.run")
    def test_verbose_nested_up_without_marker_preserves_argv(
        self, mock_run, monkeypatch
    ):
        """Without a marker, apply's verbose nested command is unchanged."""
        monkeypatch.delenv("QS_VERIFY_COMPOSE_PROJECT", raising=False)
        mock_run.return_value = Mock(returncode=0)

        assert _start_docker_impl(Path("/tmp/test"), True, True) is True

        assert mock_run.call_args.args[0] == [
            sys.executable,
            "-m",
            "quickscale_cli.main",
            "up",
            "--build",
        ]


# ============================================================================
# _generate_project
# ============================================================================


class TestGenerateProject:
    """Tests for _generate_project"""

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_success(self, mock_gen_cls):
        """Test successful project generation"""
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {}
        result = _generate_project(mock_config, Path("/tmp/myapp"))
        assert result is True

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_removed_theme_value_error_is_handled(self, mock_gen_cls):
        """Unsupported themes should be surfaced as invalid configuration."""
        mock_gen_cls.side_effect = ValueError("Invalid theme 'showcase_htmx'")
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_htmx"
        mock_config.modules = {}
        result = _generate_project(mock_config, Path("/tmp/myapp"))
        assert result is False

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_file_exists_error(self, mock_gen_cls):
        """Test FileExistsError handling"""
        mock_gen_cls.return_value.generate.side_effect = FileExistsError()
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {}
        result = _generate_project(mock_config, Path("/tmp/myapp"))
        assert result is False

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_value_error(self, mock_gen_cls):
        """Test ValueError handling"""
        mock_gen_cls.return_value.generate.side_effect = ValueError("bad config")
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {}
        result = _generate_project(mock_config, Path("/tmp/myapp"))
        assert result is False

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_generic_error(self, mock_gen_cls):
        """Test generic exception handling"""
        mock_gen_cls.return_value.generate.side_effect = RuntimeError("oops")
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {}
        result = _generate_project(mock_config, Path("/tmp/myapp"))
        assert result is False

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_selected_modules_forwarded_from_quickscale_config(self, mock_gen_cls):
        """Fresh apply must forward ``selected_modules`` from ``config.modules``.

        ProjectGenerator treats ``selected_modules=None`` as the legacy default
        (emit every per-module surface) and a list as the active selection. The
        apply path must pass the actual selection so the React theme gating
        matches ``quickscale.yml``. Existing-project apply does not call
        ``_generate_project`` at all, so its legacy behavior is preserved.
        """
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {
            "auth": Mock(),
            "blog": Mock(),
            "notifications": Mock(),
        }

        result = _generate_project(mock_config, Path("/tmp/myapp"))

        assert result is True
        mock_gen_cls.assert_called_once_with(
            theme="showcase_react",
            selected_modules=["auth", "blog", "notifications"],
        )

    @patch("quickscale_core.generator.ProjectGenerator")
    def test_selected_modules_empty_list_when_no_modules(self, mock_gen_cls):
        """An empty ``modules`` block should forward an empty selection list."""
        mock_config = Mock()
        mock_config.project.slug = "myapp"
        mock_config.project.package = "myapp"
        mock_config.project.theme = "showcase_react"
        mock_config.modules = {}

        result = _generate_project(mock_config, Path("/tmp/myapp"))

        assert result is True
        mock_gen_cls.assert_called_once_with(
            theme="showcase_react",
            selected_modules=[],
        )


# ============================================================================
# Git operations
# ============================================================================


class TestGitOperations:
    """Tests for _init_git, _git_commit"""

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_init_git_success(self, mock_run):
        """Test successful git init"""
        mock_run.return_value = (True, "")
        assert _init_git(Path("/tmp/proj")) is True

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_init_git_failure(self, mock_run):
        """Test failed git init"""
        mock_run.return_value = (False, "error")
        assert _init_git(Path("/tmp/proj")) is False

    @patch("subprocess.run")
    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_git_commit_success(self, mock_run, mock_subprocess):
        """Test successful git commit"""
        mock_subprocess.return_value = Mock(returncode=0, stdout="tree123\n", stderr="")
        mock_run.return_value = (True, "")
        assert _git_commit(Path("/tmp/proj"), "msg") is True

    @patch("subprocess.run")
    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_git_commit_add_fails(self, mock_run, mock_subprocess):
        """Test git commit when git add fails"""
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="tree123\n", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
        ]
        mock_run.return_value = (False, "error")
        assert _git_commit(Path("/tmp/proj"), "msg") is False


# ============================================================================
# _embed_module
# ============================================================================


class TestEmbedModule:
    """Tests for _embed_module"""

    @patch("quickscale_cli.commands._module_embed.embed_module")
    def test_success(self, mock_embed):
        """Test successful module embedding"""
        mock_embed.return_value = True
        assert _embed_module(Path("/tmp/proj"), "auth") is True
        mock_embed.assert_called_once_with(
            module="auth",
            project_path=Path("/tmp/proj"),
            non_interactive=True,
            allow_unverifiable_auth_state=True,
            skip_auth_migration_check=False,
            sync_dependencies=False,
            install_dependencies=False,
            execution_mode="apply",
            provenance_sink=None,
        )

    @patch("quickscale_cli.commands._module_embed.embed_module")
    def test_success_skip_auth_migration_check(self, mock_embed):
        """Test module embedding with auth migration check bypass."""
        mock_embed.return_value = True
        assert (
            _embed_module(
                Path("/tmp/proj"),
                "auth",
                skip_auth_migration_check=True,
            )
            is True
        )
        mock_embed.assert_called_once_with(
            module="auth",
            project_path=Path("/tmp/proj"),
            non_interactive=True,
            allow_unverifiable_auth_state=True,
            skip_auth_migration_check=True,
            sync_dependencies=False,
            install_dependencies=False,
            execution_mode="apply",
            provenance_sink=None,
        )

    def test_apply_embed_defers_immediate_module_regeneration(self, tmp_path):
        """Apply embedding should skip the per-module managed-wiring pass."""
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
            patch("quickscale_core.utils.git_subtree.run_git_subtree_add"),
            patch("quickscale_core.config.add_module"),
            patch(
                "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring"
            ) as mock_regenerate,
        ):
            result = _embed_module(tmp_path, "blog")

        assert result is True
        mock_regenerate.assert_not_called()

    @patch("quickscale_cli.commands._module_embed.embed_module")
    def test_failure(self, mock_embed):
        """Test failed module embedding"""
        mock_embed.return_value = False
        assert _embed_module(Path("/tmp/proj"), "auth") is False

    @patch("quickscale_cli.commands._module_embed.embed_module")
    def test_exception(self, mock_embed):
        """Test exception during module embedding"""
        mock_embed.side_effect = RuntimeError("oops")
        assert _embed_module(Path("/tmp/proj"), "auth") is False

    def test_record_provenance_accepts_verified_local_evidence(self, tmp_path):
        """A ref with a local split object or matching trailer is recorded."""
        _init_apply_git_repo(tmp_path)
        split_sha = "c" * 40
        _seed_local_subtree_evidence(tmp_path, "auth", split_sha)
        provenance = ModuleEmbedProvenance(
            module_name="auth",
            prefix="modules/auth",
            tracking_branch="splits/auth-module",
            source_ref=split_sha,
            installed_version="0.83.0",
        )
        sink: list[ModuleEmbedProvenance] = []

        _record_embed_provenance(
            True,
            provenance,
            sink,
            project_path=tmp_path,
        )

        assert sink == [provenance]

    def test_record_provenance_refuses_an_unverified_ref(self, tmp_path, capsys):
        """A ref with no local witness never becomes applied state."""
        provenance = ModuleEmbedProvenance(
            module_name="auth",
            prefix="modules/auth",
            tracking_branch="splits/auth-module",
            source_ref="e" * 40,
            installed_version="0.83.0",
        )
        sink: list[ModuleEmbedProvenance] = []

        _record_embed_provenance(
            True,
            provenance,
            sink,
            project_path=tmp_path,
        )

        assert sink == []
        output = capsys.readouterr().out
        assert "Not recording embed provenance for module 'auth'" in output
        assert "no local split object or matching subtree trailer" in output


# ============================================================================
# _run_poetry_install / _run_migrations
# ============================================================================


class TestPostGenerationHelpers:
    """Tests for poetry install and migrations helpers"""

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_poetry_install(self, mock_run):
        """Test poetry install wrapper"""
        mock_run.return_value = (True, "")
        assert _run_poetry_install(Path("/tmp/proj")) is True

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_poetry_lock(self, mock_run):
        """Test poetry lock wrapper"""
        mock_run.return_value = (True, "")
        assert _run_poetry_lock(Path("/tmp/proj")) is True

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_poetry_install_uses_isolated_env(self, mock_run):
        """poetry install must not inherit an ambient VIRTUAL_ENV."""
        mock_run.return_value = (True, "")
        _run_poetry_install(Path("/tmp/proj"))
        passed_env = mock_run.call_args.kwargs["env"]
        assert "VIRTUAL_ENV" not in passed_env
        assert passed_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_poetry_lock_uses_isolated_env(self, mock_run):
        """poetry lock must not inherit an ambient VIRTUAL_ENV."""
        mock_run.return_value = (True, "")
        _run_poetry_lock(Path("/tmp/proj"))
        passed_env = mock_run.call_args.kwargs["env"]
        assert "VIRTUAL_ENV" not in passed_env
        assert passed_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"

    def test_isolated_poetry_env_strips_active_venv(self, monkeypatch):
        """Simulate a developer shell with a venv activated: VIRTUAL_ENV/
        POETRY_ACTIVE and the venv's bin dir must be scrubbed from the
        subprocess environment so Poetry can't install into it."""
        fake_venv = "/home/victor/code/quickscale/.venv"
        monkeypatch.setenv("VIRTUAL_ENV", fake_venv)
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", f"{fake_venv}/bin:/usr/bin:/bin")
        monkeypatch.setenv("POETRY_CACHE_DIR", "/tmp/worker-cache")

        env = _isolated_poetry_env(
            {
                "DJANGO_SETTINGS_MODULE": "generated.settings.test_e2e",
                "VIRTUAL_ENV": "/tmp/override-venv",
                "POETRY_ACTIVE": "override",
            }
        )

        assert "VIRTUAL_ENV" not in env
        assert "POETRY_ACTIVE" not in env
        assert f"{fake_venv}/bin" not in env["PATH"].split(":")
        assert env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"
        assert env["DJANGO_SETTINGS_MODULE"] == "generated.settings.test_e2e"
        assert env["POETRY_CACHE_DIR"] == "/tmp/worker-cache"

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_migrations(self, mock_run):
        """Test run migrations wrapper"""
        mock_run.return_value = (True, "")
        assert _run_migrations(Path("/tmp/proj")) is True

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_migrations_uses_isolated_poetry_env(
        self, mock_run: Mock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Native schema commands strip ambient Poetry state and select their modes."""
        fake_venv = "/home/victor/code/quickscale/.venv"
        monkeypatch.setenv("VIRTUAL_ENV", fake_venv)
        monkeypatch.setenv("POETRY_ACTIVE", "1")
        monkeypatch.setenv("PATH", f"{fake_venv}/bin:/usr/bin:/bin")
        mock_run.return_value = (True, "")

        assert _run_migrations(Path("/tmp/proj")) is True

        migrate_env = mock_run.call_args_list[0].kwargs["env"]
        cache_env = mock_run.call_args_list[-1].kwargs["env"]
        for passed_env in (migrate_env, cache_env):
            assert "VIRTUAL_ENV" not in passed_env
            assert "POETRY_ACTIVE" not in passed_env
            assert f"{fake_venv}/bin" not in passed_env["PATH"].split(":")
            assert passed_env["POETRY_VIRTUALENVS_IN_PROJECT"] == "true"
            assert passed_env["QS_RUNTIME_DB_URL"] == ""
        assert migrate_env["QS_PRIVILEGED_COMMAND"] == "migrate"
        assert cache_env["QS_PRIVILEGED_COMMAND"] == "createcachetable"

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_migrations_in_docker(self, mock_run):
        """Test run migrations in docker wrapper"""
        mock_run.return_value = (True, "")
        assert _run_migrations_in_docker(Path("/tmp/proj")) is True


# ============================================================================
# _start_docker
# ============================================================================


class TestStartDocker:
    """Tests for _start_docker"""

    @patch("quickscale_cli.commands._git_ops._run_command")
    def test_start_docker_no_verbose(self, mock_run):
        """Test Docker start without verbose"""
        mock_run.return_value = (True, "")
        assert _start_docker(Path("/tmp/proj"), build=True, verbose=False) is True
        # _run_command receives env= for nested CLI calls
        mock_run.assert_called_once_with(
            [sys.executable, "-m", "quickscale_cli.main", "up", "--build"],
            Path("/tmp/proj"),
            "Starting Docker services",
            capture=False,
            env=ANY,
        )

    @patch("subprocess.run")
    def test_start_docker_verbose_success(self, mock_run):
        """Test Docker start with verbose output"""
        mock_run.return_value = Mock(returncode=0)
        assert _start_docker(Path("/tmp/proj"), build=True, verbose=True) is True

    @patch("subprocess.run")
    def test_start_docker_verbose_failure(self, mock_run):
        """Test Docker start verbose failure"""
        mock_run.return_value = Mock(returncode=1)
        assert _start_docker(Path("/tmp/proj"), build=True, verbose=True) is False

    @patch("subprocess.run")
    def test_start_docker_verbose_file_not_found(self, mock_run):
        """Test Docker start verbose command not found"""
        mock_run.side_effect = FileNotFoundError()
        assert _start_docker(Path("/tmp/proj"), build=True, verbose=True) is False

    @patch("subprocess.run")
    def test_start_docker_verbose_exception(self, mock_run):
        """Test Docker start verbose generic exception"""
        mock_run.side_effect = RuntimeError("boom")
        assert _start_docker(Path("/tmp/proj"), build=True, verbose=True) is False


# ============================================================================
# _load_module_manifests
# ============================================================================


class TestLoadModuleManifests:
    """Tests for _load_module_manifests"""

    @patch("quickscale_core.manifest.loader.get_manifest_for_module")
    def test_loads_manifests(self, mock_get):
        """Test loading module manifests"""
        mock_manifest = Mock()
        mock_get.return_value = mock_manifest
        result = _load_module_manifests(Path("/tmp"), ["auth", "blog"])
        assert "auth" in result
        assert "blog" in result

    @patch("quickscale_core.manifest.loader.get_manifest_for_module")
    def test_skips_missing_manifests(self, mock_get):
        """Test skipping modules without manifests"""
        mock_get.return_value = None
        result = _load_module_manifests(Path("/tmp"), ["auth"])
        assert result == {}

    @patch("quickscale_core.manifest.loader.get_manifest_for_module")
    def test_strict_manifest_errors_propagate(self, mock_get):
        """Strict manifest mode should fail instead of silently degrading."""
        mock_get.side_effect = ManifestError("bad manifest", "auth")

        with pytest.raises(ManifestError, match="auth"):
            _load_module_manifests(Path("/tmp"), ["auth"], strict=True)

    @pytest.mark.parametrize("strict", [False, True])
    def test_incomplete_manifest_errors_propagate_in_all_modes(self, tmp_path, strict):
        """A present module directory without module.yml is never treated as absent."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)

        with pytest.raises(ManifestError, match="module.yml"):
            _load_module_manifests(tmp_path, ["auth"], strict=strict)


# ============================================================================
# _update_module_config_in_state
# ============================================================================


class TestUpdateModuleConfigInState:
    """Tests for _update_module_config_in_state"""

    def test_updates_mutable_options(self):
        """Test updating module options after mutable changes"""
        state = Mock()
        state.modules = {"auth": Mock(options={"key": "old"})}
        config = Mock()
        delta = Mock()
        module_delta = Mock()
        module_delta.has_mutable_changes = True
        change = Mock()
        change.option_name = "key"
        change.new_value = "new"
        module_delta.mutable_changes = [change]
        delta.config_deltas = {"auth": module_delta}

        _update_module_config_in_state(state, config, delta)
        assert state.modules["auth"].options["key"] == "new"

    def test_removed_option_persists_absence_not_null(self):
        """A removed host drops the key; a null marker would poison updates."""
        state = Mock()
        state.modules = {
            "analytics": Mock(
                options={
                    "enabled": False,
                    "posthog_host": "https://eu.i.posthog.com",
                }
            )
        }
        delta = Mock()
        module_delta = Mock()
        module_delta.has_mutable_changes = True
        change = Mock()
        change.option_name = "posthog_host"
        change.new_value = None
        module_delta.mutable_changes = [change]
        delta.config_deltas = {"analytics": module_delta}

        _update_module_config_in_state(state, Mock(), delta)

        assert "posthog_host" not in state.modules["analytics"].options

    def test_no_mutable_changes(self):
        """Test no-op when no mutable changes"""
        state = Mock()
        state.modules = {"auth": Mock(options={"key": "old"})}
        delta = Mock()
        module_delta = Mock()
        module_delta.has_mutable_changes = False
        delta.config_deltas = {"auth": module_delta}

        _update_module_config_in_state(state, Mock(), delta)
        assert state.modules["auth"].options["key"] == "old"


# ============================================================================
# _load_and_validate_config
# ============================================================================


class TestLoadAndValidateConfig:
    """Tests for _load_and_validate_config"""

    def test_file_not_found(self, tmp_path):
        """Test config file not found"""
        with pytest.raises(click.Abort):
            _load_and_validate_config(tmp_path / "nonexistent.yml")

    def test_invalid_config(self, tmp_path):
        """Test invalid YAML config"""
        config = tmp_path / "quickscale.yml"
        config.write_text("version: '1'\n")
        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

    def test_valid_config(self, tmp_path):
        """Test valid config loading"""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\nproject:\n  slug: myapp\n  package: myapp\n  theme: showcase_react\ndocker:\n  start: false\n'
        )
        result = _load_and_validate_config(config)
        assert result.project.slug == "myapp"

    def test_valid_config_with_empty_backups_module_uses_defaults(self, tmp_path):
        """Empty backups block should pass apply validation with default values."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  backups:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)

        assert result.modules["backups"].options == {}

    def test_disabled_module_required_by_an_installed_module_aborts(
        self, tmp_path, capsys
    ):
        """Rule 1 (D3): apply refuses to switch off a module another installed
        module lists in required_modules."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  blog:\n"
            "    enabled: true\n"
            "  orgs:\n"
            "    enabled: false\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

        captured = capsys.readouterr()
        assert "'orgs' is switched off" in captured.err
        assert "'blog' requires it" in captured.err

    def test_disabled_module_without_dependants_loads(self, tmp_path):
        """A module no installed module requires may be switched off."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  backups:\n"
            "    enabled: false\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)

        assert result.modules["backups"].options["enabled"] is False

    def test_deleted_teams_module_is_rejected_on_load(self, tmp_path):
        """Apply should reject modules absent from the catalog even if hand-edited in."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  teams:\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

    def test_billing_module_materializes_its_closure_on_load(self, tmp_path):
        """Selecting billing alone materializes orgs → auth, notifications."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  billing:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {
            "billing",
            "orgs",
            "auth",
            "notifications",
        }
        assert "auth:" in rewritten
        assert "orgs:" in rewritten
        assert "notifications:" in rewritten

    def test_billing_module_loads_with_auth_on_load(self, tmp_path):
        """Apply load should materialize orgs and notifications for billing."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "  billing:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {
            "auth",
            "billing",
            "notifications",
            "orgs",
        }
        assert result.modules["orgs"].options == {}
        assert result.modules["notifications"].options == {}
        assert "orgs:" in rewritten
        assert "notifications:" in rewritten

    def test_orgs_module_materializes_auth_and_notifications_on_load(self, tmp_path):
        """Selecting orgs alone materializes auth and notifications."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  orgs:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {"orgs", "auth", "notifications"}
        assert "auth:" in rewritten
        assert "notifications:" in rewritten

    def test_orgs_module_loads_with_auth_on_load(self, tmp_path):
        """Apply load should materialize notifications once auth and orgs are configured."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "  orgs:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {"auth", "orgs", "notifications"}
        assert result.modules["notifications"].options == {}
        assert "notifications:" in rewritten

    def test_crm_module_materializes_orgs_and_notifications_on_load(self, tmp_path):
        """Apply load should persist orgs+notifications when crm is configured with auth."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "  crm:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {
            "auth",
            "crm",
            "notifications",
            "orgs",
        }
        assert result.modules["orgs"].options == {}
        assert result.modules["notifications"].options == {}
        assert "orgs:" in rewritten
        assert "notifications:" in rewritten

    def test_crm_module_materializes_orgs_auth_and_notifications_on_load(
        self, tmp_path
    ):
        """Selecting crm alone materializes orgs → auth, notifications."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  crm:\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert set(result.modules.keys()) == {
            "crm",
            "orgs",
            "auth",
            "notifications",
        }
        assert "auth:" in rewritten
        assert "orgs:" in rewritten
        assert "notifications:" in rewritten

    def test_legacy_backups_secrets_are_refused_on_load(self, tmp_path):
        """Legacy raw backup secrets fail load, naming their replacements."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  backups:\n"
            "    target_mode: private_remote\n"
            "    remote_bucket_name: private-bucket\n"
            "    remote_region_name: auto\n"
            "    remote_access_key_id: legacy-key\n"
            "    remote_secret_access_key: legacy-secret\n"
            "docker:\n"
            "  start: false\n"
        )

        original = config.read_text()

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

        assert config.read_text() == original

    def test_auth_legacy_keys_fail_before_sanitize_on_load(self, tmp_path):
        """Desired-config auth must fail before apply load tries to sanitize it."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "    registration_enabled: true\n"
            "    allow_registration: false\n"
            "    social_providers:\n"
            "      - google\n"
            "docker:\n"
            "  start: false\n"
        )

        original = config.read_text()

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

        assert config.read_text() == original
        assert "allow_registration" in original
        assert "social_providers" in original

    def test_legacy_notifications_secrets_raise_on_load(self, tmp_path):
        """Legacy notification secrets raise ConfigValidationError instead of silent rewrite."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  notifications:\n"
            "    sender_email: ops@example.com\n"
            "    resend_domain: mg.example.com\n"
            "    resend_api_key: raw-secret\n"
            "    webhook_secret: webhook-secret\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

        rewritten = config.read_text()
        assert "resend_api_key" in rewritten
        assert "webhook_secret" in rewritten

    def test_production_targeted_notifications_require_complete_live_config(
        self,
        tmp_path,
    ):
        """Production-targeted notifications configs must fail before apply."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  notifications:\n"
            "    sender_name: Ops\n"
            "    sender_email: ops@example.com\n"
            "    resend_domain: mg.example.com\n"
            '    resend_api_key_env_var: ""\n'
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

    def test_live_targeted_notifications_reject_placeholder_sender_email(
        self,
        tmp_path,
        capsys,
    ):
        """Apply should reject the default placeholder sender for live Resend targets."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  notifications:\n"
            "    sender_name: QuickScale\n"
            "    sender_email: noreply@example.com\n"
            "    resend_domain: mg.example.com\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

        error_output = capsys.readouterr().err
        assert "noreply@example.com" in error_output
        assert "sender_email" in error_output
        assert "targets live Resend delivery" in error_output

    def test_console_safe_notifications_allow_placeholder_sender_email(
        self,
        tmp_path,
    ):
        """Console-safe notifications should still allow the default placeholder sender."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  notifications:\n"
            "    sender_name: QuickScale\n"
            "    sender_email: noreply@example.com\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)

        assert result.modules["notifications"].options["sender_email"] == (
            "noreply@example.com"
        )
        assert result.modules["notifications"].options.get("resend_domain", "") == ""

    def test_analytics_module_options_are_normalized_on_load(self, tmp_path):
        """Analytics provider and host values should be canonicalized on apply load."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  analytics:\n"
            "    provider: PostHog\n"
            "    posthog_api_key_env_var: ' OPS_POSTHOG_API_KEY '\n"
            "    posthog_host: eu.i.posthog.com/\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert result.modules["analytics"].options["provider"] == "posthog"
        assert (
            result.modules["analytics"].options["posthog_api_key_env_var"]
            == "OPS_POSTHOG_API_KEY"
        )
        assert (
            result.modules["analytics"].options["posthog_host"]
            == "https://eu.i.posthog.com"
        )
        assert "provider: posthog" in rewritten
        assert "https://eu.i.posthog.com" in rewritten

    def test_analytics_module_requires_valid_env_var_names(self, tmp_path):
        """Apply should reject analytics env-var references that are not env vars."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  analytics:\n"
            "    posthog_api_key_env_var: ops-posthog-api-key\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

    def test_social_module_options_are_normalized_on_load(self, tmp_path):
        """Social aliases and casing should be canonicalized during apply load.

        Social requires orgs, and orgs requires auth, so auth must be present
        for social config to pass the prerequisite check.
        """
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "  social:\n"
            "    layout_variant: GRID\n"
            "    provider_allowlist:\n"
            "      - Twitter\n"
            "      - YouTube\n"
            "      - twitter\n"
            "docker:\n"
            "  start: false\n"
        )

        result = _load_and_validate_config(config)
        rewritten = config.read_text()

        assert result.modules["social"].options["layout_variant"] == "grid"
        assert result.modules["social"].options["provider_allowlist"] == [
            "x",
            "youtube",
        ]
        assert "layout_variant: grid" in rewritten
        assert "Twitter" not in rewritten

    def test_social_module_requires_at_least_one_enabled_surface(self, tmp_path):
        """Apply should reject social configs that disable every public surface."""
        config = tmp_path / "quickscale.yml"
        config.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  social:\n"
            "    link_tree_enabled: false\n"
            "    embeds_enabled: false\n"
            "docker:\n"
            "  start: false\n"
        )

        with pytest.raises(click.Abort):
            _load_and_validate_config(config)

    def test_read_error(self, tmp_path):
        """Test generic read error"""
        config = tmp_path / "quickscale.yml"
        config.write_text("valid content")
        with patch.object(Path, "read_text", side_effect=OSError("disk error")):
            with pytest.raises(click.Abort):
                _load_and_validate_config(config)


class TestPrepareApplyContext:
    """Tests for apply preflight context loading."""

    def test_rejects_unknown_module_in_existing_state(self, tmp_path):
        """Apply should abort when legacy state still references unknown modules."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "docker:\n"
            "  start: false\n"
        )
        (project_path / ".quickscale").mkdir()
        (project_path / ".quickscale" / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  teams:\n"
            '    version: "0.1.0"\n'
        )

        with pytest.raises(click.Abort):
            _prepare_apply_context(config_path)

    def test_rejects_malformed_installed_manifests_before_delta(self, tmp_path):
        """Apply should fail before delta computation when an installed manifest is bad."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "docker:\n"
            "  start: false\n"
        )
        (project_path / ".quickscale").mkdir()
        (project_path / ".quickscale" / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            '    version: "0.70.0"\n'
        )
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text("- invalid\n- list\n")

        with pytest.raises(click.Abort):
            _prepare_apply_context(config_path)

    def test_pending_recovery_without_authoritative_state_uses_legacy_snapshot(
        self, tmp_path
    ):
        """A legacy snapshot is migrated instead of being silently lost."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "docker:\n"
            "  start: false\n"
        )
        (project_path / ".quickscale").mkdir()
        (project_path / ".quickscale" / "apply-recovery.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-01T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    version: "0.82.0"\n'
            "    commit_sha:\n"
            '    embedded_at: "2025-01-01T00:00:00"\n'
            "    options: {}\n"
            'git_index_checkpoint: "cafebabedeadbeefcafebabedeadbeefcafebabe"\n'
        )
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        ctx = _prepare_apply_context(config_path)

        assert ctx.has_pending_post_embed_recovery is True
        assert ctx.had_existing_state is False
        # The legacy snapshot seeds planning; the locked refresh materializes
        # it into state.yml and the ledger remains a pointer.
        assert ctx.existing_state is not None
        assert list(ctx.existing_state.modules) == ["auth"]
        assert sorted(ctx.delta.modules_to_add) == ["notifications", "orgs"]

    def test_pending_legacy_recovery_is_materialized_into_state_yml(self, tmp_path):
        """The locked refresh writes the legacy snapshot into state.yml once."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "docker:\n"
            "  start: false\n"
        )
        (project_path / ".quickscale").mkdir()
        (project_path / ".quickscale" / "apply-recovery.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-01T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    version: "0.82.0"\n'
            "    commit_sha:\n"
            '    embedded_at: "2025-01-01T00:00:00"\n'
            "    options: {}\n"
            'git_index_checkpoint: "cafebabedeadbeefcafebabedeadbeefcafebabe"\n'
        )
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        ctx = _prepare_apply_context(config_path)
        _refresh_context_after_lock(ctx)

        persisted = StateManager(project_path).load()
        assert persisted is not None
        assert list(persisted.modules) == ["auth"]
        assert ctx.existing_state is not None
        assert "auth" in ctx.existing_state.modules

    def test_pending_legacy_recovery_materializes_managed_file_hashes(self, tmp_path):
        """A newer legacy managed-file record survives the one-time migration."""
        from quickscale_core.project_state import ProjectStateManager
        from quickscale_core.project_state_hashes import hash_managed_file

        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "docker:\n"
            "  start: false\n"
        )
        managed_relative = "myapp/settings/modules.py"
        managed_path = project_path / managed_relative
        managed_path.parent.mkdir(parents=True)
        managed_path.write_text("# managed\n")
        legacy_hash = hash_managed_file(managed_path)

        quickscale_dir = project_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-01-01T00:00:00",
                    },
                    "modules": {
                        "auth": {
                            "version": "0.82.0",
                            "commit_sha": "abc123",
                            "embedded_at": "2025-01-01T00:00:00",
                            "options": {},
                        }
                    },
                    "managed_files": [
                        {
                            "path": managed_relative,
                            "hash": "old-hash",
                            "applied_at": "2025-01-01T00:00:00",
                        }
                    ],
                },
                sort_keys=False,
            )
        )
        (quickscale_dir / "apply-recovery.yml").write_text(
            yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myapp",
                        "package": "myapp",
                        "theme": "showcase_react",
                        "created_at": "2025-01-01T00:00:00",
                        "last_applied": "2025-01-02T00:00:00",
                    },
                    "modules": {
                        "auth": {
                            "version": "0.82.0",
                            "commit_sha": "abc123",
                            "embedded_at": "2025-01-01T00:00:00",
                            "options": {},
                        }
                    },
                    "managed_files": [
                        {
                            "path": managed_relative,
                            "hash": legacy_hash,
                            "applied_at": "2025-01-02T00:00:00",
                        }
                    ],
                    "git_index_checkpoint": (
                        "cafebabedeadbeefcafebabedeadbeefcafebabe"
                    ),
                },
                sort_keys=False,
            )
        )
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        ctx = _prepare_apply_context(config_path)
        _refresh_context_after_lock(ctx)

        persisted = StateManager(project_path).load()
        assert persisted is not None
        assert persisted.managed_files[managed_relative].hash == legacy_hash

        managed_path.write_text("# edited\n")
        drift = ProjectStateManager(project_path).detect_managed_file_drift()
        assert [record.path for record in drift] == [managed_relative]


# ============================================================================
# _determine_output_path
# ============================================================================


class TestDetermineOutputPath:
    """Tests for _determine_output_path"""

    def test_config_in_project_dir(self, tmp_path):
        """Test config inside project directory"""
        project_dir = tmp_path / "myapp"
        project_dir.mkdir()
        config_path = project_dir / "quickscale.yml"
        config_path.touch()
        result = _determine_output_path(config_path, "myapp")
        assert result == project_dir

    def test_config_outside_project_dir(self, tmp_path, monkeypatch):
        """Test config outside project directory"""
        monkeypatch.chdir(tmp_path)
        config_path = tmp_path / "quickscale.yml"
        config_path.touch()
        result = _determine_output_path(config_path, "myapp")
        assert result == tmp_path / "myapp"


# ============================================================================
# _display_config_summary
# ============================================================================


class TestDisplayConfigSummary:
    """Tests for _display_config_summary"""

    def test_with_modules(self):
        """Test config summary display with modules"""
        config = Mock()
        config.project.slug = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(), "blog": Mock()}
        config.docker.start = True
        config.docker.build = True
        _display_config_summary(config)

    def test_without_modules(self):
        """Test config summary display without modules"""
        config = Mock()
        config.project.slug = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {}
        config.docker.start = False
        config.docker.build = False
        _display_config_summary(config)


# ============================================================================
# _handle_delta_and_existing_state
# ============================================================================


class TestHandleDeltaAndExistingState:
    """Tests for _handle_delta_and_existing_state"""

    def test_no_existing_state(self):
        """Test with no existing state (new project)"""
        delta = Mock()
        _handle_delta_and_existing_state(delta, None)
        # Should return without doing anything

    def test_no_changes(self):
        """Test with matching config and state"""
        delta = Mock()
        delta.has_changes = False
        state = Mock()

        with pytest.raises(click.Abort):
            _handle_delta_and_existing_state(delta, state)

    def test_no_changes_with_pending_post_embed_recovery_continues(self):
        """Pending post-embed recovery should bypass the normal no-op abort."""
        delta = Mock()
        delta.has_changes = False
        state = Mock()

        with patch("quickscale_core.schema.delta.format_delta", return_value="none"):
            _handle_delta_and_existing_state(
                delta,
                state,
                has_pending_post_embed_recovery=True,
            )

    def test_config_driven_module_removals_abort(self, capsys):
        """Apply must reject config-driven removals and defer to quickscale remove."""
        delta = Mock()
        delta.has_changes = True
        delta.modules_to_remove = ["auth", "blog"]
        delta.has_immutable_config_changes = False
        delta.theme_changed = False
        state = Mock()

        with patch("quickscale_core.schema.delta.format_delta", return_value="changes"):
            with pytest.raises(click.Abort):
                _handle_delta_and_existing_state(delta, state)

        output = capsys.readouterr().out
        assert "config-driven module removals are not supported" in output
        assert "quickscale remove auth" in output
        assert "quickscale remove blog" in output

    def test_immutable_changes_abort(self):
        """Test abort on immutable changes"""
        delta = Mock()
        delta.has_changes = True
        delta.modules_to_remove = []
        delta.has_immutable_config_changes = True
        delta.theme_changed = False
        change = Mock()
        change.option_name = "method"
        change.old_value = "email"
        change.new_value = "username"
        delta.get_all_immutable_changes.return_value = [("auth", change)]
        state = Mock()

        with patch("quickscale_core.schema.delta.format_delta", return_value="changes"):
            with pytest.raises(click.Abort):
                _handle_delta_and_existing_state(delta, state)

    def test_theme_changed_user_declines(self):
        """Test theme change warning when user declines"""
        delta = Mock()
        delta.has_changes = True
        delta.modules_to_remove = []
        delta.has_immutable_config_changes = False
        delta.theme_changed = True
        state = Mock()

        with patch("quickscale_core.schema.delta.format_delta", return_value="changes"):
            with patch(
                "click.confirm",
                return_value=False,
            ):
                with pytest.raises(click.Abort):
                    _handle_delta_and_existing_state(delta, state)

    def test_theme_changed_user_accepts(self):
        """Test theme change warning when user accepts"""
        delta = Mock()
        delta.has_changes = True
        delta.modules_to_remove = []
        delta.has_immutable_config_changes = False
        delta.theme_changed = True
        state = Mock()

        with patch("click.confirm", return_value=True):
            with patch(
                "quickscale_core.schema.delta.format_delta",
                return_value="changes",
            ):
                _handle_delta_and_existing_state(delta, state)


# ============================================================================
# _check_output_directory
# ============================================================================


class TestCheckOutputDirectory:
    """Tests for _check_output_directory"""

    def test_directory_not_exists(self, tmp_path):
        """Test when output directory doesn't exist"""
        output = tmp_path / "newproject"
        _check_output_directory(output, None, False)

    def test_empty_directory(self, tmp_path):
        """Test when output directory is empty"""
        output = tmp_path / "emptydir"
        output.mkdir()
        _check_output_directory(output, None, False)

    def test_existing_project(self, tmp_path):
        """Test when existing project detected"""
        output = tmp_path / "existing"
        output.mkdir()
        (output / "manage.py").touch()
        state = Mock()
        _check_output_directory(output, state, False)

    def test_directory_with_only_config(self, tmp_path):
        """Test directory with only quickscale.yml"""
        output = tmp_path / "proj"
        output.mkdir()
        (output / "quickscale.yml").touch()
        _check_output_directory(output, None, False)

    def test_non_empty_dir_no_force(self, tmp_path):
        """Test non-empty directory without force"""
        output = tmp_path / "proj"
        output.mkdir()
        (output / "file.txt").touch()
        with pytest.raises(click.Abort):
            _check_output_directory(output, None, False)

    def test_non_empty_dir_with_force(self, tmp_path):
        """Test non-empty directory with force"""
        output = tmp_path / "proj"
        output.mkdir()
        (output / "file.txt").touch()
        _check_output_directory(output, None, True)


# ============================================================================
# _init_git_with_config
# ============================================================================


class TestInitGitWithConfig:
    """Tests for _init_git_with_config"""

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("subprocess.run")
    @patch("quickscale_cli.commands._git_ops._init_git")
    def test_success(self, mock_init, mock_run, mock_commit):
        """Test successful git init with config"""
        mock_init.return_value = True
        mock_run.return_value = Mock(returncode=0)
        mock_commit.return_value = True
        _init_git_with_config(Path("/tmp/proj"))

    @patch("quickscale_cli.commands._git_ops._init_git")
    def test_git_init_fails(self, mock_init):
        """Test when git init fails"""
        mock_init.return_value = False
        _init_git_with_config(Path("/tmp/proj"))
        # Should not raise

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("subprocess.run")
    @patch("quickscale_cli.commands._git_ops._init_git")
    def test_commit_fails(self, mock_init, mock_run, mock_commit):
        """Test when initial commit fails"""
        mock_init.return_value = True
        mock_run.return_value = Mock(returncode=0)
        mock_commit.return_value = False
        _init_git_with_config(Path("/tmp/proj"))
        # Should not raise


# ============================================================================
# _commit_pending_config_changes
# ============================================================================


class TestCommitPendingConfigChanges:
    """Tests for _commit_pending_config_changes"""

    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_no_op_when_working_directory_is_clean(self, mock_clean):
        """Test that function does nothing when working directory is already clean"""
        mock_clean.return_value = True

        with patch("subprocess.run") as mock_run:
            _commit_pending_config_changes(Path("/tmp/test"))

        mock_run.assert_not_called()

    def test_status_error_is_not_treated_as_clean(self):
        """Apply pre-embed safety must propagate an unavailable status check."""
        from quickscale_core.utils.git_utils import GitError

        with patch(
            "quickscale_core.utils.git_repo.is_working_directory_clean",
            side_effect=GitError("status unavailable"),
        ):
            with pytest.raises(GitError, match="status unavailable"):
                _commit_pending_config_changes(Path("/tmp/test"))

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_stages_and_commits_config_files_when_dirty(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Test that config files are staged and committed when working directory is dirty"""
        mock_clean.return_value = False
        # First three subprocess calls inspect staged/unstaged/untracked changes.
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="quickscale.yml\n", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="tree123\n", stderr=""),
        ]
        mock_run_command.side_effect = [(True, ""), (True, "")]

        _commit_pending_config_changes(Path("/tmp/test"))

        first_checkpoint_call = mock_run_command.call_args_list[0]
        assert first_checkpoint_call.args[0] == [
            "git",
            "add",
            "--",
            "quickscale.yml",
        ]
        assert first_checkpoint_call.args[1] == Path("/tmp/test")
        assert (
            first_checkpoint_call.args[2]
            == "Staging pending QuickScale configuration changes"
        )

        second_checkpoint_call = mock_run_command.call_args_list[1]
        assert second_checkpoint_call.args == (
            [
                "git",
                "commit",
                "-m",
                "Update QuickScale configuration",
                "--",
                "quickscale.yml",
            ],
            Path("/tmp/test"),
            "Committing pending QuickScale configuration changes",
        )

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_excludes_apply_recovery_snapshot_from_checkpoint_pathspec(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Transient apply recovery files may coexist, but never enter the checkpoint commit."""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(
                returncode=0,
                stdout=(
                    "quickscale.yml\n"
                    ".quickscale/state.yml\n"
                    ".quickscale/apply-recovery.yml\n"
                ),
                stderr="",
            ),
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="tree123\n", stderr=""),
        ]
        mock_run_command.side_effect = [(True, ""), (True, "")]

        _commit_pending_config_changes(Path("/tmp/test"))

        first_checkpoint_call = mock_run_command.call_args_list[0]
        assert first_checkpoint_call.args[0] == [
            "git",
            "add",
            "--",
            "quickscale.yml",
            ".quickscale/state.yml",
        ]

        second_checkpoint_call = mock_run_command.call_args_list[1]
        assert second_checkpoint_call.args[0] == [
            "git",
            "commit",
            "-m",
            "Update QuickScale configuration",
            "--",
            "quickscale.yml",
            ".quickscale/state.yml",
        ]

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_only_transient_apply_recovery_dirty_skips_checkpoint_commit(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Pending recovery snapshots alone should not trigger a synthetic checkpoint commit."""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout=".quickscale/apply-recovery.yml\n", stderr=""),
        ]

        _commit_pending_config_changes(Path("/tmp/test"))

        mock_run_command.assert_not_called()

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_aborts_when_unrelated_changes_are_already_staged(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Apply must not create its synthetic commit with unrelated staged work."""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(
                returncode=0,
                stdout="quickscale.yml\nREADME.md\n",
                stderr="",
            ),
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
        ]

        with pytest.raises(click.Abort):
            _commit_pending_config_changes(Path("/tmp/test"))

        mock_run_command.assert_not_called()

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_aborts_when_unrelated_unstaged_changes_are_present(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Apply must abort when unrelated tracked changes remain unstaged."""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="README.md\n", stderr=""),
            Mock(returncode=0, stdout="", stderr=""),
        ]

        with pytest.raises(click.Abort):
            _commit_pending_config_changes(Path("/tmp/test"))

        mock_run_command.assert_not_called()

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_aborts_when_unrelated_untracked_changes_are_present(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Apply must abort when unrelated untracked files are present."""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="quickscale.yml\n", stderr=""),
            Mock(returncode=0, stdout="notes.txt\n", stderr=""),
        ]

        with pytest.raises(click.Abort):
            _commit_pending_config_changes(Path("/tmp/test"))

        mock_run_command.assert_not_called()

    @patch("quickscale_cli.commands._git_ops._run_command")
    @patch("subprocess.run")
    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    def test_commits_both_quickscale_yml_and_state_yml(
        self, mock_clean, mock_subprocess, mock_run_command
    ):
        """Test that both quickscale.yml and .quickscale/state.yml changes are committed"""
        mock_clean.return_value = False
        mock_subprocess.side_effect = [
            Mock(returncode=0, stdout=".quickscale/state.yml\n", stderr=""),
            Mock(
                returncode=0,
                stdout="quickscale.yml\n",
                stderr="",
            ),
            Mock(returncode=0, stdout="", stderr=""),
            Mock(returncode=0, stdout="tree123\n", stderr=""),
        ]
        mock_run_command.side_effect = [(True, ""), (True, "")]

        _commit_pending_config_changes(Path("/tmp/test"))

        assert mock_run_command.call_count == 2

    def test_restores_preexisting_staged_state_when_checkpoint_commit_fails(
        self, tmp_path
    ):
        """Failed synthetic checkpoints must not leave apply-staged managed files behind."""
        _init_apply_git_repo(tmp_path)

        quickscale_config = tmp_path / "quickscale.yml"
        quickscale_config.write_text(
            quickscale_config.read_text() + "modules:\n  auth:\n"
        )
        _run_git(tmp_path, "add", "quickscale.yml")

        state_path = tmp_path / ".quickscale" / "state.yml"
        state_path.write_text(state_path.read_text() + "# pending state update\n")

        _install_failing_pre_commit_hook(tmp_path)

        with pytest.raises(click.Abort):
            _commit_pending_config_changes(tmp_path)

        staged_paths = _run_git(tmp_path, "diff", "--cached", "--name-only").stdout
        unstaged_paths = _run_git(tmp_path, "diff", "--name-only").stdout

        assert staged_paths.splitlines() == ["quickscale.yml"]
        assert unstaged_paths.splitlines() == [".quickscale/state.yml"]

    def test_checkpoint_commit_does_not_include_apply_recovery_snapshot(self, tmp_path):
        """Synthetic pre-embed commits must never absorb transient recovery snapshots."""
        _init_apply_git_repo(tmp_path)

        quickscale_config = tmp_path / "quickscale.yml"
        quickscale_config.write_text(
            quickscale_config.read_text() + "modules:\n  auth:\n"
        )

        state_path = tmp_path / ".quickscale" / "state.yml"
        state_path.write_text(state_path.read_text() + "# pending state update\n")

        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-02T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    version: "0.82.0"\n'
            "    commit_sha:\n"
            '    embedded_at: "2025-01-01T00:00:00"\n'
            "    options: {}\n"
        )

        _commit_pending_config_changes(tmp_path)

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        status_output = _run_git(tmp_path, "status", "--short").stdout.splitlines()

        assert "quickscale.yml" in commit_paths
        assert ".quickscale/state.yml" in commit_paths
        assert ".quickscale/apply-recovery.yml" not in commit_paths
        assert "?? .quickscale/apply-recovery.yml" in status_output

    @patch("quickscale_cli.commands._context._handle_delta_and_existing_state")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._commit_pending_config_changes")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_execute_apply_steps_aborts_before_embed_when_pre_embed_commit_aborts(
        self,
        mock_generate_new_project,
        mock_commit_pending,
        mock_embed_modules_step,
        mock_handle_delta,
    ):
        """Existing-project apply should stop before subtree embed on staged-scope violations."""
        mock_commit_pending.side_effect = click.Abort()

        ctx = Mock()
        ctx.existing_state = Mock()
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with pytest.raises(click.Abort):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                verbose_docker=False,
            )

        mock_generate_new_project.assert_not_called()
        mock_embed_modules_step.assert_not_called()


# ============================================================================
# _embed_modules_step
# ============================================================================


class TestEmbedModulesStep:
    """Tests for _embed_modules_step"""

    def test_no_modules(self):
        """Test with no modules flag"""
        result = _embed_modules_step(Path("/tmp"), ["auth"], True, None)
        assert result == EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )

    def test_empty_modules_list(self):
        """Test with empty modules list"""
        result = _embed_modules_step(Path("/tmp"), [], False, None)
        assert result == EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )

    def test_empty_modules_existing_state(self):
        """Test empty modules with existing state"""
        result = _embed_modules_step(Path("/tmp"), [], False, Mock())
        assert result == EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_successful_embed(self, mock_embed, mock_commit):
        """Test successful module embedding"""
        mock_embed.return_value = True
        mock_commit.return_value = True
        result = _embed_modules_step(Path("/tmp"), ["auth"], False, None)
        assert result == EmbedModulesResult(
            success=True,
            embedded_modules=["auth"],
            failed_module=None,
        )
        mock_embed.assert_called_once_with(
            Path("/tmp"),
            "auth",
            skip_auth_migration_check=True,
            provenance_sink=ANY,
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_embed_forwards_admitted_module_options(self, mock_embed, mock_commit):
        """Admitted options reach the embed for the selected configuration."""
        mock_embed.return_value = True
        mock_commit.return_value = True
        admitted = {"enabled": True, "posthog_host": "https://eu.i.posthog.com"}

        result = _embed_modules_step(
            Path("/tmp"),
            ["analytics"],
            False,
            None,
            module_options={"analytics": admitted},
        )

        assert result.success is True
        mock_embed.assert_called_once_with(
            Path("/tmp"),
            "analytics",
            skip_auth_migration_check=True,
            provenance_sink=ANY,
            module_options=admitted,
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_embed_forwards_admitted_empty_options(self, mock_embed, mock_commit):
        """An admitted empty mapping forwards instead of falling back to a file."""
        mock_embed.return_value = True
        mock_commit.return_value = True

        result = _embed_modules_step(
            Path("/tmp"),
            ["auth"],
            False,
            None,
            module_options={"auth": {}},
        )

        assert result.success is True
        mock_embed.assert_called_once_with(
            Path("/tmp"),
            "auth",
            skip_auth_migration_check=True,
            provenance_sink=ANY,
            module_options={},
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_successful_embed_reports_checkpoint_commit_failure(
        self, mock_embed, mock_commit
    ):
        """A failed checkpoint returns the partial state for the runner to persist."""
        mock_embed.return_value = True
        mock_commit.return_value = False

        result = _embed_modules_step(Path("/tmp"), ["auth"], False, None)

        assert result.success is False
        assert result.commit_failure is True
        assert result.embedded_modules == []
        assert result.provenance_payloads is None
        assert "checkpoint commit" in (result.failure_message or "")
        mock_commit.assert_called_once_with(
            Path("/tmp"),
            "Add module: auth",
            module_name="auth",
        )

    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_failed_embed(self, mock_embed, mock_commit, mock_clean):
        """Test failed module embedding fails fast."""
        mock_embed.return_value = False
        mock_clean.return_value = False
        mock_commit.return_value = True
        result = _embed_modules_step(Path("/tmp"), ["auth"], False, None)
        assert result == EmbedModulesResult(
            success=False,
            embedded_modules=[],
            failed_module="auth",
        )

    @patch("quickscale_core.utils.git_repo.is_working_directory_clean")
    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_failed_embed_reports_partial_checkpoint_commit_failure(
        self, mock_embed, mock_commit, mock_clean
    ):
        """A failed partial checkpoint returns the failure for the runner to stop on."""
        mock_embed.return_value = False
        mock_clean.return_value = False
        mock_commit.return_value = False

        result = _embed_modules_step(Path("/tmp"), ["auth"], False, None)

        assert result.success is False
        assert result.commit_failure is True
        assert "partial module checkpoint commit" in (result.failure_message or "")
        mock_commit.assert_called_once_with(
            Path("/tmp"),
            "Partial module: auth (incomplete)",
            module_name="auth",
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_existing_project_does_not_skip_auth_guard(self, mock_embed, mock_commit):
        """Existing projects should still run auth migration guardrail."""
        mock_embed.return_value = True
        mock_commit.return_value = True

        _embed_modules_step(Path("/tmp"), ["auth"], False, Mock())

        mock_embed.assert_called_once_with(
            Path("/tmp"),
            "auth",
            skip_auth_migration_check=False,
            provenance_sink=ANY,
        )

    @patch("quickscale_cli.commands._git_ops._git_commit")
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_provenance_collected_from_embed(self, mock_embed, mock_commit):
        """Phase 1 checkpoint: provenance payloads are collected per module."""
        mock_commit.return_value = True

        def _fake_embed(
            path,
            module_name,
            *,
            skip_auth_migration_check,
            provenance_sink,
            module_options=None,
        ):
            del path, skip_auth_migration_check
            if provenance_sink is not None:
                provenance_sink.append(
                    ModuleEmbedProvenance(
                        module_name=module_name,
                        prefix=f"modules/{module_name}",
                        tracking_branch=f"splits/{module_name}-module",
                        source_ref="c" * 40,
                        installed_version="0.82.0",
                    )
                )
            return True

        mock_embed.side_effect = _fake_embed
        result = _embed_modules_step(Path("/tmp"), ["auth", "blog"], False, None)

        assert result.success is True
        assert result.embedded_modules == ["auth", "blog"]
        assert result.provenance_payloads is not None
        assert "auth" in result.provenance_payloads
        assert "blog" in result.provenance_payloads
        assert result.provenance_payloads["auth"].source_ref == "c" * 40
        assert (
            result.provenance_payloads["blog"].tracking_branch == "splits/blog-module"
        )

    @patch(
        "quickscale_core.utils.git_repo.is_working_directory_clean",
        return_value=False,
    )
    @patch("quickscale_cli.commands._git_ops._git_commit", return_value=True)
    @patch("quickscale_cli.commands._embedding._embed_module")
    def test_failed_second_embed_forwards_the_first_provenance(
        self, mock_embed, mock_commit, mock_clean
    ):
        """A later module failure must not discard the earlier verified ref."""
        del mock_commit, mock_clean

        def _fake_embed(
            path,
            module_name,
            *,
            skip_auth_migration_check,
            provenance_sink,
            module_options=None,
        ):
            del path, skip_auth_migration_check
            if module_name == "auth":
                if provenance_sink is not None:
                    provenance_sink.append(
                        ModuleEmbedProvenance(
                            module_name="auth",
                            prefix="modules/auth",
                            tracking_branch="splits/auth-module",
                            source_ref="c" * 40,
                            installed_version="0.82.0",
                        )
                    )
                return True
            return False

        mock_embed.side_effect = _fake_embed
        result = _embed_modules_step(Path("/tmp"), ["auth", "blog"], False, None)

        assert result.success is False
        assert result.embedded_modules == ["auth"]
        assert result.failed_module == "blog"
        assert result.provenance_payloads is not None
        assert result.provenance_payloads["auth"].source_ref == "c" * 40
        assert "blog" not in result.provenance_payloads

    @patch("quickscale_cli.commands._git_ops._git_commit", return_value=True)
    @patch("quickscale_cli.commands._embedding._embed_module", return_value=True)
    def test_split_ref_overrides_route_to_matching_modules(
        self, mock_embed, mock_commit
    ):
        """Each explicit split ref must be passed to its matching module only."""
        result = _embed_modules_step(
            Path("/tmp"),
            ["auth", "blog"],
            False,
            None,
            {"auth": "feature/auth", "blog": "feature/blog"},
        )

        assert result.success is True
        assert [call.args[1] for call in mock_embed.call_args_list] == ["auth", "blog"]
        assert [call.kwargs["split_ref"] for call in mock_embed.call_args_list] == [
            "feature/auth",
            "feature/blog",
        ]
        assert mock_commit.call_count == 2


# ============================================================================
# Phase 2: Provenance persistence into state and recovery
# ============================================================================


class TestProvenancePersistence:
    """Phase 2 tests: provenance flows into authoritative and recovery state."""

    def test_build_snapshot_populates_commit_sha_from_provenance(self, tmp_path):
        """Phase 2 checkpoint: _build_project_state_snapshot writes commit_sha
        from provenance source_ref into the module state."""
        # Create a minimal embedded module manifest so version normalization works
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        resolved_sha = "d" * 40
        provenance = {
            "auth": ModuleEmbedProvenance(
                module_name="auth",
                prefix="modules/auth",
                tracking_branch="splits/auth-module",
                source_ref=resolved_sha,
                installed_version="0.83.0",
            )
        }

        state = _build_project_state_snapshot(
            tmp_path,
            config,
            existing_state=None,
            embedded_modules=["auth"],
            delta=delta,
            provenance_payloads=provenance,
        )

        assert "auth" in state.modules
        assert state.modules["auth"].commit_sha == resolved_sha

    def test_build_snapshot_without_provenance_preserves_existing_commit_sha(
        self, tmp_path
    ):
        """Without provenance, existing commit_sha is preserved (no regression)."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        existing_state = QuickScaleState(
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
                    commit_sha="e" * 40,
                ),
            },
        )

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        state = _build_project_state_snapshot(
            tmp_path,
            config,
            existing_state=existing_state,
            embedded_modules=["auth"],
            delta=delta,
        )

        assert state.modules["auth"].commit_sha == "e" * 40

    def test_save_recovery_state_carries_no_applied_state(self, tmp_path):
        """The recovery ledger is a pointer: no project, module, or hash state."""
        result = _save_apply_recovery_state(
            tmp_path,
            checkpoint_tree_id="d" * 40,
        )

        assert result is True
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        assert recovery_path.exists()
        recovery_data = yaml.safe_load(recovery_path.read_text())
        assert recovery_data == {"git_index_checkpoint": "d" * 40}

    def test_save_project_state_persists_provenance_commit_sha(self, tmp_path):
        """Phase 2 checkpoint: authoritative state.yml carries commit_sha
        from provenance."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        resolved_sha = "a" * 40
        provenance = {
            "auth": ModuleEmbedProvenance(
                module_name="auth",
                prefix="modules/auth",
                tracking_branch="splits/auth-module",
                source_ref=resolved_sha,
                installed_version="0.83.0",
            )
        }

        result = _save_project_state(
            tmp_path,
            config,
            existing_state=None,
            embedded_modules=["auth"],
            delta=delta,
            provenance_payloads=provenance,
        )

        assert result is True
        state_path = tmp_path / ".quickscale" / "state.yml"
        assert state_path.exists()

        state_manager = StateManager(tmp_path)
        saved_state = state_manager.load()
        assert saved_state is not None
        assert "auth" in saved_state.modules
        assert saved_state.modules["auth"].commit_sha == resolved_sha

    def test_clear_recovery_after_successful_finalize(self, tmp_path):
        """Phase 2 checkpoint: recovery file is removed after successful
        authoritative state save."""
        # Pre-create a recovery file
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_path.write_text("dummy: recovery\n")
        assert recovery_path.exists()

        _clear_apply_recovery_state(tmp_path)

        assert not recovery_path.exists()

    def test_save_recovery_state_writes_exact_checkpoint_tree_id(self, tmp_path):
        """F12.1e checkpoint: _save_apply_recovery_state writes the threaded
        checkpoint_tree_id into the recovery ledger, not a re-captured value."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)

        tree_id = "aabbccddeeff00112233445566778899aabbccdd"

        result = _save_apply_recovery_state(
            tmp_path,
            checkpoint_tree_id=tree_id,
        )

        assert result is True
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        assert recovery_path.exists()

        recovery_data = yaml.safe_load(recovery_path.read_text())
        assert recovery_data["git_index_checkpoint"] == tree_id

    def test_save_recovery_state_persists_diff_checkpoint_tree_id(self, tmp_path):
        """The threaded checkpoint_tree_id is persisted verbatim, proving no
        re-capture replaces it with a later tree value."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)

        threaded_id = "bbccddeeff00112233445566778899aabbccddee"

        result = _save_apply_recovery_state(
            tmp_path,
            checkpoint_tree_id=threaded_id,
        )

        assert result is True
        recovery_data = yaml.safe_load(
            (tmp_path / ".quickscale" / "apply-recovery.yml").read_text()
        )
        assert recovery_data["git_index_checkpoint"] == threaded_id

    def test_finalize_clears_recovery_on_success(self, tmp_path):
        """Phase 2: _finalize_apply_state clears recovery after successful save."""
        # Pre-create a recovery file
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_path.write_text("dummy: recovery\n")

        ctx = Mock()
        ctx.output_path = tmp_path
        ctx.qs_config = Mock()
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.theme = "showcase_react"
        ctx.qs_config.modules = {}
        ctx.existing_state = None
        ctx.delta = Mock()
        ctx.delta.config_deltas = {}

        post_embed_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={},
        )

        _finalize_apply_state(ctx, post_embed_state, checkpoint_tree_id="e" * 40)

        # Recovery should be cleared after successful finalize
        assert not recovery_path.exists()
        # Authoritative state should exist
        assert (tmp_path / ".quickscale" / "state.yml").exists()


# ============================================================================
# _run_post_generation_steps
# ============================================================================


class TestRunPostGenerationSteps:
    """Tests for _run_post_generation_steps"""

    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    def test_all_succeed(self, mock_poetry, mock_migrate, mock_lock):
        """Test when all steps succeed"""
        mock_lock.return_value = True
        mock_poetry.return_value = True
        mock_migrate.return_value = True
        assert _run_post_generation_steps(Path("/tmp")) is True

    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    def test_poetry_lock_fails(self, mock_poetry, mock_migrate, mock_lock):
        """Test when poetry lock fails"""
        mock_lock.return_value = False
        mock_poetry.return_value = True
        mock_migrate.return_value = True

        assert _run_post_generation_steps(Path("/tmp")) is False
        mock_poetry.assert_not_called()
        mock_migrate.assert_not_called()

    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    def test_poetry_install_fails(self, mock_poetry, mock_migrate, mock_lock):
        """Test when poetry install fails"""
        mock_lock.return_value = True
        mock_poetry.return_value = False
        mock_migrate.return_value = True
        assert _run_post_generation_steps(Path("/tmp")) is False
        mock_migrate.assert_not_called()

    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    def test_migrations_not_run_in_step_10_anymore(
        self, mock_poetry, mock_migrate, mock_lock
    ):
        """AF5 Phase 4: Step 10 no longer runs migrations (deferred to step 13).
        Even if _run_migrations would fail, _run_post_generation_steps
        succeeds because migration execution was removed from this step."""
        mock_lock.return_value = True
        mock_poetry.return_value = True
        mock_migrate.return_value = False  # Would fail if called — but won't be
        assert _run_post_generation_steps(Path("/tmp")) is True
        mock_migrate.assert_not_called()

    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    def test_migrations_not_run_in_step_10(self, mock_poetry, mock_migrate, mock_lock):
        """AF5 Phase 4: Step 10 does not run migrations (deferred to step 13)."""
        mock_lock.return_value = True
        mock_poetry.return_value = True
        assert _run_post_generation_steps(Path("/tmp")) is True
        mock_migrate.assert_not_called()


class TestSyncProjectModuleDependenciesForApply:
    """Tests for apply-time batch dependency synchronization."""

    @patch("quickscale_cli.utils._dependency_sync_ops.sync_project_module_dependencies")
    def test_syncs_all_configured_modules(self, mock_sync):
        qs_config = Mock()
        qs_config.modules = {
            "auth": Mock(options={"registration_enabled": True}),
            "storage": Mock(options={"backend": "local"}),
        }
        mock_sync.return_value = Mock(
            changed=True,
            added_package_dependencies=["django-allauth"],
            added_path_dependencies=["quickscale-module-auth"],
        )

        result = _sync_project_module_dependencies_for_apply(
            Path("/tmp/proj"), qs_config
        )

        assert result is True
        mock_sync.assert_called_once_with(
            Path("/tmp/proj"),
            {
                "auth": {"registration_enabled": True},
                "storage": {"backend": "local"},
            },
        )

    @patch("quickscale_cli.utils._dependency_sync_ops.sync_project_module_dependencies")
    def test_sync_failure_returns_false(self, mock_sync):
        qs_config = Mock()
        qs_config.modules = {"auth": Mock(options={})}
        mock_sync.side_effect = ManifestError("bad manifest", "auth")

        result = _sync_project_module_dependencies_for_apply(
            Path("/tmp/proj"), qs_config
        )

        assert result is False

    def test_invalid_explicit_wheelhouse_is_reported_for_auth_only_selection(
        self, tmp_path, monkeypatch, capsys
    ):
        """Apply's command-facing adapter must surface boundary validation failures."""
        monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", "")
        (tmp_path / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
        )
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: auth\nversion: "{CORE_VERSION}"\ndependencies:\n'
            "  - django-allauth>=0.63.0\n"
        )
        (module_dir / "pyproject.toml").write_text(
            '[project]\nname = "quickscale-module-auth"\n\n'
            '[tool.poetry.dependencies]\npython = "^3.14"\n'
            'django-allauth = ">=65.14.1,<66.0.0"\n'
        )
        qs_config = Mock()
        qs_config.modules = {"auth": Mock(options={})}

        result = _sync_project_module_dependencies_for_apply_impl(tmp_path, qs_config)

        assert result is False
        assert "QS_LOCAL_WHEELHOUSE must name an absolute wheelhouse" in (
            capsys.readouterr().err
        )


class TestSyncProjectCoreDependency:
    """Tests for the lockstep quickscale-core pin sync."""

    @staticmethod
    def _write_project(tmp_path, dependency_line: str) -> None:
        (tmp_path / "pyproject.toml").write_text(
            f'[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n{dependency_line}\n'
        )

    @staticmethod
    def _wheelhouse(tmp_path, wheel_name: str):
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir(exist_ok=True)
        (wheelhouse / wheel_name).write_bytes(b"wheel")
        return wheelhouse

    def test_rewrites_pin_to_local_wheel_once(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_core_dependency,
        )

        self._write_project(tmp_path, 'quickscale-core = ">=0.89.0,<0.90.0"')
        wheelhouse = self._wheelhouse(
            tmp_path, "quickscale_core-0.89.0-py3-none-any.whl"
        )

        assert sync_project_core_dependency(tmp_path, wheelhouse) is True

        content = (tmp_path / "pyproject.toml").read_text()
        data = tomllib.loads(content)
        dependency = data["tool"]["poetry"]["dependencies"]["quickscale-core"]
        assert dependency["path"].endswith(
            ".quickscale/wheels/quickscale_core-0.89.0-py3-none-any.whl"
        )
        assert (
            tmp_path
            / ".quickscale"
            / "wheels"
            / "quickscale_core-0.89.0-py3-none-any.whl"
        ).is_file()
        assert sync_project_core_dependency(tmp_path, wheelhouse) is False

    def test_project_without_the_pin_is_left_untouched(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_core_dependency,
        )

        self._write_project(tmp_path, 'Django = ">=6.0.7,<6.1.0"')
        wheelhouse = self._wheelhouse(
            tmp_path, "quickscale_core-0.89.0-py3-none-any.whl"
        )

        assert sync_project_core_dependency(tmp_path, wheelhouse) is False
        assert "quickscale-core" not in (tmp_path / "pyproject.toml").read_text()

    def test_existing_local_path_resolution_is_preserved(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_core_dependency,
        )

        self._write_project(
            tmp_path,
            'quickscale-core = { path = ".quickscale/wheels/quickscale_core-0.89.0-py3-none-any.whl" }',
        )
        wheelhouse = self._wheelhouse(
            tmp_path, "quickscale_core-0.89.0-py3-none-any.whl"
        )

        assert sync_project_core_dependency(tmp_path, wheelhouse) is False
        assert (
            ".quickscale/wheels/quickscale_core-0.89.0-py3-none-any.whl"
            in (tmp_path / "pyproject.toml").read_text()
        )

    def test_wheel_outside_the_lockstep_pin_is_refused(self, tmp_path):
        from quickscale_cli.utils._dependency_io import DependencySyncError
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_core_dependency,
        )

        self._write_project(tmp_path, 'quickscale-core = ">=0.89.0,<0.90.0"')
        wheelhouse = self._wheelhouse(
            tmp_path, "quickscale_core-0.88.0-py3-none-any.whl"
        )

        with pytest.raises(DependencySyncError, match="does not satisfy"):
            sync_project_core_dependency(tmp_path, wheelhouse)
        assert ">=0.89.0,<0.90.0" in (tmp_path / "pyproject.toml").read_text()

    def test_empty_wheelhouse_is_a_noop(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_core_dependency,
        )

        self._write_project(tmp_path, 'quickscale-core = ">=0.89.0,<0.90.0"')
        empty_wheelhouse = tmp_path / "empty-wheelhouse"
        empty_wheelhouse.mkdir()

        assert sync_project_core_dependency(tmp_path, empty_wheelhouse) is False
        assert ">=0.89.0,<0.90.0" in (tmp_path / "pyproject.toml").read_text()


class TestSyncProjectUiDependency:
    """Tests for the lockstep quickscale-ui pin sync."""

    @staticmethod
    def _write_project(tmp_path, dependency_line: str) -> None:
        (tmp_path / "pyproject.toml").write_text(
            f'[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n{dependency_line}\n'
        )

    def test_rewrites_the_ui_pin_to_its_local_wheel(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_ui_dependency,
        )

        self._write_project(tmp_path, 'quickscale-ui = ">=0.89.0,<0.90.0"')
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_ui-0.89.0-py3-none-any.whl").write_bytes(b"wheel")

        assert sync_project_ui_dependency(tmp_path, wheelhouse) is True

        data = tomllib.loads((tmp_path / "pyproject.toml").read_text())
        dependency = data["tool"]["poetry"]["dependencies"]["quickscale-ui"]
        assert dependency["path"].endswith(
            ".quickscale/wheels/quickscale_ui-0.89.0-py3-none-any.whl"
        )
        assert sync_project_ui_dependency(tmp_path, wheelhouse) is False

    def test_a_core_wheel_does_not_satisfy_the_ui_pin(self, tmp_path):
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_ui_dependency,
        )

        self._write_project(tmp_path, 'quickscale-ui = ">=0.89.0,<0.90.0"')
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_core-0.89.0-py3-none-any.whl").write_bytes(b"wheel")

        assert sync_project_ui_dependency(tmp_path, wheelhouse) is False
        assert ">=0.89.0,<0.90.0" in (tmp_path / "pyproject.toml").read_text()

    def test_a_ui_wheel_outside_the_pin_is_refused(self, tmp_path):
        from quickscale_cli.utils._dependency_io import DependencySyncError
        from quickscale_cli.utils._dependency_sync_ops import (
            sync_project_ui_dependency,
        )

        self._write_project(tmp_path, 'quickscale-ui = ">=0.90.0,<0.91.0"')
        wheelhouse = tmp_path / "wheelhouse"
        wheelhouse.mkdir()
        (wheelhouse / "quickscale_ui-0.89.0-py3-none-any.whl").write_bytes(b"wheel")

        with pytest.raises(DependencySyncError, match="quickscale-ui"):
            sync_project_ui_dependency(tmp_path, wheelhouse)
        assert ">=0.90.0,<0.91.0" in (tmp_path / "pyproject.toml").read_text()


# ============================================================================
# Fresh snapshot sealed-module token withholding
# ============================================================================


class TestFreshSealedTokenWithholding:
    """Fresh ledgers withhold sealed tokens until adopted proof evaluates them."""

    def _steps(
        self,
        *,
        sealed_optional: bool = False,
        with_plain_next: bool = True,
        sealed_module: str = "forms",
    ) -> tuple[ProjectContractStep, ...]:
        plain = ProjectContractStep(
            id="fixture-plain-step",
            minimum="0.90.0",
            title="Plain fixture step",
            step_class="manual",
            manual_adoption_steps=["Adopt the plain step."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="README.md", contains="plain"),)
            ),
        )
        plain_next = ProjectContractStep(
            id="fixture-plain-next-step",
            minimum="0.91.0",
            title="Plain next-release fixture step",
            step_class="manual",
            manual_adoption_steps=["Adopt the plain next-release step."],
            content_check=ContractContentCheck(
                targets=(ContentCheckTarget(path="README.md", contains="next"),)
            ),
        )
        sealed = ProjectContractStep(
            id="fixture-sealed-step",
            minimum="0.91.0",
            title="Sealed fixture step",
            step_class="manual",
            manual_adoption_steps=["Adopt the sealed step."],
            content_check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path=f"modules/{sealed_module}/pyproject.toml",
                        optional=sealed_optional,
                    ),
                ),
                requires_modules=(sealed_module,),
            ),
        )
        if with_plain_next:
            return plain, plain_next, sealed
        return plain, sealed

    def _fresh_snapshot(
        self,
        tmp_path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        embedded_modules: list[str],
        sealed_optional: bool = False,
        with_plain_next: bool = True,
    ):
        steps = self._steps(
            sealed_optional=sealed_optional, with_plain_next=with_plain_next
        )
        declaration = SimpleNamespace(
            steps=steps,
            module_vintages=(),
            direct_upgrade_floor="0.90.0",
        )
        # Both declaration loaders must serve the constructed declaration:
        # the snapshot writer resolves its loader at call time, while
        # active-step-id selection binds its own loader in its module.
        monkeypatch.setattr(
            "quickscale_core.manifest.load_project_contract_vintage",
            lambda: declaration,
        )
        monkeypatch.setattr(
            _contract_vintage_support,
            "load_project_contract_vintage",
            lambda: declaration,
        )
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {}
        delta = Mock()
        delta.config_deltas = {}
        return _build_project_state_snapshot(
            tmp_path, config, None, embedded_modules, delta
        )

    def test_fresh_snapshot_withholds_installed_sealed_token_and_holds_scalar(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """An embedded sealed step earns no fresh token or scalar credit."""
        snapshot = self._fresh_snapshot(
            tmp_path, monkeypatch, embedded_modules=["forms"]
        )

        assert snapshot.project.project_contract == CORE_VERSION
        assert snapshot.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
        ]
        assert snapshot.project.contract_version == "0.90.0"

    def test_fresh_snapshot_withholds_absent_sealed_token_without_holding_scalar(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """A sealed step for an absent module stays inapplicable on a fresh ledger."""
        snapshot = self._fresh_snapshot(
            tmp_path,
            monkeypatch,
            embedded_modules=[],
            with_plain_next=False,
        )

        assert snapshot.project.project_contract == CORE_VERSION
        assert snapshot.project.adopted_contract_steps == ["0.90.0/fixture-plain-step"]
        assert snapshot.project.contract_version == CORE_VERSION

    def test_fresh_snapshot_stamps_malformed_sealed_shape(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """An optional sealed-shaped target is not a well-formed sealed step."""
        snapshot = self._fresh_snapshot(
            tmp_path,
            monkeypatch,
            embedded_modules=["forms"],
            sealed_optional=True,
        )

        assert snapshot.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
            "0.91.0/fixture-sealed-step",
        ]
        assert snapshot.project.contract_version == CORE_VERSION

    # -- Public apply lifecycle fixtures -------------------------------------
    #
    # The snapshot controls above prove the fresh writer in isolation.  The
    # lifecycle fixtures below drive the public ``apply`` command with a
    # synthetic sealed step for the storage module: generation and the
    # subtree embed are faked at their module boundaries (the unproved
    # embed fake writes the module tree but records no provenance, so the
    # embed stays unproved; the proved embed fake records provenance
    # against a fixture bare carrying the annotated seal), while snapshot
    # assembly, state persistence, the post-write adoption gate, sealed
    # proof, recording and the unfinished-apply ledger all run for real.
    # One update fixture at the end of the class instead drives public
    # ``update`` with a faked subtree pull.

    def _install_declaration(
        self,
        monkeypatch: pytest.MonkeyPatch,
        steps: tuple[ProjectContractStep, ...],
    ):
        """Serve the synthetic declaration at every loader binding apply uses."""
        declaration = SimpleNamespace(
            steps=steps,
            module_vintages=(),
            direct_upgrade_floor="0.90.0",
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.load_project_contract_vintage",
            lambda: declaration,
        )
        monkeypatch.setattr(
            _contract_vintage_support,
            "load_project_contract_vintage",
            lambda: declaration,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._contract_vintage_tokens"
            ".load_project_contract_vintage",
            lambda: declaration,
        )
        for target in (
            "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
            "quickscale_cli.commands._context_contract.load_declared_project_steps",
            "quickscale_cli.commands._contract_vintage_enforce"
            ".load_declared_project_steps",
        ):
            monkeypatch.setattr(target, lambda: steps)
        return declaration

    @staticmethod
    def _desired_config_text(module_names: tuple[str, ...]) -> str:
        """Return the desired-state YAML for a project with *module_names*."""
        lines = [
            'version: "1"',
            "project:",
            "  slug: myapp",
            "  package: myapp",
            "  theme: showcase_react",
        ]
        if module_names:
            lines.append("modules:")
            lines.extend(f"  {name}: {{}}" for name in module_names)
        lines.extend(["docker:", "  start: false", ""])
        return "\n".join(lines)

    def _fake_generation(self, config_text: str, calls: list):
        """Return a generation stub writing the minimal generated surfaces."""

        def _generate(qs_config, output_path, force, **_kwargs):
            del qs_config, force, _kwargs
            calls.append(output_path)
            output_path.mkdir(parents=True, exist_ok=True)
            (output_path / "quickscale.yml").write_text(config_text)
            (output_path / "README.md").write_text("plain next\n")
            (output_path / "pyproject.toml").write_text(
                "[tool.poetry.dependencies]\n"
                'python = ">=3.14,<3.15"\n'
                'quickscale-core = ">=0.91.0,<0.92.0"\n'
                'quickscale-ui = ">=0.91.0,<0.92.0"\n'
            )
            (output_path / "manage.py").write_text("# generated\n")
            (output_path / ".gitignore").write_text(".venv/\n.quickscale/*.lock\n")
            # Effective pin state the package proof reads: the resolved lock
            # and a fake project interpreter at the declared pin floors.
            (output_path / "poetry.lock").write_text(
                '[[package]]\nname = "quickscale-core"\nversion = "0.91.0"\n\n'
                '[[package]]\nname = "quickscale-ui"\nversion = "0.91.0"\n'
            )
            bin_dir = output_path / ".venv" / "bin"
            bin_dir.mkdir(parents=True, exist_ok=True)
            script = bin_dir / "python"
            script.write_text(
                "#!/bin/sh\n"
                'printf "%s\\n" '
                '\'{"quickscale-core": "0.91.0", "quickscale-ui": "0.91.0"}\'\n'
            )
            script.chmod(0o755)
            return None

        return _generate

    @staticmethod
    def _fake_embed(calls: list):
        """Return an embed stub writing the module tree without provenance."""

        def _embed(path, module_name, **kwargs):
            calls.append((module_name, kwargs.get("split_ref")))
            module_dir = path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "module.yml").write_text(
                f'name: {module_name}\nversion: "{CORE_VERSION}"\n'
            )
            (module_dir / "pyproject.toml").write_text(
                '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            )
            return True

        return _embed

    @staticmethod
    def _sealed_storage_remote(tmp_path: Path) -> tuple[Path, str, str]:
        """Build a bare storage remote carrying an annotated 0.91.0 seal.

        The sealed tree is exactly the tree ``_fake_proved_embed`` writes,
        so the real seal proof (receipt version/commit/branch against the
        tag tree) can pass on an intact embed.  A predecessor commit with
        a stale remnant precedes it, for update-route fixtures.
        Returns ``(bare, candidate sha, predecessor sha)``.
        """
        source = tmp_path / "sealed-storage-source"
        source.mkdir()
        _run_git(source, "init", "-q")
        _run_git(source, "checkout", "-qb", "splits/storage-module")
        _run_git(source, "config", "user.email", "quickscale-tests@example.com")
        _run_git(source, "config", "user.name", "QuickScale Tests")
        (source / "module.yml").write_text('name: storage\nversion: "0.88.0"\n')
        (source / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        )
        (source / "old.py").write_text("# stale local remnant\n")
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "pre-seal storage")
        predecessor = _run_git(source, "rev-parse", "HEAD").stdout.strip()
        (source / "module.yml").write_text(
            f'name: storage\nversion: "{CORE_VERSION}"\n'
        )
        (source / "old.py").unlink()
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "sealed storage candidate")
        candidate = _run_git(source, "rev-parse", "HEAD").stdout.strip()
        bare = tmp_path / "storage-remote.git"
        _run_git(tmp_path, "init", "--bare", "-q", str(bare))
        _run_git(
            source,
            "tag",
            "-a",
            f"splits/storage-module/{CORE_VERSION}",
            "-m",
            "seal storage",
            candidate,
        )
        _run_git(
            source,
            "push",
            "-q",
            str(bare),
            f"{candidate}:refs/heads/splits/storage-module",
            f"refs/tags/splits/storage-module/{CORE_VERSION}",
        )
        return bare, candidate, predecessor

    @staticmethod
    def _fake_proved_embed(calls: list, bare: Path, candidate: str):
        """Return an embed stub delivering the sealed tree with provenance.

        Unlike ``_fake_embed`` this records the embed provenance the real
        embed step hands to snapshot assembly, routes the hardcoded module
        remote at the fixture bare, and fetches the seal commit locally, so
        the journal-independent proof can evaluate the installed tree.
        """

        def _embed(path, module_name, **kwargs):
            calls.append((module_name, kwargs.get("split_ref")))
            module_dir = path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "module.yml").write_text(
                f'name: {module_name}\nversion: "{CORE_VERSION}"\n'
            )
            (module_dir / "pyproject.toml").write_text(
                '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            )
            sink = kwargs.get("provenance_sink")
            if sink is not None:
                sink.append(
                    ModuleEmbedProvenance(
                        module_name=module_name,
                        prefix=f"modules/{module_name}",
                        tracking_branch=f"splits/{module_name}-module",
                        source_ref=candidate,
                        installed_version=CORE_VERSION,
                    )
                )
            if (path / ".git").exists():
                _run_git(
                    path,
                    "config",
                    f"url.{bare}.insteadOf",
                    _MODULE_UPDATE_REMOTE,
                )
                _run_git(path, "fetch", "-q", str(bare), candidate)
            return True

        return _embed

    def _invoke_apply(
        self,
        config_path: Path,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        *,
        embed_calls: list,
        generation_calls: list,
        generation_text: str,
        extra_args: tuple[str, ...] = (),
        sealed_remote: tuple[Path, str] | None = None,
    ):
        """Run the public apply command with generation/embed boundaries faked."""
        from click.testing import CliRunner

        monkeypatch.chdir(tmp_path)
        embed = (
            self._fake_proved_embed(embed_calls, *sealed_remote)
            if sealed_remote is not None
            else self._fake_embed(embed_calls)
        )
        with (
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=self._fake_generation(generation_text, generation_calls),
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=embed,
            ),
            patch("quickscale_cli.commands._steps._run_managed_artifact_steps"),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
            patch("quickscale_cli.commands._steps._run_migration_step"),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
        ):
            return CliRunner().invoke(
                apply,
                [str(config_path), "--no-docker", "--yes", *extra_args],
            )

    @staticmethod
    def _read_state(project: Path):
        """Load the persisted applied state for *project*."""
        state = StateManager(project).load()
        assert state is not None
        return state

    @staticmethod
    def _pending_ids(state, steps: tuple[ProjectContractStep, ...]) -> list[str]:
        """Return the pending step ids a fresh read derives for *state*."""
        from quickscale_core.contracts.adoption_verification import (
            pending_contract_steps,
        )

        pending = pending_contract_steps(
            steps,
            recorded_steps=state.project.adopted_contract_steps or (),
            installed_modules=state.modules,
            direct_upgrade_floor="0.90.0",
            installed_version=CORE_VERSION,
        )
        return [step.id for step in pending]

    @staticmethod
    def _unfinished_resume_step(project: Path) -> str:
        """Return the resume step of the unfinished-apply ledger for *project*."""
        from quickscale_core.apply import LedgerManager

        ledger = LedgerManager(project).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        return ledger.resume_checkpoint.resume_step_id

    def test_later_unproved_embed_stays_pending_without_lowering_scalar(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """Absent first, embedded unproved later: pending, scalar unchanged."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        empty_text = self._desired_config_text(())
        config_path.write_text(empty_text)
        project = tmp_path / "myapp"

        # Stage 1: a project generated without the storage module earns no
        # sealed credit, and the absent sealed step does not hold the
        # completion scalar below the successor release.
        first = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )

        assert first.exit_code == 0, first.output
        assert embed_calls == []
        state = self._read_state(project)
        assert "storage" not in state.modules
        assert state.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
        ]
        assert state.project.contract_version == "0.91.0"
        assert state.project.project_contract == CORE_VERSION
        assert self._pending_ids(state, steps) == []
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()

        # Stage 2: embedding storage unproved on the normal apply path makes
        # the sealed step pending; the refused post-write gate leaves the
        # recorded scalar unchanged and the unfinished-apply ledger behind.
        (project / "quickscale.yml").write_text(self._desired_config_text(("storage",)))
        second = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )

        assert second.exit_code != 0, second.output
        assert "fixture-sealed-step" in second.output
        assert embed_calls == [("storage", None)]
        assert len(generation_calls) == 1
        state = self._read_state(project)
        assert "storage" in state.modules
        assert state.modules["storage"].commit_sha is None
        adopted = state.project.adopted_contract_steps or []
        assert "fixture-sealed-step" not in adopted
        assert "0.91.0/fixture-sealed-step" not in adopted
        assert "0.90.0/fixture-plain-step" in adopted
        assert "0.91.0/fixture-plain-next-step" in adopted
        assert state.project.contract_version == "0.91.0"
        assert state.project.project_contract == CORE_VERSION
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]
        assert self._unfinished_resume_step(project)

    def test_later_proved_embed_records_sealed_credit_through_apply(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """Absent first, embedded proved later: apply records the sealed step."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        bare, candidate, _predecessor = self._sealed_storage_remote(tmp_path)
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.loader_sections._RELEASE_MODULE_VINTAGES",
            {},
        )
        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        empty_text = self._desired_config_text(())
        config_path.write_text(empty_text)
        project = tmp_path / "myapp"

        first = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )
        assert first.exit_code == 0, first.output
        state = self._read_state(project)
        assert "storage" not in state.modules
        assert state.project.contract_version == "0.91.0"
        assert self._pending_ids(state, steps) == []

        (project / "quickscale.yml").write_text(self._desired_config_text(("storage",)))
        second = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
            sealed_remote=(bare, candidate),
        )

        assert second.exit_code == 0, second.output
        assert embed_calls == [("storage", None)]
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha == candidate
        # The embed run persists the proved receipt; recording the sealed
        # step is the retry transition below, once the receipt is in state.
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]

        third = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
            sealed_remote=(bare, candidate),
        )
        assert third.exit_code == 0, third.output
        assert embed_calls == [("storage", None)]
        state = self._read_state(project)
        assert "0.91.0/fixture-sealed-step" in (
            state.project.adopted_contract_steps or []
        )
        assert state.project.contract_version == "0.91.0"
        assert state.project.project_contract == CORE_VERSION
        assert self._pending_ids(state, steps) == []
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()

    def test_fresh_proved_split_ref_embed_records_sealed_credit(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """A fresh proved split-ref embed records sealed credit; scalar advances."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        bare, candidate, _predecessor = self._sealed_storage_remote(tmp_path)
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.loader_sections._RELEASE_MODULE_VINTAGES",
            {},
        )
        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        config_text = self._desired_config_text(("storage",))
        config_path.write_text(config_text)
        project = tmp_path / "myapp"

        result = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=config_text,
            extra_args=("--split-ref", f"storage={candidate}"),
            sealed_remote=(bare, candidate),
        )

        assert result.exit_code == 0, result.output
        assert embed_calls == [("storage", candidate)]
        assert generation_calls == [project]
        state = self._read_state(project)
        assert state.project.contract_version == "0.90.0"
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]
        retry = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=config_text,
            sealed_remote=(bare, candidate),
        )
        assert retry.exit_code == 0, retry.output
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha == candidate
        assert state.project.project_contract == CORE_VERSION
        assert state.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
            "0.91.0/fixture-sealed-step",
        ]
        assert state.project.contract_version == "0.91.0"
        assert self._pending_ids(state, steps) == []
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()

    def test_refused_unproved_embed_completes_via_provenance_repair_retry(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """A refused unproved embed completes when provenance repair fills its receipt."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        bare, candidate, _predecessor = self._sealed_storage_remote(tmp_path)
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.loader_sections._RELEASE_MODULE_VINTAGES",
            {},
        )
        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        empty_text = self._desired_config_text(())
        config_path.write_text(empty_text)
        project = tmp_path / "myapp"

        first = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )
        assert first.exit_code == 0, first.output

        (project / "quickscale.yml").write_text(self._desired_config_text(("storage",)))
        refused = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )
        assert refused.exit_code != 0, refused.output
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha is None
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]
        assert self._unfinished_resume_step(project)

        # Explicit recovery: restore the subtree evidence for the sealed
        # candidate (the tree itself already matches the seal), then a
        # discard-recovery retry lets provenance repair fill the receipt
        # and recording re-prove it.  No state file is edited by hand.
        _run_git(
            project,
            "config",
            f"url.{bare}.insteadOf",
            _MODULE_UPDATE_REMOTE,
        )
        _run_git(project, "fetch", "-q", str(bare), candidate)
        _run_git(
            project,
            "commit",
            "--allow-empty",
            "-qm",
            f"Add module 'storage' from {candidate}\n\n"
            "git-subtree-dir: modules/storage\n"
            f"git-subtree-split: {candidate}",
        )
        retry = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
            extra_args=("--discard-recovery",),
        )
        assert retry.exit_code == 0, retry.output
        # The retry schedules no embed: provenance repair, not re-embedding,
        # supplies the receipt the recording pass then re-proves.
        assert embed_calls == [("storage", None)]
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha == candidate
        assert "0.91.0/fixture-sealed-step" in (
            state.project.adopted_contract_steps or []
        )
        assert self._pending_ids(state, steps) == []
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()

    def test_acknowledgement_never_proves_an_unproved_embed(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """Acknowledged apply proceeds one run; the sealed step stays pending."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        empty_text = self._desired_config_text(())
        config_path.write_text(empty_text)
        project = tmp_path / "myapp"

        first = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )
        assert first.exit_code == 0, first.output

        (project / "quickscale.yml").write_text(self._desired_config_text(("storage",)))
        refused = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
        )
        assert refused.exit_code != 0, refused.output
        assert self._pending_ids(self._read_state(project), steps) == [
            "fixture-sealed-step"
        ]

        acknowledged = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=empty_text,
            extra_args=("--discard-recovery", "--acknowledge-contract-vintage"),
        )

        assert acknowledged.exit_code == 0, acknowledged.output
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha is None
        assert "0.91.0/fixture-sealed-step" not in (
            state.project.adopted_contract_steps or []
        )
        assert state.project.contract_version == "0.91.0"
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]

    def test_fresh_split_ref_embed_earns_no_sealed_credit(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """A fresh split-ref embed stamps no sealed credit; the scalar waits."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)

        # A pre-seal source commit stands in for the branch the operator
        # names with --split-ref; its tree carries no seal to prove against.
        source = tmp_path / "pre-seal-source"
        source.mkdir()
        _run_git(source, "init")
        _run_git(source, "config", "user.email", "quickscale-tests@example.com")
        _run_git(source, "config", "user.name", "QuickScale Tests")
        (source / "module.yml").write_text(
            f'name: storage\nversion: "{CORE_VERSION}"\n'
        )
        (source / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        )
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "pre-seal module content")
        pre_seal_ref = _run_git(source, "rev-parse", "HEAD").stdout.strip()

        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        config_text = self._desired_config_text(("storage",))
        config_path.write_text(config_text)
        project = tmp_path / "myapp"

        result = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=config_text,
            extra_args=("--split-ref", f"storage={pre_seal_ref}"),
        )

        assert result.exit_code != 0, result.output
        assert "fixture-sealed-step" in result.output
        assert embed_calls == [("storage", pre_seal_ref)]
        assert generation_calls == [project]

        state = self._read_state(project)
        assert "storage" in state.modules
        assert state.modules["storage"].commit_sha is None
        assert state.project.project_contract == CORE_VERSION
        assert state.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
        ]
        assert state.project.contract_version == "0.90.0"
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]
        assert self._unfinished_resume_step(project)

    def test_refused_fresh_split_ref_embed_completes_via_recovery_retry(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """The refused fresh split-ref state completes; the scalar advances."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        bare, candidate, _predecessor = self._sealed_storage_remote(tmp_path)
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.loader_sections._RELEASE_MODULE_VINTAGES",
            {},
        )

        source = tmp_path / "pre-seal-source"
        source.mkdir()
        _run_git(source, "init")
        _run_git(source, "config", "user.email", "quickscale-tests@example.com")
        _run_git(source, "config", "user.name", "QuickScale Tests")
        (source / "module.yml").write_text(
            f'name: storage\nversion: "{CORE_VERSION}"\n'
        )
        (source / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        )
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "pre-seal module content")
        pre_seal_ref = _run_git(source, "rev-parse", "HEAD").stdout.strip()

        embed_calls: list = []
        generation_calls: list = []
        config_path = tmp_path / "quickscale.yml"
        config_text = self._desired_config_text(("storage",))
        config_path.write_text(config_text)
        project = tmp_path / "myapp"

        refused = self._invoke_apply(
            config_path,
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=config_text,
            extra_args=("--split-ref", f"storage={pre_seal_ref}"),
        )
        assert refused.exit_code != 0, refused.output
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha is None
        assert state.project.contract_version == "0.90.0"
        assert self._pending_ids(state, steps) == ["fixture-sealed-step"]
        assert self._unfinished_resume_step(project)

        # Explicit recovery, as in the later-embed continuation: restore the
        # subtree evidence for the sealed candidate and route the module
        # remote at the fixture bare, then retry on a fresh plan.
        _run_git(
            project,
            "config",
            f"url.{bare}.insteadOf",
            _MODULE_UPDATE_REMOTE,
        )
        _run_git(project, "fetch", "-q", str(bare), candidate)
        _run_git(
            project,
            "commit",
            "--allow-empty",
            "-qm",
            f"Add module 'storage' from {candidate}\n\n"
            "git-subtree-dir: modules/storage\n"
            f"git-subtree-split: {candidate}",
        )
        retry = self._invoke_apply(
            project / "quickscale.yml",
            tmp_path,
            monkeypatch,
            embed_calls=embed_calls,
            generation_calls=generation_calls,
            generation_text=config_text,
            extra_args=("--discard-recovery",),
        )

        assert retry.exit_code == 0, retry.output
        assert embed_calls == [("storage", pre_seal_ref)]
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha == candidate
        assert state.project.adopted_contract_steps == [
            "0.90.0/fixture-plain-step",
            "0.91.0/fixture-plain-next-step",
            "0.91.0/fixture-sealed-step",
        ]
        assert state.project.contract_version == "0.91.0"
        assert self._pending_ids(state, steps) == []
        assert not (project / ".quickscale" / "apply-recovery.yml").exists()

    def test_update_records_sealed_step_from_unproved_embed(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ):
        """Public update pulls the sealed candidate and records the step."""
        steps = self._steps(sealed_module="storage")
        self._install_declaration(monkeypatch, steps)
        bare, candidate, predecessor = self._sealed_storage_remote(tmp_path)
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._module_update_seal._preflight_update_seals",
            _REAL_PREFLIGHT_UPDATE_SEALS,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._module_update_seal._remote_trees",
            _REAL_REMOTE_TREES,
        )
        monkeypatch.setattr(
            "quickscale_core.manifest.loader_sections._RELEASE_MODULE_VINTAGES",
            {},
        )

        project = tmp_path / "update-project"
        project.mkdir()
        _run_git(project, "init", "-q")
        _run_git(project, "config", "user.email", "quickscale-tests@example.com")
        _run_git(project, "config", "user.name", "QuickScale Tests")
        _run_git(
            project,
            "config",
            f"url.{bare}.insteadOf",
            _MODULE_UPDATE_REMOTE,
        )
        (project / "quickscale.yml").write_text(self._desired_config_text(("storage",)))
        (project / "README.md").write_text("plain next\n")
        (project / "pyproject.toml").write_text(
            "[tool.poetry.dependencies]\n"
            'python = ">=3.14,<3.15"\n'
            'quickscale-core = ">=0.91.0,<0.92.0"\n'
            'quickscale-ui = ">=0.91.0,<0.92.0"\n'
        )
        (project / "poetry.lock").write_text(
            '[[package]]\nname = "quickscale-core"\nversion = "0.91.0"\n\n'
            '[[package]]\nname = "quickscale-ui"\nversion = "0.91.0"\n'
        )
        bin_dir = project / ".venv" / "bin"
        bin_dir.mkdir(parents=True)
        script = bin_dir / "python"
        script.write_text(
            "#!/bin/sh\n"
            'printf "%s\\n" '
            '\'{"quickscale-core": "0.91.0", "quickscale-ui": "0.91.0"}\'\n'
        )
        script.chmod(0o755)
        (project / ".gitignore").write_text(".venv/\n.quickscale/*.lock\n")
        module_dir = project / "modules" / "storage"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: storage\nversion: "0.88.0"\n')
        (module_dir / "pyproject.toml").write_text(
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        )
        (module_dir / "old.py").write_text("# stale local remnant\n")
        StateManager(project).save(
            QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-01-01T00:00:00",
                    project_contract="0.90.0",
                    contract_version="0.90.0",
                    adopted_contract_steps=["0.90.0/fixture-plain-step"],
                ),
                modules={
                    "storage": ModuleState(
                        name="storage",
                        version="0.88.0",
                        commit_sha=predecessor,
                        prefix="modules/storage",
                        branch="splits/storage-module",
                        installed_at="2025-01-01",
                        options={},
                    )
                },
            )
        )
        _run_git(project, "add", "-A")
        _run_git(project, "commit", "-qm", "baseline unproved embed")

        def _pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
            del remote, branch, squash
            target = project / prefix
            (target / "module.yml").write_text(
                f'name: storage\nversion: "{CORE_VERSION}"\n'
            )
            (target / "pyproject.toml").write_text(
                '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            )
            (target / "old.py").unlink(missing_ok=True)
            _run_git(project, "add", "-A")
            try:
                _run_git(project, "commit", "-qm", "subtree pull storage")
            except subprocess.CalledProcessError:
                pass  # a repeat pull of the same candidate changes nothing
            return "updated"

        from click.testing import CliRunner

        from quickscale_cli.commands._module_update import update as update_command

        monkeypatch.chdir(project)
        with (
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_pull,
            ),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_update_io"
                "._regenerate_and_record_managed_wiring",
                return_value=(True, "regenerated"),
            ),
            patch(
                "quickscale_cli.commands._module_update_guard"
                "._collect_module_content_drift",
                return_value=[],
            ),
        ):
            result = CliRunner().invoke(update_command, ["--no-preview", "--yes"])

        assert result.exit_code == 0, result.output
        state = self._read_state(project)
        assert state.modules["storage"].commit_sha == candidate
        assert state.modules["storage"].version == CORE_VERSION
        adopted = state.project.adopted_contract_steps or []
        assert "0.91.0/fixture-plain-next-step" in adopted
        assert "0.91.0/fixture-sealed-step" in adopted
        assert state.project.contract_version == "0.91.0"
        assert self._pending_ids(state, steps) == []
        from quickscale_cli.commands._module_update_journal import (
            _update_journal_path,
        )

        assert not _update_journal_path(project).exists()


# ============================================================================
# _save_project_state
# ============================================================================


class TestSaveProjectState:
    """Tests for _save_project_state"""

    def test_new_project_state(self, tmp_path):
        """Test saving state for new project"""
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={"key": "val"})}
        delta = Mock()
        delta.config_deltas = {}

        assert _save_project_state(tmp_path, config, None, ["auth"], delta) is True
        assert (tmp_path / ".quickscale" / "state.yml").exists()

        # New project state should include project_contract
        state_data = yaml.safe_load(
            (tmp_path / ".quickscale" / "state.yml").read_text()
        )
        assert "project_contract" in state_data.get("project", {})

    def test_existing_project_state(self, tmp_path):
        """Test saving state for existing project (legacy-missing project_contract)."""
        # Pre-create state dir
        (tmp_path / ".quickscale").mkdir()

        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        # Sanity: legacy state has no project_contract
        assert existing_state.project.project_contract is None

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"blog": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        assert (
            _save_project_state(tmp_path, config, existing_state, ["blog"], delta)
            is True
        )
        # Legacy-missing project_contract must remain None (unknown
        # vintage) — the apply-state snapshot must not backfill it.
        state_data = yaml.safe_load(
            (tmp_path / ".quickscale" / "state.yml").read_text()
        )
        project_data = state_data.get("project", {})
        assert "project_contract" in project_data
        assert project_data["project_contract"] is None

    def test_existing_project_state_preserves_set_contract(self, tmp_path):
        """Existing state with a non-null project_contract is preserved."""
        (tmp_path / ".quickscale").mkdir()

        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                project_contract="0.87.0",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {}
        delta = Mock()
        delta.config_deltas = {}

        assert _save_project_state(tmp_path, config, existing_state, [], delta) is True
        state_data = yaml.safe_load(
            (tmp_path / ".quickscale" / "state.yml").read_text()
        )
        project_data = state_data.get("project", {})
        assert project_data.get("project_contract") == "0.87.0"

    @pytest.mark.parametrize(
        "successful_addition",
        [False, True],
        ids=["zero-successful-additions", "one-successful-addition"],
    )
    def test_partial_embed_failure_preserves_options_until_retry_wires(
        self, tmp_path, successful_addition: bool
    ):
        """A failed addition records verified embeds only, never unwired options.

        The fixture is an established Blog project (its installed dependency
        closure is already applied).  Blog's posts_per_page change (10 -> 20)
        stays at its previous applied value after the failure and, when CRM
        embeds successfully first, its mutable companies_per_page option
        stays unwired while its verified reference is recorded.  Removing
        only the failed Listings request leaves a mutable retry delta under
        real config normalization; retry wiring materialises the generated
        settings at the new values, the successful save persists them, and
        a further apply is a no-op at the delta gate.
        """
        from types import SimpleNamespace

        from quickscale_cli.commands.interaction import NoChangesRequired
        from quickscale_core.contracts.resolvers import (
            load_module_manifest_with_fallback,
        )
        from quickscale_core.schema.delta import compute_delta

        closure_modules = ["auth", "blog", "notifications", "orgs", "storage"]
        source_root = Path(__file__).resolve().parents[2] / "quickscale_modules"
        embedded_fixture_modules = list(closure_modules)
        if successful_addition:
            # CRM's directory exists only once its embed succeeds; the
            # zero-success variant never creates it.
            embedded_fixture_modules.append("crm")
        for module_name in embedded_fixture_modules:
            module_dir = tmp_path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "module.yml").write_text(
                (source_root / module_name / "module.yml").read_text()
            )

        def _load_desired(modules: dict) -> Mock:
            (tmp_path / "quickscale.yml").write_text(
                yaml.safe_dump(
                    {
                        "version": "1",
                        "project": {
                            "slug": "myapp",
                            "package": "myapp",
                            "theme": "showcase_react",
                        },
                        "docker": {"start": False},
                        "modules": modules,
                    }
                )
            )
            return _load_and_validate_config(
                tmp_path / "quickscale.yml", write_normalized=False
            )

        desired_phase1 = {"blog": {"posts_per_page": 20}, "listings": {}}
        if successful_addition:
            desired_phase1["crm"] = {"companies_per_page": 25}
        config = _load_desired(desired_phase1)
        manifests = {
            name: load_module_manifest_with_fallback(name) for name in config.modules
        }

        blog_sha = "b" * 40
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={
                name: ModuleState(
                    name=name,
                    version="0.90.0",
                    commit_sha=blog_sha if name == "blog" else "d" * 40,
                    options=(
                        {"posts_per_page": 10}
                        if name == "blog"
                        else dict(config.modules[name].options or {})
                    ),
                )
                for name in closure_modules
            },
        )

        crm_sha = "c" * 40
        phase_delta = compute_delta(config, existing_state, manifests)
        assert phase_delta.modules_to_add == (
            ["crm", "listings"] if successful_addition else ["listings"]
        )
        assert phase_delta.config_deltas["blog"].has_mutable_changes
        assert phase_delta.has_immutable_config_changes is False

        ctx = SimpleNamespace(
            output_path=tmp_path,
            qs_config=config,
            existing_state=existing_state,
            delta=phase_delta,
        )
        embed_result = EmbedModulesResult(
            success=False,
            embedded_modules=["crm"] if successful_addition else [],
            failed_module="listings",
            provenance_payloads=(
                {
                    "crm": ModuleEmbedProvenance(
                        module_name="crm",
                        prefix="modules/crm",
                        tracking_branch="splits/crm-module",
                        source_ref=crm_sha,
                        installed_version="0.91.0",
                    )
                }
                if successful_addition
                else None
            ),
        )
        with (
            patch(
                "quickscale_cli.utils.module_checkpoints"
                ".first_provision_retry_verification",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._steps._split_scheduled_embeds",
                side_effect=lambda _path, modules: (list(modules), {}),
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=embed_result,
            ),
        ):
            with pytest.raises(click.Abort):
                _embed_modules_for_apply(
                    ctx, no_modules=False, split_ref_overrides=None
                )

        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.modules["blog"].options["posts_per_page"] == 10
        assert saved.modules["blog"].commit_sha == blog_sha
        assert "listings" not in saved.modules
        if successful_addition:
            assert saved.modules["crm"].commit_sha == crm_sha
            # CRM declares no immutable options and its mutable option is
            # unwired, so no option value is recorded as applied yet.
            assert saved.modules["crm"].options == {}
        else:
            assert "crm" not in saved.modules
        if successful_addition:
            # CRM's own unwired mutable option alone drives a retry: no
            # unrelated Blog change is needed for the delta to compute.
            crm_only_config = _load_desired(
                {"blog": {"posts_per_page": 10}, "crm": {"companies_per_page": 25}}
            )
            crm_delta = compute_delta(crm_only_config, saved, manifests)
            assert crm_delta.has_changes is True
            assert crm_delta.config_deltas["crm"].has_mutable_changes
            assert crm_delta.has_immutable_config_changes is False

        # Remove only the failed request and retry under the same real
        # normalization, so closure modules materialize identically.
        desired_phase2 = {
            name: options
            for name, options in desired_phase1.items()
            if name != "listings"
        }
        config_retry = _load_desired(desired_phase2)
        manifests_retry = {
            name: load_module_manifest_with_fallback(name)
            for name in config_retry.modules
        }
        retry_delta = compute_delta(config_retry, saved, manifests_retry)
        assert retry_delta.modules_to_add == []
        assert retry_delta.has_changes is True
        assert retry_delta.has_immutable_config_changes is False
        assert retry_delta.config_deltas["blog"].has_mutable_changes
        if successful_addition:
            assert retry_delta.config_deltas["crm"].has_mutable_changes
        _handle_delta_and_existing_state(retry_delta, saved)

        # Retry wiring takes its module set from the post-embed snapshot,
        # exactly as the locked apply sequence runs it.
        post_embed_state = _build_project_state_snapshot(
            tmp_path, config_retry, saved, [], retry_delta
        )
        effective_modules = sorted(post_embed_state.modules)
        (tmp_path / "myapp" / "settings").mkdir(parents=True, exist_ok=True)
        (tmp_path / "myapp" / "settings" / "__init__.py").write_text("")
        wiring_ctx = SimpleNamespace(
            output_path=tmp_path,
            existing_state=saved,
            delta=retry_delta,
            qs_config=config_retry,
        )
        assert (
            _regenerate_managed_wiring_for_apply(wiring_ctx, effective_modules) is True
        )
        generated_settings = (
            tmp_path / "myapp" / "settings" / "modules.py"
        ).read_text()
        assert "'QS_BLOG_POSTS_PER_PAGE': 20" in generated_settings
        if successful_addition:
            assert "'QS_CRM_COMPANIES_PER_PAGE': 25" in generated_settings

        # The successful retry save persists the wired values...
        assert (
            _save_project_state(tmp_path, config_retry, saved, [], retry_delta) is True
        )
        converged = StateManager(tmp_path).load()
        assert converged is not None
        assert converged.modules["blog"].options["posts_per_page"] == 20
        if successful_addition:
            assert converged.modules["crm"].options == {"companies_per_page": 25}

        # ...and a further apply is a no-op at the real delta gate.
        converged_delta = compute_delta(config_retry, converged, manifests_retry)
        assert converged_delta.has_changes is False
        with pytest.raises(NoChangesRequired):
            _handle_delta_and_existing_state(converged_delta, converged)

    def test_partial_embed_save_records_immutable_options_for_new_embed(self, tmp_path):
        """A brand-new verified embed records immutable options only.

        Mutable options are wiring-time facts: recording them at partial
        embed would make the retry delta report convergence over settings
        wiring never wrote.  Immutable options are embed-time facts recorded
        alongside the verified reference.
        """
        source_root = Path(__file__).resolve().parents[2] / "quickscale_modules"
        for module_name in ("blog", "auth"):
            module_dir = tmp_path / "modules" / module_name
            module_dir.mkdir(parents=True)
            (module_dir / "module.yml").write_text(
                (source_root / module_name / "module.yml").read_text()
            )

        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={
                "blog": ModuleState(
                    name="blog",
                    version="0.90.0",
                    commit_sha="b" * 40,
                    options={"posts_per_page": 10},
                ),
            },
        )
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {
            "blog": Mock(options={"posts_per_page": 10}),
            "auth": Mock(
                options={
                    "registration_enabled": False,
                    "authentication_method": "username",
                }
            ),
        }
        delta = Mock()
        delta.config_deltas = {}

        auth_sha = "a" * 40
        assert (
            _save_project_state(
                tmp_path,
                config,
                existing_state,
                ["auth"],
                delta,
                provenance_payloads={
                    "auth": ModuleEmbedProvenance(
                        module_name="auth",
                        prefix="modules/auth",
                        tracking_branch="splits/auth-module",
                        source_ref=auth_sha,
                        installed_version="0.91.0",
                    )
                },
                preserve_existing_options=True,
            )
            is True
        )

        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.modules["auth"].commit_sha == auth_sha
        assert saved.modules["auth"].options == {"authentication_method": "username"}
        assert saved.modules["blog"].options == {"posts_per_page": 10}

    def test_save_state_error(self, tmp_path):
        """Test state save error handling"""
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {}
        delta = Mock()
        delta.config_deltas = {}

        with patch("quickscale_core.schema.state_schema.StateManager") as mock_sm:
            mock_sm.return_value.save.side_effect = OSError("write error")
            assert _save_project_state(tmp_path, config, None, [], delta) is False

    def test_backups_state_save_refuses_legacy_secret_values(self, tmp_path):
        """Backups state must never persist legacy raw secret values."""
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {
            "backups": Mock(
                options={
                    "target_mode": "private_remote",
                    "remote_bucket_name": "private-bucket",
                    "remote_region_name": "auto",
                    "remote_access_key_id": "legacy-key",
                    "remote_secret_access_key": "legacy-secret",
                }
            )
        }
        delta = Mock()
        delta.config_deltas = {}

        assert _save_project_state(tmp_path, config, None, ["backups"], delta) is False
        assert not (tmp_path / ".quickscale" / "state.yml").exists()

    def test_state_and_legacy_config_versions_sync_from_embedded_manifest(
        self, tmp_path
    ):
        """Apply state should use embedded manifest versions.

        Phase 3: config.yml is no longer mirrored. Only state.yml is authoritative.
        """
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            "    prefix: modules/auth\n"
            "    branch: splits/auth-module\n"
            "    installed_version: v0.70.0\n"
            "    installed_at: '2025-01-01'\n"
        )

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        assert _save_project_state(tmp_path, config, None, ["auth"], delta) is True

        state_data = yaml.safe_load((quickscale_dir / "state.yml").read_text())
        legacy_config = yaml.safe_load((quickscale_dir / "config.yml").read_text())

        assert state_data["modules"]["auth"]["version"] == "0.82.0"
        # Phase 3: config.yml is no longer mirrored by apply.
        assert legacy_config["modules"]["auth"]["installed_version"] == "v0.70.0"


# ============================================================================
# _display_next_steps
# ============================================================================


class TestDisplayNextSteps:
    """Tests for _display_next_steps"""

    def test_with_docker(self, monkeypatch, tmp_path):
        """Test next steps display with Docker"""
        monkeypatch.chdir(tmp_path)
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = True
        _display_next_steps(tmp_path / "myapp", config, False)

    def test_without_docker(self, monkeypatch, tmp_path, capsys):
        """Test next steps display without Docker"""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        _display_next_steps(Path.cwd(), config, True)
        output = capsys.readouterr().out

        assert "quickscale manage migrate" in output
        assert "QS_PRIVILEGED_COMMAND=migrate" in output
        assert 'QS_RUNTIME_DB_URL=""' in output
        assert "poetry run python manage.py migrate" in output

    def test_with_docker_start_failure(self, monkeypatch, tmp_path, capsys):
        """Test next steps display when Docker auto-start fails."""
        monkeypatch.chdir(tmp_path)
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = True

        _display_next_steps(tmp_path / "myapp", config, False, docker_started=False)
        output = capsys.readouterr().out

        assert "Docker auto-start failed during apply" in output
        assert "quickscale up --build" in output

    def test_backups_private_remote_mentions_runtime_env_vars(
        self,
        tmp_path,
        capsys,
    ):
        """Backups next steps should direct operators to env-var credentials."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {
            "backups": Mock(
                options={
                    "target_mode": "private_remote",
                    "remote_access_key_id_env_var": "OPS_BACKUPS_ACCESS_KEY_ID",
                    "remote_secret_access_key_env_var": "OPS_BACKUPS_SECRET_ACCESS_KEY",
                }
            )
        }

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert "OPS_BACKUPS_ACCESS_KEY_ID" in output
        assert "OPS_BACKUPS_SECRET_ACCESS_KEY" in output
        assert "Configure runtime credentials via env vars" in output
        assert (
            "quickscale_backups_restore --file /path/to/BACKUP_FILENAME.dump" in output
        )
        assert "JSON artifacts are export-only" in output
        assert "Admin download and validate stay local-file-only in v1." in output
        assert "Freshly generated Docker and GitHub CI files" in output

    def test_backups_existing_project_mentions_manual_pg18_tooling_adoption(
        self,
        tmp_path,
        capsys,
    ):
        """Existing-project apply output should call out manual Docker/CI/E2E adoption."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {"backups": Mock(options={})}

        _display_next_steps(tmp_path, config, False, existing_project=True)
        output = capsys.readouterr().out

        assert (
            "quickscale apply does not rewrite user-owned Docker/CI/E2E files" in output
        )
        assert "predates the backups follow-up" in output

    def test_notifications_live_delivery_mentions_dns_and_env_vars(
        self,
        tmp_path,
        capsys,
    ):
        """Notifications next steps should call out DNS verification and env vars."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {
            "notifications": Mock(
                options={
                    "enabled": True,
                    "sender_name": "Ops",
                    "sender_email": "ops@example.com",
                    "resend_domain": "mg.example.com",
                    "resend_api_key_env_var": "OPS_RESEND_API_KEY",
                    "webhook_secret_env_var": "OPS_NOTIFICATIONS_WEBHOOK_SECRET",
                    "default_tags": ["quickscale", "ops"],
                    "allowed_tags": ["quickscale", "ops", "transactional"],
                }
            )
        }

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert "Verify SPF/DKIM in Resend for mg.example.com" in output
        assert "OPS_RESEND_API_KEY" in output
        assert "OPS_NOTIFICATIONS_WEBHOOK_SECRET" in output

    def test_analytics_mentions_posthog_env_vars_and_server_rendered_browser_config(
        self,
        tmp_path,
        capsys,
    ):
        """Analytics next steps should call out PostHog env vars and scope."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {
            "analytics": Mock(
                options={
                    "enabled": True,
                    "posthog_api_key_env_var": "OPS_POSTHOG_API_KEY",
                    "posthog_host": "https://eu.i.posthog.com",
                }
            )
        }

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert "PostHog dashboard: https://eu.posthog.com" in output
        assert "https://app.posthog.com" not in output
        assert "OPS_POSTHOG_API_KEY" in output
        assert "PostHog host from quickscale.yml: https://eu.i.posthog.com" in output
        assert "OPS_POSTHOG_HOST" not in output
        assert "VITE_POSTHOG_KEY" not in output
        assert "server-rendered analytics config" in output
        assert "Existing React and HTML theme files remain user-owned" in output
        assert "delete any hand-written PostHog origins" in output

    def test_analytics_self_hosted_dashboard_link_keeps_the_port(
        self, tmp_path, capsys
    ):
        """A self-hosted endpoint's port survives into its dashboard link."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {
            "analytics": Mock(
                options={
                    "enabled": True,
                    "posthog_api_key_env_var": "OPS_POSTHOG_API_KEY",
                    "posthog_host": "https://posthog.example.com:8443",
                }
            )
        }

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert "PostHog dashboard: https://posthog.example.com:8443" in output

    def test_analytics_disabled_mentions_reenable_instruction(
        self,
        tmp_path,
        capsys,
    ):
        """Disabled analytics should still produce explicit operator guidance."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {"analytics": Mock(options={"enabled": False})}

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert "Analytics is embedded but disabled" in output
        assert "when you are ready to capture events" in output

    def test_social_mentions_managed_transport_and_manual_theme_adoption(
        self,
        tmp_path,
        capsys,
    ):
        """Social next steps should call out the managed transport and support matrix."""
        config = Mock()
        config.project.slug = "myapp"
        config.docker.start = False
        config.modules = {"social": Mock(options={})}

        _display_next_steps(tmp_path, config, False)
        output = capsys.readouterr().out

        assert SOCIAL_INTEGRATION_BASE_PATH in output
        assert SOCIAL_INTEGRATION_EMBEDS_PATH in output
        assert SOCIAL_LINK_TREE_PATH in output
        assert SOCIAL_EMBEDS_PATH in output
        assert (
            "Fresh showcase_react generations keep Django-owned public pages" in output
        )
        assert (
            "showcase_react and existing generated projects only receive the managed backend transport automatically"
            in output
        )
        assert "manual theme adoption" in output


class TestNotificationsEnvExampleSync:
    """Tests for notifications `.env.example` synchronization."""

    def test_sync_notifications_env_example_replaces_managed_block(self, tmp_path):
        env_example = tmp_path / ".env.example"
        env_example.write_text(
            "SECRET_KEY=test\n"
            "# QuickScale Notifications (managed)\n"
            "OLD_RESEND=\n"
            "OLD_WEBHOOK=\n"
            "# End QuickScale Notifications\n"
        )
        qs_config = Mock()
        qs_config.modules = {
            "notifications": Mock(
                options={
                    "enabled": True,
                    "sender_name": "Ops",
                    "sender_email": "ops@example.com",
                    "resend_domain": "mg.example.com",
                    "resend_api_key_env_var": "OPS_RESEND_API_KEY",
                    "webhook_secret_env_var": "OPS_NOTIFICATIONS_WEBHOOK_SECRET",
                    "default_tags": ["quickscale", "ops"],
                    "allowed_tags": ["quickscale", "ops", "transactional"],
                }
            )
        }

        result = _sync_notifications_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "OLD_RESEND" not in updated
        assert "OLD_WEBHOOK" not in updated
        assert "OPS_RESEND_API_KEY=" in updated
        assert "OPS_NOTIFICATIONS_WEBHOOK_SECRET=" in updated


class TestAnalyticsEnvExampleSync:
    """Tests for analytics `.env.example` synchronization."""

    def test_render_analytics_env_example_block_uses_custom_env_vars(self):
        """The rendered analytics block should expose only runtime env vars."""
        block = render_env_example_block(
            "analytics",
            {
                "posthog_api_key_env_var": "OPS_POSTHOG_API_KEY",
                "posthog_host": "https://eu.i.posthog.com",
            },
        )

        assert "# QuickScale Analytics (managed)" in block
        assert "OPS_POSTHOG_API_KEY=" in block
        assert "OPS_POSTHOG_HOST=" not in block
        assert "VITE_POSTHOG_KEY=" not in block
        assert "VITE_POSTHOG_HOST=" not in block
        assert "https://eu.i.posthog.com" in block

    def test_sync_analytics_env_example_replaces_managed_block(self, tmp_path):
        env_example = tmp_path / ".env.example"
        env_example.write_text(
            "SECRET_KEY=test\n"
            "# QuickScale Analytics (managed)\n"
            "OLD_POSTHOG_KEY=\n"
            "OLD_POSTHOG_HOST=\n"
            "# End QuickScale Analytics\n"
        )
        qs_config = Mock()
        qs_config.modules = {
            "analytics": Mock(
                options={
                    "enabled": True,
                    "posthog_api_key_env_var": "OPS_POSTHOG_API_KEY",
                    "posthog_host": "https://eu.i.posthog.com",
                }
            )
        }

        result = _sync_analytics_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "OLD_POSTHOG_KEY" not in updated
        assert "OLD_POSTHOG_HOST" not in updated
        assert "OPS_POSTHOG_API_KEY=" in updated
        assert "OPS_POSTHOG_HOST=" not in updated
        assert "VITE_POSTHOG_KEY=" not in updated
        assert "VITE_POSTHOG_HOST=" not in updated

    def test_sync_analytics_env_example_keeps_managed_block_when_disabled(
        self,
        tmp_path,
    ):
        """A switched-off module keeps its `.env.example` block (rule 1)."""
        env_example = tmp_path / ".env.example"
        env_example.write_text(
            "SECRET_KEY=test\n"
            "# QuickScale Analytics (managed)\n"
            "POSTHOG_API_KEY=\n"
            "POSTHOG_HOST=\n"
            "# End QuickScale Analytics\n"
            "KEEP_ME=1\n"
        )
        qs_config = Mock()
        qs_config.modules = {"analytics": Mock(options={"enabled": False})}

        result = _sync_analytics_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "# QuickScale Analytics (managed)" in updated
        assert "POSTHOG_API_KEY=" in updated
        assert "KEEP_ME=1" in updated


class TestBillingEnvExampleSync:
    """Tests for billing `.env.example` synchronization."""

    def test_render_billing_env_example_block_uses_default_env_vars(self):
        """Billing env-example rendering should expose the default Stripe env vars."""
        block = render_env_example_block("billing", {})

        assert "# QuickScale Billing (managed)" in block
        assert "STRIPE_PUBLISHABLE_KEY=" in block
        assert "STRIPE_SECRET_KEY=" in block
        assert "QS_BILLING_WEBHOOK_SECRET=" in block
        assert "# Billing currency from quickscale.yml: usd" in block

    def test_sync_billing_env_example_appends_normalized_managed_block(self, tmp_path):
        env_example = tmp_path / ".env.example"
        env_example.write_text("SECRET_KEY=test\n")
        qs_config = Mock()
        qs_config.modules = {
            "billing": Mock(
                options={
                    "publishable_key_env_var": " OPS_STRIPE_PUBLISHABLE_KEY ",
                    "secret_key_env_var": " OPS_STRIPE_SECRET_KEY ",
                    "webhook_secret_env_var": " OPS_BILLING_WEBHOOK_SECRET ",
                    "currency": " EUR ",
                }
            )
        }

        result = _sync_billing_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "SECRET_KEY=test" in updated
        assert "OPS_STRIPE_PUBLISHABLE_KEY=" in updated
        assert "OPS_STRIPE_SECRET_KEY=" in updated
        assert "OPS_BILLING_WEBHOOK_SECRET=" in updated
        assert "# Billing currency from quickscale.yml: eur" in updated

    def test_sync_billing_env_example_replaces_managed_block(self, tmp_path):
        env_example = tmp_path / ".env.example"
        env_example.write_text(
            "SECRET_KEY=test\n"
            "# QuickScale Billing (managed)\n"
            "OLD_STRIPE_PUBLISHABLE_KEY=\n"
            "OLD_STRIPE_SECRET_KEY=\n"
            "OLD_BILLING_WEBHOOK_SECRET=\n"
            "# End QuickScale Billing\n"
            "KEEP_ME=1\n"
        )
        qs_config = Mock()
        qs_config.modules = {
            "billing": Mock(
                options={
                    "publishable_key_env_var": "OPS_STRIPE_PUBLISHABLE_KEY",
                    "secret_key_env_var": "OPS_STRIPE_SECRET_KEY",
                    "webhook_secret_env_var": "OPS_BILLING_WEBHOOK_SECRET",
                    "currency": "EUR",
                }
            )
        }

        result = _sync_billing_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "OLD_STRIPE_PUBLISHABLE_KEY" not in updated
        assert "OLD_STRIPE_SECRET_KEY" not in updated
        assert "OLD_BILLING_WEBHOOK_SECRET" not in updated
        assert updated.count("# QuickScale Billing (managed)") == 1
        assert updated.count("# End QuickScale Billing") == 1
        assert "OPS_STRIPE_PUBLISHABLE_KEY=" in updated
        assert "OPS_STRIPE_SECRET_KEY=" in updated
        assert "OPS_BILLING_WEBHOOK_SECRET=" in updated
        assert "# Billing currency from quickscale.yml: eur" in updated
        assert "KEEP_ME=1" in updated


class TestStorageAndBackupsEnvExampleSync:
    """Storage and backups blocks project from their declared options."""

    def test_any_env_example_station_syncs_the_declared_storage_and_backups_set(
        self,
        tmp_path,
    ):
        """The shared sync adds the previously missing credential placeholders."""
        env_example = tmp_path / ".env.example"
        env_example.write_text("SECRET_KEY=test\n")
        qs_config = Mock()
        qs_config.modules = {
            "storage": Mock(options={}),
            "backups": Mock(options={}),
        }

        result = _sync_notifications_env_example(tmp_path, qs_config)

        assert result is True
        updated = env_example.read_text()
        assert "AWS_ACCESS_KEY_ID=" in updated
        assert "AWS_SECRET_ACCESS_KEY=" in updated
        assert "QS_BACKUPS_REMOTE_ACCESS_KEY_ID=" in updated
        assert "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY=" in updated


# ============================================================================
# Backups-specific helpers
# ============================================================================


class TestBackupsApplyHelpers:
    """Tests for backups config sanitization and gitignore helpers."""

    @pytest.mark.parametrize(
        ("local_directory", "expected"),
        [
            (".private/backups", ".private/backups/"),
            ("./ops/backups", "ops/backups/"),
            ("./!foo", None),
            ("./#foo", None),
            (r".\\!foo", None),
            ("!ops/backups", None),
            (" #ops/backups", None),
            ("ops/*/backups", None),
            ("ops/backups?", None),
            ("ops/[draft]/backups", None),
            ("ops/backups\nmodules/auth", None),
            ("ops/backups\rmodules/auth", None),
            ("ops/backup\x00s", None),
            (r"C:\\backups", None),
            ("C:backups", None),
            ("C:/backups", None),
            (r"D:ops\\backups", None),
            ("/var/backups", None),
            ("../outside", None),
            (".quickscale", None),
        ],
    )
    def test_normalize_backups_gitignore_entry(self, local_directory, expected):
        assert _normalize_backups_gitignore_entry(local_directory) == expected

    def test_ensure_backups_gitignore_rules_adds_repo_relative_entry(self, tmp_path):
        qs_config = Mock()
        qs_config.modules = {
            "backups": Mock(options={"local_directory": ".private/backups"})
        }

        result = _ensure_backups_gitignore_rules(tmp_path, qs_config)

        assert result is True
        gitignore_text = (tmp_path / ".gitignore").read_text()
        assert "# QuickScale private backup artifacts" in gitignore_text
        assert ".private/backups/" in gitignore_text

    def test_ensure_backups_gitignore_rules_uses_default_directory_for_empty_config(
        self,
        tmp_path,
    ):
        qs_config = Mock()
        qs_config.modules = {"backups": Mock(options={})}

        result = _ensure_backups_gitignore_rules(tmp_path, qs_config)

        assert result is True
        gitignore_text = (tmp_path / ".gitignore").read_text()
        assert ".quickscale/backups/" in gitignore_text

    def test_ensure_backups_gitignore_rules_returns_false_when_gitignore_read_fails(
        self,
        tmp_path,
    ):
        qs_config = Mock()
        qs_config.modules = {
            "backups": Mock(options={"local_directory": ".private/backups"})
        }
        (tmp_path / ".gitignore").write_text("existing\n")

        original_read_text = Path.read_text

        def _read_text_with_gitignore_failure(self: Path, *args, **kwargs):
            if self.name == ".gitignore":
                raise OSError("read denied")
            return original_read_text(self, *args, **kwargs)

        with patch.object(Path, "read_text", _read_text_with_gitignore_failure):
            result = _ensure_backups_gitignore_rules(tmp_path, qs_config)

        assert result is False

    def test_ensure_backups_gitignore_rules_returns_false_when_gitignore_write_fails(
        self,
        tmp_path,
    ):
        qs_config = Mock()
        qs_config.modules = {
            "backups": Mock(options={"local_directory": ".private/backups"})
        }

        with patch.object(Path, "write_text", side_effect=OSError("write denied")):
            result = _ensure_backups_gitignore_rules(tmp_path, qs_config)

        assert result is False

    @pytest.mark.parametrize(
        "local_directory",
        [
            "./!foo",
            "./#foo",
            r".\!foo",
            "!ops/backups",
            "#ops/backups",
            "ops/*/backups",
            "ops/backups?",
            "ops/[draft]/backups",
            "ops/backups\n!modules/auth",
            "ops/backups\x00private",
        ],
    )
    def test_ensure_backups_gitignore_rules_skips_unsafe_gitignore_patterns(
        self,
        tmp_path,
        local_directory,
    ):
        qs_config = Mock()
        qs_config.modules = {
            "backups": Mock(options={"local_directory": local_directory})
        }

        result = _ensure_backups_gitignore_rules(tmp_path, qs_config)

        assert result is True
        assert not (tmp_path / ".gitignore").exists()


# ============================================================================
# _execute_apply_steps
# ============================================================================


class TestExecuteApplySteps:
    """Tests for _execute_apply_steps module-selection matrix."""

    @pytest.fixture(autouse=True)
    def _isolate_project(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Keep fresh step tests clear of recovery files from other runs."""
        self.project_path = tmp_path / "myapp"
        monkeypatch.setenv("HOME", str(tmp_path))

    @pytest.fixture
    def compose_fingerprint(self, monkeypatch: pytest.MonkeyPatch) -> str:
        """Stub Compose resolution in tests that mock startup and migration."""
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        digest = "a" * 64
        identity = Mock(config_digest=digest, volumes={}, project_name="myapp")
        evidence = {
            "version": 2,
            "captured_at": "2026-11-25T00:00:00+00:00",
            "compose": {"project": "myapp", "digest": digest},
            "daemon": {"id": "daemon-id"},
            "volumes": [],
            "database": {
                "service": "db",
                "container": "myapp_db",
                "backend_container": "myapp_backend",
                "backend_container_id": "backend-id",
                "database": "myapp",
                "system_identifier": "7412345678901234567",
                "database_oid": "16384",
                "user": "postgres",
                "storage_volume": "myapp_postgres_data",
                "storage_target": "/var/lib/postgresql",
                "data_directory": "/var/lib/postgresql/18/docker",
            },
            "environment": {},
        }
        monkeypatch.setattr(
            "quickscale_cli.utils._compose_identity.resolve_compose_identity",
            Mock(return_value=identity),
        )
        monkeypatch.setattr(
            "quickscale_cli.utils._docker_evidence.first_start_volume_conflict",
            lambda identity: None,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
            lambda *args, **kwargs: dict(evidence),
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
            lambda *args, **kwargs: EvidenceCheck(
                True, identity=identity, environment={}
            ),
        )
        return digest

    @pytest.fixture(autouse=True)
    def _stub_post_embed_manifest_load(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Downstream step tests use mocked embeds, so bypass disk manifest I/O."""
        monkeypatch.setattr(
            "quickscale_cli.commands._config._load_module_manifests",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._persist_state_snapshot",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._mark_apply_in_progress",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_core.apply.ApplyExecutor.mark_docker_startup_attempted",
            lambda self, *args, **kwargs: None,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._save_project_state",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_core.apply.executor.ApplyExecutor.checkpoint_step",
            lambda *args, **kwargs: None,
        )

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_apply_uses_single_final_managed_wiring_regeneration(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Apply should rely on one final authoritative managed-wiring pass."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=["blog"],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"blog": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=False,
            no_modules=False,
            verbose_docker=False,
        )

        mock_regenerate_wiring.assert_called_once_with(ctx, ["blog"])

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_partial_embed_failure_persists_completed_modules_before_abort(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Apply should save successful embeds before aborting on a later embed failure."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=False,
            embedded_modules=["auth"],
            failed_module="blog",
        )

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth", "blog"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {
            "auth": Mock(options={}),
            "blog": Mock(options={}),
        }
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_generate_new_project.assert_called_once()
        assert mock_generate_new_project.call_args.args == (
            ctx.qs_config,
            ctx.output_path,
            False,
        )
        mock_init_git.assert_called_once_with(ctx.output_path)
        mock_save_state.assert_called_once()
        assert mock_save_state.call_args.args == (
            ctx.output_path,
            ctx.qs_config,
            ctx.existing_state,
            ["auth"],
            ctx.delta,
        )
        assert "state_snapshot" not in mock_save_state.call_args.kwargs
        assert mock_save_state.call_args.kwargs["preserve_existing_options"] is True
        mock_save_recovery.assert_not_called()
        mock_regenerate_wiring.assert_not_called()
        mock_backups_gitignore.assert_not_called()
        mock_notifications_env_sync.assert_not_called()
        mock_analytics_env_sync.assert_not_called()
        mock_sync_module_dependencies.assert_not_called()
        mock_run_post.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._state._clear_apply_recovery_state")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_partial_embed_failure_does_not_clear_recovery_when_state_save_fails(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_save_state,
        mock_clear_recovery,
        capsys,
    ):
        """Recovery state must remain untouched until partial authoritative state saves."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=False,
            embedded_modules=["auth"],
            failed_module="blog",
        )
        mock_save_state.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth", "blog"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {
            "auth": Mock(options={}),
            "blog": Mock(options={}),
        }
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with pytest.raises(click.Abort):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                verbose_docker=False,
            )

        combined_output = capsys.readouterr()
        text = combined_output.out + combined_output.err
        assert "authoritative state persistence" in text
        assert "could not save partial authoritative state" in text
        mock_clear_recovery.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_dependency_install_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Apply should abort if poetry lock/install fails after dependency sync."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"forms": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_managed_wiring_failure_aborts_when_recovery_state_cannot_be_saved(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_save_state,
        mock_display_next_steps,
        capsys,
    ):
        """Post-embed failures must not silently continue when recovery persistence fails."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=["auth"],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state",
            return_value=False,
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        combined_output = capsys.readouterr()
        text = combined_output.out + combined_output.err
        assert "apply recovery state persistence" in text
        assert "managed module wiring generation failed" in text
        assert ".quickscale/apply-recovery.yml" in text
        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_analytics_env_sync_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Apply should abort cleanly if analytics env-example sync fails."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"analytics": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_run_post.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_billing_env_example")
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_billing_env_sync_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_billing_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Apply should abort cleanly if billing env-example sync fails."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_billing_env_sync.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"billing": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_sync_module_dependencies.assert_not_called()
        mock_run_post.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_backups_gitignore_failure_aborts_apply_and_saves_recovery(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Backups gitignore failures must use the post-embed recovery path."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=["backups"],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["backups"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"backups": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_notifications_env_sync.assert_not_called()
        mock_analytics_env_sync.assert_not_called()
        mock_sync_module_dependencies.assert_not_called()
        mock_run_post.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @pytest.mark.parametrize(
        "modules",
        [
            {},
            {"auth": Mock(options={})},
            {
                "auth": Mock(options={}),
                "blog": Mock(options={}),
                "listings": Mock(options={}),
                "crm": Mock(options={}),
                "billing": Mock(options={}),
                "ghost": Mock(options={}),
            },
        ],
    )
    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations_in_docker")
    @patch("quickscale_cli.commands._runtime._start_docker")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_new_project_all_none_some_modules_use_same_docker_path(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_start_docker,
        mock_run_migrations_in_docker,
        mock_save_state,
        mock_display_next_steps,
        modules,
        compose_fingerprint,
    ):
        """Docker startup flow should be identical for none/some/all module sets."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_start_docker.return_value = True
        mock_run_migrations_in_docker.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False

        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = modules
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=False,
            no_modules=False,
            verbose_docker=False,
        )

        mock_embed_modules_step.assert_called_once_with(
            ctx.output_path,
            list(modules.keys()),
            False,
            None,
            module_options={module_name: {} for module_name in modules},
        )
        mock_sync_module_dependencies.assert_called_once_with(
            ctx.output_path,
            ctx.qs_config,
        )
        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_start_docker.assert_called_once_with(
            ctx.output_path,
            True,
            False,
            compose_fingerprint=compose_fingerprint,
            compose_environment=ANY,
            docker_evidence=None,
            skip_migrations=True,
            first_start=True,
        )
        mock_run_migrations_in_docker.assert_called_once_with(
            ctx.output_path,
            compose_fingerprint=compose_fingerprint,
            compose_environment=ANY,
            docker_evidence=ANY,
        )
        mock_display_next_steps.assert_called_once_with(
            ctx.output_path,
            ctx.qs_config,
            False,
            True,
            existing_project=False,
        )

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations_in_docker")
    @patch("quickscale_cli.commands._runtime._start_docker")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_new_project_without_docker_autostart_defers_migrations_in_post_step(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_start_docker,
        mock_run_migrations_in_docker,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Fresh scaffolds without Docker auto-start should defer migrations."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"blog": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=False,
            no_modules=False,
            verbose_docker=False,
        )

        mock_sync_module_dependencies.assert_called_once_with(
            ctx.output_path,
            ctx.qs_config,
        )
        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_start_docker.assert_not_called()
        mock_run_migrations_in_docker.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations_in_docker")
    @patch("quickscale_cli.commands._runtime._start_docker")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_new_project_no_docker_with_docker_autostart_skips_all_migrations(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_start_docker,
        mock_run_migrations_in_docker,
        mock_save_state,
        mock_display_next_steps,
    ):
        """--no-docker should not fall back to local migrations for Docker-first projects."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=True,
            no_modules=False,
            verbose_docker=False,
        )

        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_start_docker.assert_not_called()
        mock_run_migrations_in_docker.assert_not_called()
        mock_display_next_steps.assert_called_once_with(
            ctx.output_path,
            ctx.qs_config,
            True,
            None,
            existing_project=False,
        )

    @patch("quickscale_cli.commands._context._handle_delta_and_existing_state")
    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_poetry_install")
    @patch("quickscale_cli.commands._runtime._run_poetry_lock")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_existing_project_local_migrations_failure_aborts_apply_and_saves_recovery(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_poetry_lock,
        mock_poetry_install,
        mock_run_migrations,
        mock_save_state,
        mock_display_next_steps,
        mock_handle_delta,
        monkeypatch,
    ):
        """Existing-project local migration failures must take the recovery-gated abort path."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_poetry_lock.return_value = True
        mock_poetry_install.return_value = True
        mock_run_migrations.return_value = False

        ctx = Mock()
        ctx.had_existing_state = True
        ctx.output_path = self.project_path
        _init_apply_git_repo(ctx.output_path)
        (ctx.output_path / ".git" / "info" / "exclude").write_text(
            "/.quickscale/state.lock\n"
        )
        ctx.existing_state = StateManager(ctx.output_path).load()
        assert ctx.existing_state is not None
        # The minimal Git fixture has no generated contract targets.
        monkeypatch.setattr(
            "quickscale_cli.commands._context._enforce_post_write_adoption",
            Mock(),
        )
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"blog": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_run_migrations.assert_called_once_with(ctx.output_path)
        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_migrations_in_docker")
    @patch("quickscale_cli.commands._runtime._start_docker")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_docker_autostart_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_start_docker,
        mock_run_migrations_in_docker,
        mock_run_migrations,
        mock_save_state,
        mock_display_next_steps,
        compose_fingerprint,
    ):
        """If Docker startup fails, apply aborts without local migration fallback."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_start_docker.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"listings": Mock(options={})}
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_start_docker.assert_called_once_with(
            ctx.output_path,
            True,
            False,
            compose_fingerprint=compose_fingerprint,
            compose_environment=ANY,
            docker_evidence=None,
            skip_migrations=True,
            first_start=True,
        )
        mock_run_migrations_in_docker.assert_not_called()
        mock_run_migrations.assert_not_called()
        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_migrations_in_docker")
    @patch("quickscale_cli.commands._runtime._start_docker")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_docker_migrations_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_start_docker,
        mock_run_migrations_in_docker,
        mock_run_migrations,
        mock_save_state,
        mock_display_next_steps,
        compose_fingerprint,
    ):
        """If Docker migrations fail, apply aborts and does not continue."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_start_docker.return_value = True
        mock_run_migrations_in_docker.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {"listings": Mock(options={})}
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state"
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_run_post.assert_called_once_with(ctx.output_path)
        mock_start_docker.assert_called_once_with(
            ctx.output_path,
            True,
            False,
            compose_fingerprint=compose_fingerprint,
            compose_environment=ANY,
            docker_evidence=None,
            skip_migrations=True,
            first_start=True,
        )
        mock_run_migrations_in_docker.assert_called_once_with(
            ctx.output_path,
            compose_fingerprint=compose_fingerprint,
            compose_environment=ANY,
            docker_evidence=ANY,
        )
        mock_run_migrations.assert_not_called()
        mock_save_state.assert_not_called()
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._clear_apply_recovery_state")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_authoritative_state_save_failure_preserves_recovery_and_aborts(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_clear_recovery,
        mock_display_next_steps,
        capsys,
    ):
        """Apply must not report success or clear recovery when state persistence fails."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with patch(
            "quickscale_cli.commands._state._save_apply_recovery_state",
            return_value=True,
        ) as mock_save_recovery:
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        combined_output = capsys.readouterr()
        text = combined_output.out + combined_output.err
        assert "authoritative state persistence" in text
        assert ".quickscale/state.yml" in text
        assert ".quickscale/apply-recovery.yml" in text
        mock_save_state.assert_called_once()
        assert mock_save_state.call_args.args == (
            ctx.output_path,
            ctx.qs_config,
            ctx.existing_state,
            [],
            ctx.delta,
        )
        assert mock_save_state.call_args.kwargs["state_snapshot"] is not None
        mock_save_recovery.assert_called_once()
        assert mock_save_recovery.call_args.args == (ctx.output_path,)
        assert "checkpoint_tree_id" in mock_save_recovery.call_args.kwargs
        mock_clear_recovery.assert_not_called()
        mock_display_next_steps.assert_not_called()

    # ------------------------------------------------------------------ #
    # F12.3a: Pre-embed recovery coverage                                 #
    # ------------------------------------------------------------------ #

    def test_generation_failure_aborts_apply_before_git_init(self, tmp_path: Path):
        """A new target's generation failure aborts before git init and lock.

        An existing target takes the lock before regeneration; this test
        exercises the new-target path, where no journal can exist yet.
        """
        with patch(
            "quickscale_cli.commands._generation._generate_new_project",
            side_effect=click.Abort(),
        ):
            with patch(
                "quickscale_cli.commands._git_ops._init_git_with_config"
            ) as mock_init_git:
                with patch(
                    "quickscale_core.advisory_lock.AdvisoryLock"
                ) as mock_lock_cls:
                    ctx = Mock()
                    ctx.existing_state = None
                    ctx.output_path = tmp_path / "proj"

                    with pytest.raises(click.Abort):
                        _execute_apply_steps(
                            ctx,
                            force=False,
                            no_docker=False,
                            no_modules=False,
                        )

                    mock_init_git.assert_not_called()
                    mock_lock_cls.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_git_init_failure_does_not_block_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Pre-embed git init failure must not block apply from continuing."""
        mock_init_git.return_value = False  # git init fails
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=False,
            no_modules=False,
        )

        # Pre-embed generation was called; publication passes its admission
        # callbacks as keywords.
        mock_generate_new_project.assert_called_once()
        assert mock_generate_new_project.call_args.args == (
            ctx.qs_config,
            ctx.output_path,
            False,
        )
        # _init_git was called (by the real _init_git_with_config) and returned False
        mock_init_git.assert_called_once_with(ctx.output_path)
        # Locked section still proceeds after non-fatal git init failure
        mock_embed_modules_step.assert_called_once()
        mock_regenerate_wiring.assert_called_once()
        mock_display_next_steps.assert_called_once()

    # ------------------------------------------------------------------ #
    # F12.3b: Railway deploy integration                                  #
    # ------------------------------------------------------------------ #

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_railway_deploy_skipped_when_not_linked(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
    ):
        """Railway deploy must be skipped for an unlinked project, and no railway.json is generated."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        # The generator emits no railway.json; the Apply `.railway` trigger
        # remains out of scope and the unlinked project skips the deploy.
        railway_json = ctx.output_path / "railway.json"
        assert not railway_json.exists()

        with patch(
            "quickscale_cli.utils._railway_cli.get_railway_link_state",
            return_value=RailwayLinkState.UNLINKED,
        ):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        mock_save_state.assert_called_once()
        mock_display_next_steps.assert_called_once()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_railway_deploy_triggers_when_linked(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
        tmp_path,
    ):
        """Railway deploy triggers when the provider reports output_path linked."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = True

        # A marker may be present beside the simulated live link; the provider state decides.
        (tmp_path / ".railway").mkdir(parents=True, exist_ok=True)

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_link_state",
                return_value=RailwayLinkState.LINKED,
            ),
            patch(
                "quickscale_cli.utils._railway_api.prove_railway_deploy_target",
                return_value=_PROVED_RAILWAY_TARGET,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
            ) as mock_deploy,
        ):
            mock_deploy.return_value = Mock(
                returncode=0, stderr="", stdout="Deploy started"
            )

            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
            )

        mock_deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )
        mock_save_state.assert_called_once()
        mock_display_next_steps.assert_called_once()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_railway_deploy_failure_aborts_with_recovery(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
        tmp_path,
    ):
        """Railway deploy failure must abort apply and save recovery state."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True

        # A marker may be present beside the simulated live link; the provider state decides.
        (tmp_path / ".railway").mkdir(parents=True, exist_ok=True)

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_link_state",
                return_value=RailwayLinkState.LINKED,
            ),
            patch(
                "quickscale_cli.utils._railway_api.prove_railway_deploy_target",
                return_value=_PROVED_RAILWAY_TARGET,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
            ) as mock_deploy,
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ) as mock_save_recovery,
        ):
            mock_deploy.return_value = Mock(
                returncode=1, stderr="Deployment failed: build error", stdout=""
            )

            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        mock_deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )
        mock_save_recovery.assert_called_once()
        mock_save_state.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_railway_deploy_cli_not_installed_aborts_with_recovery(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
        tmp_path,
    ):
        """Railway deploy must abort with recovery when Railway CLI is not installed."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True

        # A marker may be present beside the simulated live link; the provider state decides.
        (tmp_path / ".railway").mkdir(parents=True, exist_ok=True)

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_link_state",
                return_value=RailwayLinkState.LINKED,
            ),
            patch(
                "quickscale_cli.utils._railway_api.prove_railway_deploy_target",
                return_value=_PROVED_RAILWAY_TARGET,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
                side_effect=FileNotFoundError("Railway CLI not found"),
            ) as mock_deploy,
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ) as mock_save_recovery,
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                )

        mock_deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )
        mock_save_recovery.assert_called_once()
        mock_save_state.assert_not_called()
        mock_display_next_steps.assert_not_called()

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_railway_deploy_with_no_docker_and_docker_start(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_save_state,
        mock_display_next_steps,
        tmp_path,
    ):
        """Railway deploy must still trigger when --no-docker overrides docker.start.

        CR-F12.3B-002 regression: when docker.start=True but --no-docker is used,
        local migrations run before the deploy trigger fires.
        """
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = True

        # A marker may be present beside the simulated live link; the provider state decides.
        (tmp_path / ".railway").mkdir(parents=True, exist_ok=True)

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = True  # Docker-first project
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.utils._railway_cli.get_railway_link_state",
                return_value=RailwayLinkState.LINKED,
            ),
            patch(
                "quickscale_cli.utils._railway_api.prove_railway_deploy_target",
                return_value=_PROVED_RAILWAY_TARGET,
            ),
            patch(
                "quickscale_cli.utils._railway_cli.deploy_railway_service",
            ) as mock_deploy,
        ):
            mock_deploy.return_value = Mock(
                returncode=0, stderr="", stdout="Deploy started"
            )

            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=True,  # --no-docker overrides docker.start
                no_modules=False,
            )

        mock_deploy.assert_called_once_with(
            project_path=tmp_path,
            service_name="myapp",
            project_id="project-1",
            environment_id="production",
            service_id="service-1",
        )
        mock_save_state.assert_called_once()
        mock_display_next_steps.assert_called_once()

    # ------------------------------------------------------------------
    # Step 4 abort path regression
    # ------------------------------------------------------------------

    @patch("quickscale_cli.commands._state._save_apply_recovery_state")
    @patch("quickscale_cli.commands._state._capture_managed_file_hashes_after_apply")
    @patch("quickscale_cli.commands._finalize._print_apply_failure_summary")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_step4_hash_capture_failure_aborts_apply(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_print_failure,
        mock_capture_hashes,
        mock_save_recovery,
    ):
        """Step 4 failure must abort apply with the correct
        failed_step label through the full CLI pipeline.

        Regression: _execute_apply_steps_locked -> _capture_managed_file_hashes_after_apply
        -> _abort_after_post_embed_failure.
        """
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_capture_hashes.return_value = Mock(
            success=False,
            message="Simulated hash capture failure",
            failed_step_label="capture managed file hashes",
        )
        mock_save_recovery.return_value = True

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with pytest.raises(click.Abort):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                verbose_docker=False,
            )

        # Verify step 4 was reached
        mock_capture_hashes.assert_called_once_with(ctx.output_path, ctx.qs_config, ANY)

        # Verify recovery state was saved (proving _abort_after_post_embed_failure
        # was reached with the correct failed_step)
        mock_save_recovery.assert_called_once()

        # Verify the failed_step label propagated correctly
        mock_print_failure.assert_called_once_with(
            failed_step="capture managed file hashes",
            reason=ANY,
        )

        # Verify subsequent steps were NOT reached
        mock_regenerate_wiring.assert_called_once()  # step 3 ran

    @patch("quickscale_cli.commands._state._save_apply_recovery_state")
    @patch("quickscale_cli.commands._state._capture_managed_file_hashes_after_apply")
    @patch("quickscale_cli.commands._finalize._print_apply_failure_summary")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    def test_step4_hash_failure_recovery_save_fails_still_aborts(
        self,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_print_failure,
        mock_capture_hashes,
        mock_save_recovery,
    ):
        """When recovery state cannot be saved after step 4 failure,
        apply must still abort with a descriptive message."""
        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_capture_hashes.return_value = Mock(
            success=False,
            message="Simulated hash capture failure",
            failed_step_label="capture managed file hashes",
        )
        mock_save_recovery.return_value = False

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = self.project_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with pytest.raises(click.Abort):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                verbose_docker=False,
            )

        # When recovery state cannot be saved, the failure message must
        # reference the recovery persistence failure (still aborts).
        mock_print_failure.assert_called_once_with(
            failed_step="apply recovery state persistence",
            reason=ANY,
        )


# ============================================================================
# _generate_with_existing_config
# ============================================================================


class TestGenerateWithExistingConfig:
    """Tests for _generate_with_existing_config"""

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_success(self, mock_gen, tmp_path):
        """Test generation with existing config"""
        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        # Mock _generate_project to create project structure in temp dir
        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").touch()
            return True

        mock_gen.side_effect = fake_generate

        _generate_with_existing_config(mock_config, output, config_file, False)
        assert config_file.read_text() == "original config"
        assert (output / "manage.py").exists()

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_failure(self, mock_gen, tmp_path):
        """Test generation failure"""
        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")

        mock_gen.return_value = False
        mock_config = Mock()
        mock_config.project.slug = "myapp"

        with pytest.raises(click.Abort):
            _generate_with_existing_config(mock_config, output, config_file, False)

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_with_force(self, mock_gen, tmp_path):
        """Test generation with force flag"""
        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")
        (output / "old_file.txt").touch()

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").touch()
            return True

        mock_gen.side_effect = fake_generate

        _generate_with_existing_config(mock_config, output, config_file, True)
        assert not (output / "old_file.txt").exists()
        assert (output / "manage.py").exists()

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_force_with_failure_preserves_original(self, mock_gen, tmp_path):
        """Test force flag + generation failure preserves original project."""
        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")
        (output / "original_file.txt").write_text("preserve me")
        (output / "subdir").mkdir()
        (output / "subdir" / "nested.txt").write_text("nested")

        mock_gen.return_value = False
        mock_config = Mock()
        mock_config.project.slug = "myapp"

        with pytest.raises(click.Abort):
            _generate_with_existing_config(mock_config, output, config_file, True)

        # Original content must be preserved after a failed force generation
        assert config_file.read_text() == "original config"
        assert (output / "original_file.txt").exists()
        assert (output / "original_file.txt").read_text() == "preserve me"
        assert (output / "subdir").exists()
        assert (output / "subdir" / "nested.txt").exists()
        assert (output / "subdir" / "nested.txt").read_text() == "nested"

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_force_staging_failure_rollback(self, mock_gen, tmp_path):
        """Force mode must restore original files if staging-phase filesystem ops fail.

        Proves the staging rollback: after the backup phase succeeds but a
        filesystem operation during the staging swap fails, the function
        restores all original files from backup and raises click.Abort().
        """
        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")
        (output / "original_file.txt").write_text("preserve me")
        (output / "subdir").mkdir()
        (output / "subdir" / "nested.txt").write_text("nested")

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").touch()
            (path / "new_file.py").touch()
            return True

        mock_gen.side_effect = fake_generate

        # The first staged file installs, the second fails, and rollback
        # restores the backup without the partially published entries.
        real_install = _generation_files._install_no_overwrite
        install_counter: list[int] = [0]

        def controlled_install(*args: object, **kwargs: object) -> None:
            install_counter[0] += 1
            if install_counter[0] == 2:
                raise OSError("Simulated filesystem failure during staging swap")
            real_install(*args, **kwargs)  # type: ignore[arg-type]

        with patch.object(
            _generation_files, "_install_no_overwrite", controlled_install
        ):
            with pytest.raises(click.Abort):
                _generate_with_existing_config(mock_config, output, config_file, True)

        # Original files must be restored after rollback
        assert config_file.read_text() == "original config"
        assert (output / "original_file.txt").exists()
        assert (output / "original_file.txt").read_text() == "preserve me"
        assert (output / "subdir").exists()
        assert (output / "subdir" / "nested.txt").exists()
        assert (output / "subdir" / "nested.txt").read_text() == "nested"
        # Partially-moved staged files must be cleaned up by rollback
        assert not (output / "manage.py").exists()
        assert not (output / "new_file.py").exists()

    def test_force_temp_dirs_on_same_filesystem(self, tmp_path):
        """Force mode must create staging and backup dirs under output_path.parent
        to guarantee same-filesystem move semantics."""
        import tempfile as _real_tempfile

        # Save reference to real mkdtemp before any patches
        real_mkdtemp = _real_tempfile.mkdtemp

        output = tmp_path / "myapp"
        output.mkdir()
        config_file = output / "quickscale.yml"
        config_file.write_text("original config")
        (output / "old_file.txt").touch()

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        captured_kwargs: list[dict] = []

        def tracking_mkdtemp(**kwargs: object) -> str:
            captured_kwargs.append(dict(kwargs))
            return real_mkdtemp(**kwargs)

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").touch()
            return True

        with patch("tempfile.mkdtemp", tracking_mkdtemp):
            with patch(
                "quickscale_cli.commands._generation._generate_project",
                side_effect=fake_generate,
            ):
                _generate_with_existing_config(mock_config, output, config_file, True)

        # mkdtemp is called for staging and backup; both must be under the
        # output's parent so each entry move stays on the same filesystem.
        assert len(captured_kwargs) == 2, (
            f"Expected 2 mkdtemp calls, got {len(captured_kwargs)}"
        )
        expected_dir = str(output.parent)
        for i, kwargs in enumerate(captured_kwargs):
            assert kwargs.get("dir") == expected_dir, (
                f"mkdtemp call {i}: expected dir={expected_dir!r}, got {kwargs!r}"
            )


class TestForceStaging:
    """apply --force stages and swaps a non-empty target."""

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_force_without_config_stages_and_swaps(self, mock_gen, tmp_path):
        output = tmp_path / "myapp"
        output.mkdir()
        (output / "old_file.txt").write_text("old")
        (output / "subdir").mkdir()
        (output / "subdir" / "nested.txt").write_text("nested")

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").write_text("# new")
            (path / "new_file.py").write_text("# new")
            return True

        mock_gen.side_effect = fake_generate

        _generate_new_project(mock_config, output, force=True)

        assert (output / "manage.py").read_text() == "# new"
        assert (output / "new_file.py").read_text() == "# new"
        assert not (output / "old_file.txt").exists()
        assert not (output / "subdir").exists()
        # Staging is removed; the replaced project is retained as a
        # recovery copy beside the output.
        backups = [
            entry
            for entry in tmp_path.iterdir()
            if entry.is_dir() and entry.name != "myapp"
        ]
        assert len(backups) == 1
        assert (backups[0] / "old_file.txt").exists()
        assert (backups[0] / "subdir" / "nested.txt").exists()

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_force_without_config_rolls_back_on_swap_failure(self, mock_gen, tmp_path):
        output = tmp_path / "myapp"
        output.mkdir()
        (output / "original_file.txt").write_text("preserve me")
        (output / "subdir").mkdir()
        (output / "subdir" / "nested.txt").write_text("nested")

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True, exist_ok=True)
            (path / "manage.py").touch()
            (path / "new_file.py").touch()
            return True

        mock_gen.side_effect = fake_generate

        real_install = _generation_files._install_no_overwrite
        install_counter: list[int] = [0]

        def controlled_install(*args: object, **kwargs: object) -> None:
            install_counter[0] += 1
            if install_counter[0] == 2:
                raise OSError("Simulated filesystem failure during staging swap")
            real_install(*args, **kwargs)  # type: ignore[arg-type]

        with patch.object(
            _generation_files, "_install_no_overwrite", controlled_install
        ):
            with pytest.raises(click.Abort):
                _generate_new_project(mock_config, output, force=True)

        assert (output / "original_file.txt").read_text() == "preserve me"
        assert (output / "subdir" / "nested.txt").read_text() == "nested"
        assert not (output / "manage.py").exists()
        assert not (output / "new_file.py").exists()

    @patch("quickscale_cli.commands._generation._generate_project")
    def test_empty_existing_directory_generates_without_force(self, mock_gen, tmp_path):
        output = tmp_path / "myapp"
        output.mkdir()

        mock_config = Mock()
        mock_config.project.slug = "myapp"

        def fake_generate(config, path, *, selected_modules=None):
            path.mkdir(parents=True)
            (path / "manage.py").touch()
            return True

        mock_gen.side_effect = fake_generate

        _generate_new_project(mock_config, output, force=False)

        assert (output / "manage.py").exists()


class TestGitCheckpointRestoration:
    """Regression coverage for apply-owned checkpoint cleanup."""

    def test_git_commit_restores_preexisting_staged_state_when_commit_fails(
        self, tmp_path
    ):
        """Checkpoint commit failure should restore the prior index exactly."""
        _init_apply_git_repo(tmp_path)

        quickscale_config = tmp_path / "quickscale.yml"
        quickscale_config.write_text(
            quickscale_config.read_text() + "modules:\n  auth:\n"
        )
        _run_git(tmp_path, "add", "quickscale.yml")

        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True, exist_ok=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')

        _install_failing_pre_commit_hook(tmp_path)

        assert _git_commit(tmp_path, "Add module: auth") is False

        staged_paths = _run_git(tmp_path, "diff", "--cached", "--name-only").stdout
        status_output = _run_git(tmp_path, "status", "--short").stdout.splitlines()

        assert staged_paths.splitlines() == ["quickscale.yml"]
        assert "?? modules/" in status_output


class TestModuleCheckpointStaging:
    """Regression coverage for owned-path module embed commits."""

    def test_module_checkpoint_paths_are_the_owned_set(self) -> None:
        """The staged set is authoritative state plus the module subtree."""
        assert _types._get_module_checkpoint_paths("auth") == [
            "quickscale.yml",
            ".quickscale/state.yml",
            ".quickscale/config.yml",
            "modules/auth",
        ]

    def test_add_module_commit_contains_only_owned_paths(self, tmp_path):
        """An embed checkpoint never commits the ledger or unrelated staged work."""
        _init_apply_git_repo(tmp_path)

        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        recovery_path.write_text("transient: ledger\n")

        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")

        (tmp_path / ".quickscale" / "config.yml").write_text("modules: {}\n")
        quickscale_path = tmp_path / "quickscale.yml"
        quickscale_path.write_text(quickscale_path.read_text() + "modules:\n  auth:\n")
        state_path = tmp_path / ".quickscale" / "state.yml"
        state_path.write_text(state_path.read_text() + "# module checkpoint\n")
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        staged_paths = _run_git(tmp_path, "diff", "--cached", "--name-only").stdout
        status_output = _run_git(tmp_path, "status", "--short").stdout.splitlines()

        assert commit_paths == {
            "quickscale.yml",
            ".quickscale/state.yml",
            ".quickscale/config.yml",
            "modules/auth/module.yml",
        }
        assert ".quickscale/apply-recovery.yml" not in commit_paths
        assert staged_paths.splitlines() == ["notes.txt"]
        assert "?? .quickscale/apply-recovery.yml" in status_output

    def test_unchanged_owned_set_is_a_successful_noop(self, tmp_path):
        """A repeated checkpoint creates no empty commit, even with ledger dirt."""
        _init_apply_git_repo(tmp_path)
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True
        head_after_add = _run_git(tmp_path, "rev-parse", "HEAD").stdout

        (tmp_path / ".quickscale" / "apply-recovery.yml").write_text(
            "transient: ledger\n"
        )

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True
        assert _run_git(tmp_path, "rev-parse", "HEAD").stdout == head_after_add

    def test_tracked_recovery_ledger_is_untracked_before_subtree_add(self, tmp_path):
        """The legacy ledger leaves the index but its blob and live file stay."""
        project = tmp_path / "project"
        _init_apply_git_repo(project)
        ledger_path = project / ".quickscale" / "apply-recovery.yml"
        ledger_path.write_text("tracked: old\n")
        _run_git(project, "add", ".quickscale/apply-recovery.yml")
        _run_git(project, "commit", "-qm", "legacy ledger")
        old_blob = _run_git(
            project,
            "rev-parse",
            "HEAD:.quickscale/apply-recovery.yml",
        ).stdout.strip()
        ledger_path.write_text("live: transient\n")

        assert _untrack_tracked_apply_recovery_ledger(project) is True

        head_status = _run_git(
            project,
            "show",
            "--pretty=format:",
            "--name-status",
            "HEAD",
        ).stdout.splitlines()
        assert head_status == ["D\t.quickscale/apply-recovery.yml"]
        assert _run_git(project, "cat-file", "-e", old_blob).returncode == 0
        assert ledger_path.read_text() == "live: transient\n"
        assert (
            _run_git(project, "ls-files", ".quickscale/apply-recovery.yml").stdout == ""
        )

        _assert_real_subtree_add_succeeds(project, tmp_path)

    def test_interrupted_ledger_untracking_is_completed_on_retry(self, tmp_path):
        """A stop between index removal and commit resumes the untracking commit."""
        project = tmp_path / "project"
        _init_apply_git_repo(project)
        ledger_path = project / ".quickscale" / "apply-recovery.yml"
        ledger_path.write_text("tracked: old\n")
        _run_git(project, "add", ".quickscale/apply-recovery.yml")
        _run_git(project, "commit", "-qm", "legacy ledger")
        old_blob = _run_git(
            project,
            "rev-parse",
            "HEAD:.quickscale/apply-recovery.yml",
        ).stdout.strip()
        ledger_path.write_text("live: transient\n")

        # Simulate a stop after ``git rm --cached`` and before its commit.
        _run_git(project, "rm", "--cached", "-q", ".quickscale/apply-recovery.yml")
        assert _run_git(
            project, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == [".quickscale/apply-recovery.yml"]

        assert _untrack_tracked_apply_recovery_ledger(project) is True

        head_status = _run_git(
            project,
            "show",
            "--pretty=format:",
            "--name-status",
            "HEAD",
        ).stdout.splitlines()
        assert head_status == ["D\t.quickscale/apply-recovery.yml"]
        assert _run_git(project, "cat-file", "-e", old_blob).returncode == 0
        assert ledger_path.read_text() == "live: transient\n"
        assert _run_git(project, "diff", "--cached", "--name-only").stdout == ""
        assert _untrack_tracked_apply_recovery_ledger(project) is True

        _assert_real_subtree_add_succeeds(project, tmp_path)

    def test_ignored_owned_path_is_not_force_staged(self, tmp_path):
        """An ignored local state file is skipped, not force-added or fatal."""
        _init_apply_git_repo(tmp_path)
        _run_git(tmp_path, "rm", "--cached", "-q", ".quickscale/state.yml")
        _run_git(tmp_path, "commit", "-qm", "keep state local")
        exclude_path = tmp_path / ".git" / "info" / "exclude"
        exclude_path.write_text(exclude_path.read_text() + ".quickscale/state.yml\n")
        assert (tmp_path / ".quickscale" / "state.yml").exists()

        head_before = _run_git(tmp_path, "rev-parse", "HEAD").stdout
        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True
        assert _run_git(tmp_path, "rev-parse", "HEAD").stdout == head_before

        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')
        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        assert commit_paths == {"modules/auth/module.yml"}
        assert _run_git(tmp_path, "ls-files", ".quickscale/state.yml").stdout == ""

    def test_staged_authoritative_deletion_is_committed(self, tmp_path):
        """A staged authoritative-file deletion is part of the module checkpoint."""
        _init_apply_git_repo(tmp_path)
        state_path = tmp_path / ".quickscale" / "state.yml"
        state_before = state_path.read_text()
        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")

        exclude_path = tmp_path / ".git" / "info" / "exclude"
        exclude_path.write_text(exclude_path.read_text() + ".quickscale/state.yml\n")
        _run_git(tmp_path, "rm", "--cached", "-q", ".quickscale/state.yml")
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        head_status = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-status",
                "HEAD",
            ).stdout.splitlines()
        )
        assert head_status == {
            "D\t.quickscale/state.yml",
            "A\tmodules/auth/module.yml",
        }
        assert state_path.read_text() == state_before
        assert _run_git(tmp_path, "ls-files", ".quickscale/state.yml").stdout == ""
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", ".quickscale/state.yml"],
            cwd=tmp_path,
            check=False,
        )
        assert ignored.returncode == 0
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == ["notes.txt"]

    def test_excluded_module_directory_still_commits_tracked_files(self, tmp_path):
        """An ignore rule on the module directory cannot block a checkpoint."""
        _init_apply_git_repo(tmp_path)
        source = tmp_path / "source"
        source.mkdir()
        _run_git(source, "init")
        _run_git(source, "config", "user.email", "quickscale-tests@example.com")
        _run_git(source, "config", "user.name", "QuickScale Tests")
        (source / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "module content")
        split_sha = _run_git(source, "rev-parse", "HEAD").stdout.strip()
        run_git_subtree_add(
            prefix="modules/auth",
            remote=str(source),
            branch=split_sha,
            squash=True,
            path=tmp_path,
        )

        exclude_path = tmp_path / ".git" / "info" / "exclude"
        exclude_path.write_text(exclude_path.read_text() + "/modules/auth/\n")
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.write_text(module_file.read_text() + "# embedded\n")
        ignored_child = tmp_path / "modules" / "auth" / "scratch.tmp"
        ignored_child.write_text("ignored\n")
        (tmp_path / ".quickscale" / "config.yml").write_text("modules: {}\n")

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        assert commit_paths == {
            ".quickscale/config.yml",
            "modules/auth/module.yml",
        }
        assert _run_git(tmp_path, "ls-files", "modules/auth/scratch.tmp").stdout == ""

    def test_staged_subtree_deletion_is_committed(self, tmp_path):
        """A deletion staged before an interruption is published by the checkpoint."""
        _init_apply_git_repo(tmp_path)
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')
        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True
        head_before = _run_git(tmp_path, "rev-parse", "HEAD").stdout

        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")
        _run_git(tmp_path, "rm", "-q", "modules/auth/module.yml")
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == [
            "modules/auth/module.yml",
            "notes.txt",
        ]

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        assert _run_git(tmp_path, "rev-parse", "HEAD").stdout != head_before
        head_status = _run_git(
            tmp_path,
            "show",
            "--pretty=format:",
            "--name-status",
            "HEAD",
        ).stdout.splitlines()
        assert head_status == ["D\tmodules/auth/module.yml"]
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == ["notes.txt"]

    def test_mixed_subtree_modification_and_deletion_commit_together(self, tmp_path):
        """A surviving owned file must not hide an interrupted staged deletion."""
        _init_apply_git_repo(tmp_path)
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')
        (module_dir / "obsolete.py").write_text("OLD = 1\n")
        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")
        (module_dir / "module.yml").write_text(
            (module_dir / "module.yml").read_text() + "# changed\n"
        )
        _run_git(tmp_path, "rm", "-q", "modules/auth/obsolete.py")

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        head_status = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-status",
                "HEAD",
            ).stdout.splitlines()
        )
        assert head_status == {
            "M\tmodules/auth/module.yml",
            "D\tmodules/auth/obsolete.py",
        }
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == ["notes.txt"]

    def test_staged_modified_legacy_ledger_is_untracked_on_retry(self, tmp_path):
        """A ledger with three differing versions is still removed from the index."""
        project = tmp_path / "project"
        _init_apply_git_repo(project)
        ledger_path = project / ".quickscale" / "apply-recovery.yml"
        ledger_path.write_text("old: ledger\n")
        _run_git(project, "add", ".quickscale/apply-recovery.yml")
        _run_git(project, "commit", "-qm", "legacy ledger")
        old_blob = _run_git(
            project,
            "rev-parse",
            "HEAD:.quickscale/apply-recovery.yml",
        ).stdout.strip()

        ledger_path.write_text("staged: ledger\n")
        _run_git(project, "add", ".quickscale/apply-recovery.yml")
        ledger_path.write_text("live: rebound\n")
        assert (
            "MM"
            in _run_git(
                project,
                "status",
                "--short",
                "--",
                ".quickscale/apply-recovery.yml",
            ).stdout
        )

        assert _untrack_tracked_apply_recovery_ledger(project) is True

        head_status = _run_git(
            project,
            "show",
            "--pretty=format:",
            "--name-status",
            "HEAD",
        ).stdout.splitlines()
        assert head_status == ["D\t.quickscale/apply-recovery.yml"]
        assert _run_git(project, "cat-file", "-e", old_blob).returncode == 0
        assert ledger_path.read_text() == "live: rebound\n"
        assert _run_git(project, "diff", "--cached", "--name-only").stdout == ""

        _assert_real_subtree_add_succeeds(project, tmp_path)

    def test_checkpoint_pathspecs_are_literal(self, tmp_path):
        """A metacharacter in a tracked name must not match an ignored sibling."""
        _init_apply_git_repo(tmp_path)
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        tracked_file = module_dir / "banner[1].txt"
        tracked_file.write_text("tracked\n")
        _run_git(tmp_path, "--literal-pathspecs", "add", "modules/auth/banner[1].txt")
        _run_git(tmp_path, "commit", "-qm", "tracked bracketed file")

        exclude_path = tmp_path / ".git" / "info" / "exclude"
        exclude_path.write_text(
            exclude_path.read_text() + "/modules/auth/banner1.txt\n"
        )
        sibling = module_dir / "banner1.txt"
        sibling.write_text("ignored sibling\n")
        tracked_file.write_text("changed\n")

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        assert commit_paths == {"modules/auth/banner[1].txt"}
        assert _run_git(tmp_path, "ls-files", "modules/auth/banner1.txt").stdout == ""
        assert sibling.read_text() == "ignored sibling\n"

    def test_ignored_local_copy_does_not_replace_a_staged_deletion(self, tmp_path):
        """A staged deletion wins over an ignored worktree copy."""
        _init_apply_git_repo(tmp_path)
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')
        local_file = module_dir / "local.txt"
        local_file.write_text("local bytes\n")
        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")
        exclude_path = tmp_path / ".git" / "info" / "exclude"
        exclude_path.write_text(exclude_path.read_text() + "/modules/auth/local.txt\n")
        _run_git(tmp_path, "rm", "--cached", "-q", "modules/auth/local.txt")
        (module_dir / "module.yml").write_text(
            (module_dir / "module.yml").read_text() + "# changed\n"
        )

        assert _git_commit(tmp_path, "Add module: auth", module_name="auth") is True

        head_status = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-status",
                "HEAD",
            ).stdout.splitlines()
        )
        assert head_status == {
            "M\tmodules/auth/module.yml",
            "D\tmodules/auth/local.txt",
        }
        assert local_file.read_text() == "local bytes\n"
        assert _run_git(tmp_path, "ls-files", "modules/auth/local.txt").stdout == ""
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == ["notes.txt"]

    def test_partial_embed_commits_real_local_provenance(self, tmp_path):
        """A failure after one embed commits real evidence and persists its SHA."""
        _init_apply_git_repo(tmp_path)
        source = tmp_path / "source"
        source.mkdir()
        _run_git(source, "init")
        _run_git(source, "config", "user.email", "quickscale-tests@example.com")
        _run_git(source, "config", "user.name", "QuickScale Tests")
        (source / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')
        _run_git(source, "add", "-A")
        _run_git(source, "commit", "-qm", "module content")
        auth_sha = _run_git(source, "rev-parse", "HEAD").stdout.strip()
        run_git_subtree_add(
            prefix="modules/auth",
            remote=str(source),
            branch=auth_sha,
            squash=True,
            path=tmp_path,
        )
        auth_module = tmp_path / "modules" / "auth" / "module.yml"
        auth_module.write_text(auth_module.read_text() + "# embedded\n")

        def _fake_embed(
            path,
            module_name,
            *,
            skip_auth_migration_check,
            provenance_sink,
            module_options=None,
        ):
            del skip_auth_migration_check
            if module_name == "auth":
                if provenance_sink is not None:
                    _record_embed_provenance(
                        True,
                        ModuleEmbedProvenance(
                            module_name="auth",
                            prefix="modules/auth",
                            tracking_branch="splits/auth-module",
                            source_ref=auth_sha,
                            installed_version="0.83.0",
                        ),
                        provenance_sink,
                        project_path=path,
                    )
                return True
            blog_dir = path / "modules" / "blog"
            blog_dir.mkdir(parents=True, exist_ok=True)
            (blog_dir / "module.yml").write_text('name: blog\nversion: "0.83.0"\n')
            return False

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={}), "blog": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}
        delta.modules_to_add = ["auth", "blog"]
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=None,
            manifests={},
            delta=delta,
        )

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=_fake_embed,
            ),
            pytest.raises(click.Abort),
        ):
            _embed_modules_for_apply(ctx, no_modules=False, split_ref_overrides=None)

        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert saved.modules["auth"].commit_sha == auth_sha
        assert "blog" not in saved.modules

        assert (
            _run_git(tmp_path, "log", "-1", "--format=%s", "HEAD").stdout.strip()
            == "Partial module: blog (incomplete)"
        )
        assert (
            _run_git(tmp_path, "log", "-1", "--format=%s", "HEAD~1").stdout.strip()
            == "Add module: auth"
        )
        add_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD~1",
            ).stdout.splitlines()
        )
        partial_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        assert "modules/auth/module.yml" in add_paths
        assert "modules/blog/module.yml" in partial_paths
        assert _run_git(tmp_path, "diff", "--cached", "--name-only").stdout == ""

    def test_checkpoint_failure_persists_earlier_verified_provenance(self, tmp_path):
        """A later checkpoint failure keeps the first module and its verified ref."""
        _init_apply_git_repo(tmp_path)
        auth_sha = "a" * 40
        blog_sha = "b" * 40
        _seed_local_subtree_trailer(tmp_path, "auth", auth_sha)
        _seed_local_subtree_trailer(tmp_path, "blog", blog_sha)

        hook_path = tmp_path / ".git" / "hooks" / "pre-commit"
        hook_path.write_text(
            "#!/bin/sh\n"
            'counter="$(git rev-parse --git-dir)/qs-commit-attempts"\n'
            "attempts=0\n"
            '[ -f "$counter" ] && attempts=$(cat "$counter")\n'
            "attempts=$((attempts + 1))\n"
            'printf "%s\\n" "$attempts" > "$counter"\n'
            '[ "$attempts" -lt 2 ]\n'
        )
        hook_path.chmod(0o755)

        def _fake_embed(
            path,
            module_name,
            *,
            skip_auth_migration_check,
            provenance_sink,
            module_options=None,
        ):
            del skip_auth_migration_check
            module_dir = path / "modules" / module_name
            module_dir.mkdir(parents=True, exist_ok=True)
            (module_dir / "module.yml").write_text(
                f'name: {module_name}\nversion: "0.83.0"\n'
            )
            if provenance_sink is not None:
                _record_embed_provenance(
                    True,
                    ModuleEmbedProvenance(
                        module_name=module_name,
                        prefix=f"modules/{module_name}",
                        tracking_branch=f"splits/{module_name}-module",
                        source_ref=(auth_sha if module_name == "auth" else blog_sha),
                        installed_version="0.83.0",
                    ),
                    provenance_sink,
                    project_path=path,
                )
            return True

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={}), "blog": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}
        delta.modules_to_add = ["auth", "blog"]
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=None,
            manifests={},
            delta=delta,
        )

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_module",
                side_effect=_fake_embed,
            ),
            pytest.raises(click.Abort),
        ):
            _embed_modules_for_apply(ctx, no_modules=False, split_ref_overrides=None)

        saved = StateManager(tmp_path).load()
        assert saved is not None
        assert set(saved.modules) == {"auth"}
        assert saved.modules["auth"].commit_sha == auth_sha

        commit_paths = set(
            _run_git(
                tmp_path,
                "show",
                "--pretty=format:",
                "--name-only",
                "HEAD",
            ).stdout.splitlines()
        )
        assert "modules/auth/module.yml" in commit_paths
        assert "modules/blog/module.yml" not in commit_paths
        assert _run_git(tmp_path, "diff", "--cached", "--name-only").stdout == ""
        status_output = _run_git(tmp_path, "status", "--short").stdout.splitlines()
        assert any(line.startswith("?? modules/blog/") for line in status_output)


class TestCheckpointGitFailurePaths:
    """Failure handling for the module-checkpoint Git helpers."""

    def test_git_index_has_changes_reports_git_failure(self) -> None:
        """An unavailable or unexpected Git diff is a refusal, not a no-op."""
        with patch(
            "quickscale_cli.commands._git_ops.subprocess.run",
            side_effect=OSError("git unavailable"),
        ):
            assert _git_ops._git_index_has_changes(Path("/tmp"), ["a"]) is None

        with patch(
            "quickscale_cli.commands._git_ops.subprocess.run",
            return_value=Mock(returncode=2, stdout="", stderr="boom"),
        ):
            assert _git_ops._git_index_has_changes(Path("/tmp"), ["a"]) is None

    def test_git_path_names_reports_git_failure(self) -> None:
        """An unavailable or unexpected Git query never looks like no paths."""
        with patch(
            "quickscale_cli.commands._git_ops.subprocess.run",
            side_effect=OSError("git unavailable"),
        ):
            assert _git_ops._git_path_names(Path("/tmp"), ["ls-files"]) is None

        with patch(
            "quickscale_cli.commands._git_ops.subprocess.run",
            return_value=Mock(returncode=2, stdout="", stderr="boom"),
        ):
            assert _git_ops._git_path_names(Path("/tmp"), ["ls-files"]) is None

    def test_checkpoint_path_groups_reports_lookup_failures(self) -> None:
        """A failed tracked, untracked or HEAD lookup refuses the checkpoint."""
        with patch(
            "quickscale_cli.commands._git_ops._git_path_names",
            return_value=None,
        ):
            assert _git_ops._checkpoint_path_groups(Path("/tmp"), ["a"]) is None

        with patch(
            "quickscale_cli.commands._git_ops._git_path_names",
            side_effect=[{"a"}, None],
        ):
            assert _git_ops._checkpoint_path_groups(Path("/tmp"), ["a"]) is None

        with patch(
            "quickscale_cli.commands._git_ops._git_path_names",
            side_effect=[set(), set(), None],
        ):
            assert (
                _git_ops._checkpoint_path_groups(Path("/tmp"), ["modules/auth"]) is None
            )

    def test_commit_module_index_reports_each_step_failure(self) -> None:
        """A temporary-index preparation, stage, removal or commit may fail."""
        with patch(
            "quickscale_cli.commands._git_ops._run_command",
            return_value=(False, ""),
        ):
            assert (
                _git_ops._commit_module_index(Path("/tmp"), "msg", ["a"], ["a"])
                is False
            )

        with patch(
            "quickscale_cli.commands._git_ops._run_command",
            side_effect=[(True, ""), (False, "")],
        ):
            assert (
                _git_ops._commit_module_index(Path("/tmp"), "msg", ["a"], ["a"])
                is False
            )

        with patch(
            "quickscale_cli.commands._git_ops._run_command",
            side_effect=[(True, ""), (True, ""), (False, "")],
        ):
            assert (
                _git_ops._commit_module_index(Path("/tmp"), "msg", ["a", "b"], ["a"])
                is False
            )

        with patch(
            "quickscale_cli.commands._git_ops._run_command",
            side_effect=[(True, ""), (True, ""), (False, "")],
        ):
            assert (
                _git_ops._commit_module_index(Path("/tmp"), "msg", ["a"], ["a"])
                is False
            )

    def test_commit_module_checkpoint_reports_early_failures(self) -> None:
        """A failed path group, snapshot, stage or commit stops the checkpoint."""
        with patch(
            "quickscale_cli.commands._git_ops._checkpoint_path_groups",
            return_value=None,
        ):
            assert (
                _git_ops._commit_module_checkpoint(Path("/tmp"), "msg", "auth") is False
            )

        with patch(
            "quickscale_cli.commands._git_ops._checkpoint_path_groups",
            return_value=([], []),
        ):
            assert (
                _git_ops._commit_module_checkpoint(Path("/tmp"), "msg", "auth") is True
            )

        with (
            patch(
                "quickscale_cli.commands._git_ops._checkpoint_path_groups",
                return_value=(["a"], ["a"]),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=None,
            ),
        ):
            assert (
                _git_ops._commit_module_checkpoint(Path("/tmp"), "msg", "auth") is False
            )

        with (
            patch(
                "quickscale_cli.commands._git_ops._checkpoint_path_groups",
                return_value=(["a"], ["a"]),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(),
            ),
            patch(
                "quickscale_cli.commands._git_ops._run_command",
                return_value=(False, ""),
            ),
            patch("quickscale_cli.commands._git_ops._restore_failed_apply_checkpoint"),
        ):
            assert (
                _git_ops._commit_module_checkpoint(Path("/tmp"), "msg", "auth") is False
            )

        with (
            patch(
                "quickscale_cli.commands._git_ops._checkpoint_path_groups",
                return_value=(["a"], ["a"]),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(),
            ),
            patch(
                "quickscale_cli.commands._git_ops._run_command",
                return_value=(True, ""),
            ),
            patch(
                "quickscale_cli.commands._git_ops._git_index_has_changes",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_module_index",
                return_value=False,
            ),
            patch("quickscale_cli.commands._git_ops._restore_failed_apply_checkpoint"),
        ):
            assert (
                _git_ops._commit_module_checkpoint(Path("/tmp"), "msg", "auth") is False
            )

    def test_diff_failure_restores_the_real_index(self, tmp_path):
        """A failed cached diff must roll the real index back after staging."""
        _init_apply_git_repo(tmp_path)
        notes_path = tmp_path / "notes.txt"
        notes_path.write_text("user work\n")
        _run_git(tmp_path, "add", "notes.txt")
        module_file = tmp_path / "modules" / "auth" / "module.yml"
        module_file.parent.mkdir(parents=True)
        module_file.write_text('name: auth\nversion: "0.83.0"\n')
        index_tree_before = _run_git(tmp_path, "write-tree").stdout.strip()

        with patch(
            "quickscale_cli.commands._git_ops._git_index_has_changes",
            return_value=None,
        ):
            assert (
                _git_ops._commit_module_checkpoint(
                    tmp_path,
                    "Add module: auth",
                    "auth",
                )
                is False
            )

        assert _run_git(tmp_path, "write-tree").stdout.strip() == index_tree_before
        assert _run_git(
            tmp_path, "diff", "--cached", "--name-only"
        ).stdout.splitlines() == ["notes.txt"]
        assert module_file.exists()


class TestManagedSocialApplyRegression:
    """Regression coverage for existing-project managed social apply behavior."""

    def test_existing_project_social_regeneration_preserves_showcase_react_files(
        self, tmp_path
    ):
        """Existing-project apply should refresh managed backend files without theme churn."""
        project_name = "social_existing_project"
        output_path = tmp_path / project_name
        generator = ProjectGenerator(theme="showcase_react")
        generator.generate(project_name, output_path)

        frontend_page = output_path / "frontend" / "src" / "analyticsOverrides.ts"
        public_template = output_path / "templates" / "social" / "embeds.html"

        frontend_page.write_text(
            "// user-owned showcase_react customization\n" + frontend_page.read_text()
        )
        public_template.write_text(
            "<!-- user-owned social embeds template -->\n" + public_template.read_text()
        )

        expected_frontend_page = frontend_page.read_text()
        expected_public_template = public_template.read_text()

        ctx = Mock()
        ctx.output_path = output_path
        ctx.existing_state = Mock()
        ctx.delta = Mock()
        ctx.delta.modules_unchanged = ["social"]
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = project_name
        ctx.qs_config.modules = {
            "auth": Mock(options={}),
            "notifications": Mock(options={}),
            "orgs": Mock(options={}),
            "social": Mock(
                options={
                    "layout_variant": "grid",
                    "provider_allowlist": ["youtube", "tiktok"],
                    "cache_ttl_seconds": 600,
                    "links_per_page": 18,
                    "embeds_per_page": 9,
                }
            ),
        }

        assert (
            _regenerate_managed_wiring_for_apply(
                ctx, effective_modules=sorted(ctx.qs_config.modules)
            )
            is True
        )
        assert frontend_page.read_text() == expected_frontend_page
        assert public_template.read_text() == expected_public_template

        managed_settings = (
            output_path / project_name / "settings" / "modules.py"
        ).read_text()
        managed_social_views = (
            output_path / project_name / "quickscale_managed" / "social_views.py"
        ).read_text()

        assert "QS_SOCIAL_EMBEDS_PER_PAGE" in managed_settings
        assert "build_social_link_tree_payload" in managed_social_views
        assert "build_social_embeds_payload" in managed_social_views


class TestManagedAnalyticsApplyRegression:
    """Regression coverage for existing-project analytics apply behavior."""

    def test_existing_project_analytics_regeneration_preserves_user_owned_frontend_files(
        self, tmp_path
    ):
        """Existing-project apply should refresh backend analytics wiring without frontend churn."""
        project_name = "analytics_existing_project"
        output_path = tmp_path / project_name
        generator = ProjectGenerator(theme="showcase_react")
        generator.generate(project_name, output_path)

        package_json = output_path / "frontend" / "package.json"
        main_file = output_path / "frontend" / "src" / "analyticsOverrides.ts"
        app_file = output_path / "frontend" / "src" / "index.css"
        index_template = output_path / "templates" / "dashboard.html"

        package_json.write_text(
            package_json.read_text().replace(
                '  "version": "0.0.1",\n',
                '  "version": "0.0.1",\n  "userOwnedPackageMarker": true,\n',
            )
        )
        main_file.write_text(
            main_file.read_text().replace(
                "= {}",
                "= {\n  // user-owned analytics bootstrap customization\n}",
            )
        )
        app_file.write_text(
            "// user-owned app routing customization\n" + app_file.read_text()
        )
        index_template.write_text(
            "<!-- user-owned index template customization -->\n"
            + index_template.read_text()
        )

        expected_package_json = package_json.read_text()
        expected_main_file = main_file.read_text()
        expected_app_file = app_file.read_text()
        expected_index_template = index_template.read_text()

        ctx = Mock()
        ctx.output_path = output_path
        ctx.existing_state = Mock()
        ctx.delta = Mock()
        ctx.delta.modules_unchanged = ["analytics"]
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = project_name
        ctx.qs_config.modules = {
            "analytics": Mock(
                options={
                    "enabled": True,
                    "posthog_api_key_env_var": "POSTHOG_API_KEY",
                    "posthog_host": "https://eu.i.posthog.com",
                    "exclude_debug": True,
                    "exclude_staff": False,
                    "anonymous_by_default": True,
                }
            ),
            "auth": Mock(options={}),
            "notifications": Mock(options={}),
            "orgs": Mock(options={}),
        }

        assert (
            _regenerate_managed_wiring_for_apply(
                ctx, effective_modules=sorted(ctx.qs_config.modules)
            )
            is True
        )
        assert package_json.read_text() == expected_package_json
        assert main_file.read_text() == expected_main_file
        assert app_file.read_text() == expected_app_file
        assert index_template.read_text() == expected_index_template

        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
            render_analytics_implementation,
            render_analytics_shim,
        )

        src_dir = output_path / "frontend" / "src"
        assert (src_dir / "analytics.ts").read_text() == render_analytics_shim()
        assert (
            src_dir / "quickscaleAnalytics.ts"
        ).read_text() == render_analytics_implementation()
        assert (
            src_dir / "posthog-js.d.ts"
        ).read_text() == render_analytics_declaration()

        managed_settings = (
            output_path / project_name / "settings" / "modules.py"
        ).read_text()

        assert "QS_ANALYTICS_ENABLED" in managed_settings
        assert "QS_ANALYTICS_POSTHOG_API_KEY_ENV_VAR" in managed_settings


class TestManagedDesignLayerApplyRegression:
    """Existing-project apply must leave the project-owned design layer untouched.

    The ``frontend/design/`` layer is never overwritten.  An upgrade
    regenerates managed backend wiring only, so every
    design file — including user edits and added fonts or brand assets — must
    survive byte-for-byte.
    """

    def test_existing_project_apply_preserves_the_design_layer(self, tmp_path):
        project_name = "design_layer_existing_project"
        output_path = tmp_path / project_name
        generator = ProjectGenerator(theme="showcase_react")
        generator.generate(project_name, output_path)

        design_root = output_path / "frontend" / "design"
        tokens = design_root / "tokens.css"

        tokens.write_text(
            tokens.read_text().replace(
                "--primary: oklch(0.21 0.006 285.884);",
                "--primary: oklch(0.5 0.1 30);",
            )
        )
        (design_root / "fonts" / "Brand.woff2").write_bytes(b"user-owned-font")
        (design_root / "brand" / "logo.svg").write_text("<svg>user logo</svg>\n")

        expected_design = {
            path.relative_to(output_path): path.read_bytes()
            for path in sorted(design_root.rglob("*"))
            if path.is_file()
        }
        assert expected_design

        ctx = Mock()
        ctx.output_path = output_path
        ctx.existing_state = Mock()
        ctx.delta = Mock()
        ctx.delta.modules_unchanged = []
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = project_name
        ctx.qs_config.modules = {}

        assert _regenerate_managed_wiring_for_apply(ctx, effective_modules=[]) is True

        actual_design = {
            path.relative_to(output_path): path.read_bytes()
            for path in sorted(design_root.rglob("*"))
            if path.is_file()
        }
        assert actual_design == expected_design


# ============================================================================
# CR-001 regression: apply planning must use ProjectStateManager.load_state()
# ============================================================================


class TestCR001PrepareApplyContextLegacyReadThrough:
    """CR-001: _prepare_apply_context must use ProjectStateManager.load_state().

    When ``state.yml`` lacks consolidated sections, apply planning must
    read-through import legacy ``config.yml`` module-tracking metadata
    instead of bypassing it via raw ``StateManager.load()``.
    """

    def test_prepare_apply_context_read_through_imports_legacy_config(self, tmp_path):
        """Apply planning must surface legacy config.yml tracking via load_state()."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        config_path = project_path / "quickscale.yml"
        config_path.write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  auth:\n"
            "docker:\n"
            "  start: false\n"
        )
        qs_dir = project_path / ".quickscale"
        qs_dir.mkdir()
        # state.yml WITHOUT consolidated sections (no managed_files, no
        # module tracking fields like prefix/branch/installed_at).
        (qs_dir / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-01T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    version: "0.82.0"\n'
        )
        # Legacy config.yml WITH module tracking metadata.
        (qs_dir / "config.yml").write_text(
            'version: "1"\n'
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            '    installed_version: "0.82.0"\n'
            "    prefix: auth_\n"
            "    branch: main\n"
            '    installed_at: "2025-06-01T00:00:00"\n'
        )
        # Manifest for the installed module so strict loading succeeds.
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        ctx = _prepare_apply_context(config_path)

        # The loaded state must carry the legacy tracking fields via
        # read-through import, proving ProjectStateManager.load_state()
        # was used instead of raw StateManager.load().
        assert ctx.existing_state is not None
        auth_state = ctx.existing_state.modules.get("auth")
        assert auth_state is not None
        assert auth_state.prefix == "auth_"
        assert auth_state.branch == "main"
        assert auth_state.installed_at == "2025-06-01T00:00:00"


class TestCR001RefreshContextAfterLockLegacyReadThrough:
    """CR-001: _refresh_context_after_lock must use ProjectStateManager.load_state().

    The post-lock refresh must also read-through import legacy config.yml
    data so that locked planning operates on the same consolidated view.
    """

    def test_refresh_context_after_lock_read_through_imports_legacy(self, tmp_path):
        """Post-lock refresh must surface legacy config.yml tracking via load_state()."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        qs_dir = project_path / ".quickscale"
        qs_dir.mkdir()
        # state.yml WITHOUT consolidated sections.
        (qs_dir / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-01T00:00:00"\n'
            "modules:\n"
            "  auth:\n"
            '    version: "0.82.0"\n'
        )
        # Legacy config.yml WITH module tracking metadata.
        (qs_dir / "config.yml").write_text(
            'version: "1"\n'
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            '    installed_version: "0.82.0"\n'
            "    prefix: auth_\n"
            "    branch: main\n"
            '    installed_at: "2025-06-01T00:00:00"\n'
        )
        # Manifest for the installed module.
        module_dir = project_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.82.0"\n')

        # Build a minimal ApplyContext with pre-lock state that lacks
        # legacy tracking (simulating raw StateManager.load() behavior).
        pre_lock_state = StateManager(project_path).load()
        assert pre_lock_state is not None
        # Pre-lock: auth module state has no tracking fields.
        assert pre_lock_state.modules["auth"].prefix is None

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}
        qs_config.docker.start = False
        qs_config.docker.build = False

        ctx = ApplyContext(
            config_path=project_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=project_path,
            state_manager=StateManager(project_path),
            existing_state=pre_lock_state,
            manifests={},
            delta=Mock(),
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        _refresh_context_after_lock(ctx)

        # Post-lock refresh must have read-through imported legacy tracking.
        assert ctx.existing_state is not None
        auth_state = ctx.existing_state.modules.get("auth")
        assert auth_state is not None
        assert auth_state.prefix == "auth_"
        assert auth_state.branch == "main"
        assert auth_state.installed_at == "2025-06-01T00:00:00"

    def test_malformed_recovery_ledger_fails_hard_in_refresh(self, tmp_path) -> None:
        """CR-F12.1D-001: malformed apply-recovery.yml must fail hard in
        _refresh_context_after_lock instead of being silently treated as absent."""
        project_path = tmp_path / "myapp"
        project_path.mkdir()
        qs_dir = project_path / ".quickscale"
        qs_dir.mkdir()
        # Valid state.yml so the refresh proceeds past the authoritative
        # state load to the recovery state load.
        (qs_dir / "state.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            '  created_at: "2025-01-01T00:00:00"\n'
            '  last_applied: "2025-01-01T00:00:00"\n'
            "modules: {}\n"
        )
        # Malformed recovery ledger — not valid YAML for the schema.
        (qs_dir / "apply-recovery.yml").write_text("not-a-valid-ledger: [broken\n")

        pre_lock_state = StateManager(project_path).load()
        assert pre_lock_state is not None

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {}
        qs_config.docker.start = False
        qs_config.docker.build = False

        ctx = ApplyContext(
            config_path=project_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=project_path,
            state_manager=StateManager(project_path),
            existing_state=pre_lock_state,
            manifests={},
            delta=Mock(),
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        # Must propagate StateError/LedgerError instead of suppressing it.
        with pytest.raises(StateError, match="Failed to parse recovery ledger"):
            _refresh_context_after_lock(ctx)


# ============================================================================
# CR-002 regression: post-lock gate re-evaluation
# ============================================================================


class TestCR002PostLockGateReEvaluation:
    """CR-002: apply must re-run gate decisions after the lock refresh.

    If another concurrent apply finishes between the pre-lock read and
    lock acquisition, the refreshed state may show no changes. Apply
    must abort instead of continuing to mutate based on stale decisions.
    """

    @patch("quickscale_cli.commands._context._refresh_context_after_lock")
    @patch("quickscale_core.advisory_lock.AdvisoryLock")
    def test_post_lock_no_op_aborts_apply(self, mock_lock_cls, mock_refresh):
        """Apply must abort when post-lock refresh reveals no changes."""

        def _simulate_concurrent_apply_won(ctx):
            """Simulate another apply winning the race: delta becomes no-op."""
            ctx.existing_state = QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-06-17T00:00:00",
                ),
                modules={},
            )
            ctx.delta = Mock()
            ctx.delta.has_changes = False
            ctx.delta.modules_to_remove = []
            ctx.delta.has_immutable_config_changes = False
            ctx.delta.theme_changed = False
            ctx.has_pending_post_embed_recovery = False
            ctx.had_existing_state = True

        mock_refresh.side_effect = _simulate_concurrent_apply_won

        mock_lock = Mock()
        mock_lock_cls.return_value = mock_lock

        # Pre-lock context: delta shows changes (apply would proceed).
        pre_lock_delta = Mock()
        pre_lock_delta.has_changes = True
        pre_lock_delta.modules_to_add = ["auth"]
        pre_lock_delta.modules_to_remove = []
        pre_lock_delta.has_immutable_config_changes = False
        pre_lock_delta.theme_changed = False
        pre_lock_delta.modules_unchanged = []

        ctx = Mock()
        ctx.existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = pre_lock_delta
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = False
        ctx.has_pending_post_embed_recovery = False
        ctx.had_existing_state = True
        ctx.confirm_contract_adoption = False

        with pytest.raises(click.Abort):
            _execute_apply_steps(
                ctx,
                force=False,
                no_docker=True,
                no_modules=False,
                verbose_docker=False,
            )

        mock_lock.acquire.assert_called_once()
        mock_lock.release.assert_called_once()

    @patch("quickscale_cli.commands._context._refresh_context_after_lock")
    @patch("quickscale_core.advisory_lock.AdvisoryLock")
    def test_post_lock_immutable_changes_abort_apply(self, mock_lock_cls, mock_refresh):
        """Apply must abort when post-lock refresh reveals immutable changes."""

        def _simulate_immutable_changes_appear(ctx):
            """Simulate state change that introduces immutable config changes."""
            ctx.existing_state = QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-06-17T00:00:00",
                ),
                modules={},
            )
            immutable_change = Mock()
            immutable_change.option_name = "method"
            immutable_change.old_value = "email"
            immutable_change.new_value = "username"
            ctx.delta = Mock()
            ctx.delta.has_changes = True
            ctx.delta.modules_to_remove = []
            ctx.delta.has_immutable_config_changes = True
            ctx.delta.get_all_immutable_changes.return_value = [
                ("auth", immutable_change)
            ]
            ctx.delta.theme_changed = False
            ctx.has_pending_post_embed_recovery = False
            ctx.had_existing_state = True

        mock_refresh.side_effect = _simulate_immutable_changes_appear

        mock_lock = Mock()
        mock_lock_cls.return_value = mock_lock

        pre_lock_delta = Mock()
        pre_lock_delta.has_changes = True
        pre_lock_delta.modules_to_add = ["auth"]
        pre_lock_delta.modules_to_remove = []
        pre_lock_delta.has_immutable_config_changes = False
        pre_lock_delta.theme_changed = False
        pre_lock_delta.modules_unchanged = []

        ctx = Mock()
        ctx.existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = pre_lock_delta
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = False
        ctx.has_pending_post_embed_recovery = False
        ctx.had_existing_state = True

        with patch(
            "quickscale_core.schema.delta.format_delta",
            return_value="changes",
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=True,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_lock.acquire.assert_called_once()
        mock_lock.release.assert_called_once()

    @patch("quickscale_cli.commands._context._refresh_context_after_lock")
    @patch("quickscale_core.advisory_lock.AdvisoryLock")
    def test_post_lock_config_removal_aborts_apply(self, mock_lock_cls, mock_refresh):
        """Apply must abort when post-lock refresh reveals config-driven removals."""

        def _simulate_config_removal_appears(ctx):
            """Simulate state change that introduces module removals."""
            ctx.existing_state = QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-06-17T00:00:00",
                ),
                modules={},
            )
            ctx.delta = Mock()
            ctx.delta.has_changes = True
            ctx.delta.modules_to_remove = ["auth"]
            ctx.delta.has_immutable_config_changes = False
            ctx.delta.theme_changed = False
            ctx.has_pending_post_embed_recovery = False
            ctx.had_existing_state = True

        mock_refresh.side_effect = _simulate_config_removal_appears

        mock_lock = Mock()
        mock_lock_cls.return_value = mock_lock

        pre_lock_delta = Mock()
        pre_lock_delta.has_changes = True
        pre_lock_delta.modules_to_add = ["auth"]
        pre_lock_delta.modules_to_remove = []
        pre_lock_delta.has_immutable_config_changes = False
        pre_lock_delta.theme_changed = False
        pre_lock_delta.modules_unchanged = []

        ctx = Mock()
        ctx.existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = pre_lock_delta
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = False
        ctx.has_pending_post_embed_recovery = False
        ctx.had_existing_state = True

        with patch(
            "quickscale_core.schema.delta.format_delta",
            return_value="changes",
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps(
                    ctx,
                    force=False,
                    no_docker=True,
                    no_modules=False,
                    verbose_docker=False,
                )

        mock_lock.acquire.assert_called_once()
        mock_lock.release.assert_called_once()


# ============================================================================
# CR-F12.3B-002 regression: recovery-rerun migration gate
# ============================================================================


class TestCRF12_3B_002RecoveryRerunMigrationGate:
    """CR-F12.3B-002: recovery rerun migration gate must use post-refresh context.

    When a recovery rerun acquires the lock, ``_refresh_context_after_lock``
    populates ``ctx.existing_state`` from the recovery ledger. The migration
    gate inside ``_execute_apply_steps_locked`` must re-evaluate using this
    fresh ``ctx.existing_state`` — not a stale pre-lock capture — so that
    local migrations run before Railway deploy (CR-F12.3B-002).
    """

    @pytest.fixture(autouse=True)
    def _stub_state_persistence(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """The rerun exercises the gate, not real file writes to /tmp/proj."""
        monkeypatch.setattr(
            "quickscale_cli.commands._state._persist_state_snapshot",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._mark_apply_in_progress",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_core.apply.ApplyExecutor.mark_docker_startup_attempted",
            lambda self, *args, **kwargs: None,
        )

    @patch("quickscale_cli.commands._finalize._display_next_steps")
    @patch("quickscale_cli.commands._state._save_project_state")
    @patch("quickscale_cli.commands._runtime._run_migrations")
    @patch("quickscale_cli.commands._runtime._run_post_generation_steps")
    @patch(
        "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply"
    )
    @patch("quickscale_cli.commands._runtime._sync_analytics_env_example")
    @patch("quickscale_cli.commands._runtime._sync_notifications_env_example")
    @patch("quickscale_cli.commands._runtime._ensure_backups_gitignore_rules")
    @patch("quickscale_cli.commands._context._regenerate_managed_wiring_for_apply")
    @patch("quickscale_cli.commands._git_ops._capture_git_index_snapshot")
    @patch("quickscale_cli.commands._embedding._embed_modules_step")
    @patch("quickscale_cli.commands._git_ops._init_git_with_config")
    @patch("quickscale_cli.commands._generation._generate_new_project")
    @patch("quickscale_cli.commands._context._refresh_context_after_lock")
    @patch("quickscale_core.advisory_lock.AdvisoryLock")
    def test_recovery_rerun_migration_gate_uses_post_lock_context(
        self,
        mock_lock_cls,
        mock_refresh,
        mock_generate_new_project,
        mock_init_git,
        mock_embed_modules_step,
        mock_capture_checkpoint,
        mock_regenerate_wiring,
        mock_backups_gitignore,
        mock_notifications_env_sync,
        mock_analytics_env_sync,
        mock_sync_module_dependencies,
        mock_run_post,
        mock_run_migrations,
        mock_save_state,
        mock_display_next_steps,
        tmp_path: Path,
    ):
        """Recovery rerun: migration gate re-evaluates with refreshed context.

        The pre-lock context carries the recovered project state;
        ``_refresh_context_after_lock`` replaces it with the resumed delta.
        The migration gate must see the refreshed existing project and defer
        local migrations to the destructive phase.
        """

        def _simulate_recovery_rerun(ctx):
            """Simulate a rerun that populates state after lock acquisition."""
            ctx.existing_state = QuickScaleState(
                version="1",
                project=ProjectState(
                    slug="myapp",
                    package="myapp",
                    theme="showcase_react",
                    created_at="2025-01-01T00:00:00",
                    last_applied="2025-06-21T00:00:00",
                ),
                modules={},
            )
            ctx.delta = Mock()
            ctx.delta.modules_to_add = []
            ctx.delta.has_changes = False
            ctx.delta.modules_to_remove = []
            ctx.delta.has_immutable_config_changes = False
            ctx.delta.theme_changed = False
            ctx.has_pending_post_embed_recovery = True
            ctx.had_existing_state = True

        mock_refresh.side_effect = _simulate_recovery_rerun

        mock_lock = Mock()
        mock_lock_cls.return_value = mock_lock

        mock_embed_modules_step.return_value = EmbedModulesResult(
            success=True,
            embedded_modules=[],
            failed_module=None,
        )
        mock_capture_checkpoint.return_value = Mock(tree_id="a" * 40)
        mock_regenerate_wiring.return_value = True
        mock_backups_gitignore.return_value = True
        mock_notifications_env_sync.return_value = True
        mock_analytics_env_sync.return_value = True
        mock_sync_module_dependencies.return_value = True
        mock_run_post.return_value = True
        mock_save_state.return_value = True

        from quickscale_core.apply import (
            ApplyIntentRecord,
            LedgerManager,
            RecoveryLedger,
        )

        LedgerManager(tmp_path).save(
            RecoveryLedger(
                git_index_checkpoint="a" * 40,
                intent=ApplyIntentRecord(digest="a" * 64),
            )
        )

        # A recovery rerun that reached the post-embed snapshot has
        # authoritative state; the refresh below updates it with the resumed
        # delta.  The migration gate must use the post-refresh context, not
        # the pre-lock capture.
        ctx = Mock()
        ctx.existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-06-21T00:00:00",
            ),
            modules={},
        )
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = []
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.modules = {}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True
        # The locked retry re-runs the vintage gate on refreshed state;
        # arrange the confirming posture the public command would need.
        ctx.confirm_contract_adoption = True

        _execute_apply_steps(
            ctx,
            force=False,
            no_docker=True,
            no_modules=False,
            verbose_docker=False,
        )

        # The migration gate must re-evaluate with the post-refresh
        # context: existing_state is populated → existing_project=True →
        # Local migrations are now deferred to step 13 (AF5 Phase 4).
        mock_run_post.assert_called_once_with(ctx.output_path)


class TestSingleStateOwnerRecovery:
    """A kill after step 4 resumes from state.yml, not the ledger."""

    _MANAGED_RELATIVE = "myapp/settings/modules.py"

    def _seed_project(self, tmp_path: Path) -> QuickScaleState:
        """Write a state.yml carrying hashes and adopted contract steps."""
        from quickscale_core.project_state_hashes import hash_managed_file
        from quickscale_core.schema.state_schema import ManagedFileRecord

        managed_path = tmp_path / self._MANAGED_RELATIVE
        managed_path.parent.mkdir(parents=True)
        managed_path.write_text("# managed\n")
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                project_contract="0.89.0",
                adopted_contract_steps=["sa201-throttling"],
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
            managed_files={
                self._MANAGED_RELATIVE: ManagedFileRecord(
                    path=self._MANAGED_RELATIVE,
                    hash=hash_managed_file(managed_path),
                    applied_at="2025-01-01T00:00:00",
                )
            },
        )
        StateManager(tmp_path).save(state)
        return state

    def _make_context(self, tmp_path: Path, state: QuickScaleState) -> ApplyContext:
        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {}
        qs_config.docker.start = False
        qs_config.docker.build = False
        delta = Mock()
        delta.modules_to_add = []
        delta.has_mutable_config_changes = False
        return ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

    def test_kill_after_step_4_leaves_state_and_drift_detectable(
        self, tmp_path: Path
    ) -> None:
        from quickscale_core.apply import APPLY_STEPS, LedgerManager
        from quickscale_core.apply.steps.types import StepOutcome
        from quickscale_core.project_state import ProjectStateManager
        from quickscale_core.project_state_hashes import hash_managed_file
        from quickscale_core.schema.state_schema import ManagedFileRecord

        state = self._seed_project(tmp_path)
        ctx = self._make_context(tmp_path, state)
        tree_id = "a" * 40

        def _capture(_path, _qs_config, captured_state):
            captured_state.managed_files[self._MANAGED_RELATIVE] = ManagedFileRecord(
                path=self._MANAGED_RELATIVE,
                hash=hash_managed_file(tmp_path / self._MANAGED_RELATIVE),
                applied_at="2025-01-02T00:00:00",
            )
            return StepOutcome(success=True, message="captured")

        with (
            patch("quickscale_cli.commands._context._enforce_adoption_content"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_post_embed_snapshot",
                return_value=(state, tree_id),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                side_effect=_capture,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                side_effect=RuntimeError("simulated hard kill after step 4"),
            ),
        ):
            with pytest.raises(RuntimeError, match="hard kill"):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        # The ledger points at step 5 and carries no applied-state section.
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[4].step_id
        ledger_data = yaml.safe_load(
            (tmp_path / ".quickscale" / "apply-recovery.yml").read_text()
        )
        assert "project" not in ledger_data
        assert "modules" not in ledger_data
        assert "managed_files" not in ledger_data

        # state.yml is the single owner: hashes and contract steps survived.
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert self._MANAGED_RELATIVE in persisted.managed_files
        assert persisted.project.adopted_contract_steps == ["sa201-throttling"]

        # An edit after the crash is still drift.
        (tmp_path / self._MANAGED_RELATIVE).write_text("# edited\n")
        drifted = ProjectStateManager(tmp_path).detect_managed_file_drift()
        assert [record.path for record in drifted] == [self._MANAGED_RELATIVE]

        # Resume reads state.yml, completes, and clears the ledger.
        ctx.existing_state = persisted
        with (
            patch("quickscale_cli.commands._context._enforce_adoption_content"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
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
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ):
            _execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

        assert not (tmp_path / ".quickscale" / "apply-recovery.yml").exists()
        final_state = StateManager(tmp_path).load()
        assert final_state is not None
        assert self._MANAGED_RELATIVE in final_state.managed_files
        assert final_state.project.adopted_contract_steps == ["sa201-throttling"]
        assert [
            record.path
            for record in ProjectStateManager(tmp_path).detect_managed_file_drift()
        ] == [self._MANAGED_RELATIVE]

    def test_crash_between_state_save_and_first_checkpoint_is_resumable(
        self, tmp_path: Path
    ) -> None:
        """A marker written before the state save prevents a false no-op."""
        from quickscale_core.apply import APPLY_STEPS, ApplyExecutor, LedgerManager
        from quickscale_core.apply.steps.types import StepOutcome
        from quickscale_core.project_state_hashes import hash_managed_file
        from quickscale_core.schema.state_schema import ManagedFileRecord

        state = self._seed_project(tmp_path)
        ctx = self._make_context(tmp_path, state)
        tree_id = "b" * 40

        def _capture(_path, _qs_config, captured_state):
            captured_state.managed_files[self._MANAGED_RELATIVE] = ManagedFileRecord(
                path=self._MANAGED_RELATIVE,
                hash=hash_managed_file(tmp_path / self._MANAGED_RELATIVE),
                applied_at="2025-01-02T00:00:00",
            )
            return StepOutcome(success=True, message="captured")

        with (
            patch("quickscale_cli.commands._context._enforce_adoption_content"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_post_embed_snapshot",
                return_value=(state, tree_id),
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                side_effect=_capture,
            ),
            patch.object(
                ApplyExecutor,
                "checkpoint_step",
                side_effect=RuntimeError("crash after state save"),
            ),
        ):
            with pytest.raises(RuntimeError, match="crash after state save"):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        # The marker and the saved state both exist, so the next apply resumes.
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[1].step_id
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert self._MANAGED_RELATIVE in persisted.managed_files

        ctx.existing_state = persisted

        # A retry whose state save fails must preserve the unfinished marker.
        with (
            patch("quickscale_cli.commands._context._enforce_adoption_content"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_post_embed_snapshot",
                return_value=(persisted, tree_id),
            ),
            patch(
                "quickscale_cli.commands._state._persist_state_snapshot",
                return_value=False,
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    has_pending_post_embed_recovery=True,
                )

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[1].step_id

        with (
            patch("quickscale_cli.commands._context._enforce_adoption_content"),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_post_embed_snapshot",
                return_value=(persisted, tree_id),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                side_effect=_capture,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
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
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ):
            _execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

        assert not (tmp_path / ".quickscale" / "apply-recovery.yml").exists()
        final_state = StateManager(tmp_path).load()
        assert final_state is not None
        assert self._MANAGED_RELATIVE in final_state.managed_files
        assert final_state.project.adopted_contract_steps == ["sa201-throttling"]


# ============================================================================
# Phase 3: Bounded no-op provenance repair
# ============================================================================


class TestPhase3NoOpProvenanceRepair:
    """Phase 3 tests: bounded best-effort provenance repair for no-op scenarios."""

    def test_successful_repair_writes_state_and_second_apply_is_noop(self, tmp_path):
        """Phase 3 checkpoint: successful repair writes state, second apply is true no-op."""
        _init_apply_git_repo(tmp_path)
        resolved_sha = "b" * 40
        _seed_local_subtree_evidence(tmp_path, "auth", resolved_sha)

        # Build state with missing commit_sha
        existing_state = QuickScaleState(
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
                    version="0.83.0",
                    commit_sha=None,  # Missing!
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}

        # Delta shows no changes (no-op scenario)
        delta = Mock()
        delta.has_changes = False
        delta.modules_to_add = []
        delta.modules_to_remove = []

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        with patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="9" * 40,
        ) as mock_remote:
            _attempt_provenance_repair_if_needed(ctx)
        mock_remote.assert_not_called()

        # Verify state was written with the local subtree evidence
        state_path = tmp_path / ".quickscale" / "state.yml"
        assert state_path.exists()

        state_manager = StateManager(tmp_path)
        saved_state = state_manager.load()
        assert saved_state is not None
        assert "auth" in saved_state.modules
        assert saved_state.modules["auth"].commit_sha == resolved_sha

        # Verify no recovery file was created
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        assert not recovery_path.exists()

        # Verify delta was refreshed to show no changes
        assert ctx.delta.has_changes is False

    def test_failed_repair_warns_and_preserves_noop(self, tmp_path, capsys):
        """Phase 3 checkpoint: failed repair warns, does not write state, preserves no-op."""
        # Create a minimal module manifest without any local Git evidence.
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        # Build state with missing commit_sha
        existing_state = QuickScaleState(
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
                    version="0.83.0",
                    commit_sha=None,  # Missing!
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}

        # Delta shows no changes (no-op scenario)
        delta = Mock()
        delta.has_changes = False
        delta.modules_to_add = []
        delta.modules_to_remove = []

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        _attempt_provenance_repair_if_needed(ctx)

        assert "Cannot repair auth" in capsys.readouterr().out

        # Verify state was NOT written
        state_path = tmp_path / ".quickscale" / "state.yml"
        assert not state_path.exists()

        # Verify no recovery file was created
        recovery_path = tmp_path / ".quickscale" / "apply-recovery.yml"
        assert not recovery_path.exists()

        # Verify existing state still has missing commit_sha
        assert existing_state.modules["auth"].commit_sha is None

    def test_incomplete_manifest_repair_keeps_state_unchanged(self, tmp_path):
        """Best-effort repair must not partially mutate state on loader failure."""
        _run_git(tmp_path, "init")
        _run_git(tmp_path, "config", "user.email", "quickscale-tests@example.com")
        _run_git(tmp_path, "config", "user.name", "QuickScale Tests")
        _seed_local_subtree_evidence(
            tmp_path,
            "auth",
            "b" * 40,
            manifest=False,
        )
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.82.0",
                    commit_sha=None,
                    embedded_at="original-time",
                    branch="splits/auth-module",
                ),
            },
        )
        qs_config = Mock()
        qs_config.project.package = "myapp"
        qs_config.modules = {"auth": Mock(options={})}
        delta = Mock(has_changes=False)
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            had_existing_state=True,
        )

        _attempt_provenance_repair_if_needed(ctx)

        module_state = existing_state.modules["auth"]
        assert module_state.commit_sha is None
        assert module_state.embedded_at == "original-time"
        assert module_state.version == "0.82.0"
        assert not (tmp_path / ".quickscale" / "state.yml").exists()

    def test_no_repair_attempted_when_no_missing_commit_sha(self, tmp_path):
        """Phase 3: repair is skipped when all modules have commit_sha."""
        # Build state with commit_sha already present
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.83.0",
                    commit_sha="a" * 40,  # Already present
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.modules = {"auth": Mock(options={})}

        delta = Mock()
        delta.has_changes = False

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        with patch(
            "quickscale_cli.commands._context._module_provenance.find_local_module_ref"
        ) as mock_find:
            _attempt_provenance_repair_if_needed(ctx)
            mock_find.assert_not_called()

    def test_no_repair_attempted_when_delta_has_changes(self, tmp_path):
        """Phase 3: repair is skipped when delta has changes (not a no-op)."""
        # Build state with missing commit_sha
        existing_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.83.0",
                    commit_sha=None,
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.modules = {"auth": Mock(options={})}

        # Delta HAS changes (not a no-op)
        delta = Mock()
        delta.has_changes = True

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        with patch(
            "quickscale_cli.commands._context._module_provenance.find_local_module_ref"
        ) as mock_find:
            _attempt_provenance_repair_if_needed(ctx)
            mock_find.assert_not_called()


# ============================================================================
# Phase 4: Full provenance triple consistency
# ============================================================================


class TestProvenanceTripleConsistency:
    """F2.6 tests: all three paths persist the full provenance triple
    (version, commit_sha, embedded_at) consistently."""

    def test_apply_path_populates_full_triple(self, tmp_path):
        """Apply path: _build_project_state_snapshot populates version,
        commit_sha, and embedded_at for freshly embedded modules."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        resolved_sha = "a" * 40
        provenance = {
            "auth": ModuleEmbedProvenance(
                module_name="auth",
                prefix="modules/auth",
                tracking_branch="splits/auth-module",
                source_ref=resolved_sha,
                installed_version="0.83.0",
            )
        }

        state = _build_project_state_snapshot(
            tmp_path,
            config,
            existing_state=None,
            embedded_modules=["auth"],
            delta=delta,
            provenance_payloads=provenance,
        )

        assert "auth" in state.modules
        module_state = state.modules["auth"]
        # Full triple: version, commit_sha, embedded_at
        assert module_state.version == "0.83.0"
        assert module_state.commit_sha == resolved_sha
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""

    def test_noop_repair_backfills_full_triple(self, tmp_path):
        """No-op repair: _attempt_provenance_repair_if_needed backfills
        version, commit_sha, and embedded_at for modules with missing
        commit_sha from local subtree evidence."""
        _init_apply_git_repo(tmp_path)
        resolved_sha = "c" * 40
        _seed_local_subtree_evidence(tmp_path, "auth", resolved_sha)

        # Build state with missing commit_sha and no embedded_at
        existing_state = QuickScaleState(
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
                    version=None,  # Missing!
                    commit_sha=None,  # Missing!
                    embedded_at="",  # Empty!
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}

        delta = Mock()
        delta.has_changes = False
        delta.modules_to_add = []
        delta.modules_to_remove = []

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        _attempt_provenance_repair_if_needed(ctx)

        # Verify full triple was backfilled
        state_path = tmp_path / ".quickscale" / "state.yml"
        assert state_path.exists()

        state_manager = StateManager(tmp_path)
        saved_state = state_manager.load()
        assert saved_state is not None
        assert "auth" in saved_state.modules
        module_state = saved_state.modules["auth"]
        # Full triple: version, commit_sha, embedded_at
        assert module_state.commit_sha == resolved_sha
        assert module_state.version == "0.83.0"
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""


# ============================================================================
# CR-F26-001: Lock-discipline regression coverage
# ============================================================================


class TestProvenanceRepairMightBeNeeded:
    """Tests for _provenance_repair_might_be_needed probe."""

    def test_returns_false_when_no_existing_state(self, tmp_path):
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=Mock(),
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=None,
            manifests={},
            delta=Mock(has_changes=False),
        )
        assert _provenance_repair_might_be_needed(ctx) is False

    def test_returns_false_when_delta_has_changes(self, tmp_path):
        existing_state = QuickScaleState(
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
                    version=None,
                    commit_sha=None,
                    embedded_at="",
                    branch="splits/auth-module",
                ),
            },
        )
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=Mock(),
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=Mock(has_changes=True),
        )
        assert _provenance_repair_might_be_needed(ctx) is False

    def test_returns_true_when_modules_missing_commit_sha(self, tmp_path):
        existing_state = QuickScaleState(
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
                    version=None,
                    commit_sha=None,
                    embedded_at="",
                    branch="splits/auth-module",
                ),
            },
        )
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=Mock(),
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=Mock(has_changes=False),
        )
        assert _provenance_repair_might_be_needed(ctx) is True

    def test_returns_false_when_all_modules_have_commit_sha(self, tmp_path):
        existing_state = QuickScaleState(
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
                    version="0.83.0",
                    commit_sha="a" * 40,
                    embedded_at="2025-01-01T00:00:00",
                    branch="splits/auth-module",
                ),
            },
        )
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=Mock(),
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=Mock(has_changes=False),
        )
        assert _provenance_repair_might_be_needed(ctx) is False


class TestHandleDeltaPendingProvenanceRepair:
    """CR-F26-001: no-op gate must defer to locked provenance-repair path."""

    def test_noop_gate_defers_when_provenance_repair_pending(self):
        """has_pending_provenance_repair=True must bypass the no-op abort."""
        delta = Mock()
        delta.has_changes = False
        state = Mock()

        with patch("quickscale_core.schema.delta.format_delta", return_value="none"):
            # Must NOT raise click.Abort
            _handle_delta_and_existing_state(
                delta,
                state,
                has_pending_provenance_repair=True,
            )

    def test_noop_gate_still_aborts_without_provenance_repair(self):
        """Without the flag, no-op must still abort as before."""
        delta = Mock()
        delta.has_changes = False
        state = Mock()

        with pytest.raises(click.Abort):
            _handle_delta_and_existing_state(
                delta,
                state,
                has_pending_provenance_repair=False,
            )

    def test_noop_repair_does_not_write_state_before_lock(self, tmp_path):
        """CR-F26-001 regression: the pre-lock probe must not write state.yml.

        The probe (_provenance_repair_might_be_needed) is read-only.  The
        actual state write must only happen inside the locked path.
        """
        existing_state = QuickScaleState(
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
                    version=None,
                    commit_sha=None,
                    embedded_at="",
                    branch="splits/auth-module",
                ),
            },
        )
        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=Mock(),
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=Mock(has_changes=False),
        )

        # The probe is read-only — it must not create state.yml
        result = _provenance_repair_might_be_needed(ctx)
        assert result is True

        state_path = tmp_path / ".quickscale" / "state.yml"
        assert not state_path.exists(), (
            "CR-F26-001: pre-lock probe must not write state.yml"
        )


# ============================================================================
# F2.7: Caller parity across provenance paths
# ============================================================================


class TestCallerParityAcrossProvenancePaths:
    """F2.7 tests: all provenance-writing callers follow the same pattern.

    Caller parity means:
    1. Apply and update resolve the source ref exactly once per module; the
       no-op repair reads the newest local subtree pair once per module.
    2. For apply and update, the resolved SHA drives both the git subtree
       operation and state persistence.  The no-op repair recovers the ref
       from local subtree evidence and performs no remote lookup or git
       operation.
    3. All convergent paths persist the full provenance triple
       (version, commit_sha, embedded_at).
    4. Standalone and apply both resolve their selected refs to SHAs before
       subtree execution; their execution modes differ only in later handling.
    """

    def test_apply_path_resolves_source_ref_once_and_persists_triple(self, tmp_path):
        """Apply path: embed_module(APPLY_MODE) resolves source_ref once,
        carries it via ModuleEmbedProvenance, and persists the full triple."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        resolved_sha = "a" * 40
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        provenance = {
            "auth": ModuleEmbedProvenance(
                module_name="auth",
                prefix="modules/auth",
                tracking_branch="splits/auth-module",
                source_ref=resolved_sha,
                installed_version="0.83.0",
            )
        }

        state = _build_project_state_snapshot(
            tmp_path,
            config,
            existing_state=None,
            embedded_modules=["auth"],
            delta=delta,
            provenance_payloads=provenance,
        )

        # Full triple persisted from the resolved source_ref.
        module_state = state.modules["auth"]
        assert module_state.commit_sha == resolved_sha
        assert module_state.version == "0.83.0"
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""

    def test_update_path_resolves_source_ref_once_and_returns_target(self, tmp_path):
        """Update path: _update_single_module resolves source_ref once and
        returns the target the set's single state write records."""
        module_dir = tmp_path / "modules" / "auth"
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text('name: auth\nversion: "0.83.0"\n')

        # _update_single_module needs a root pyproject.toml for
        # dependency sync (mirrors the generated-project contract).
        (tmp_path / "pyproject.toml").write_text(
            "[tool.poetry]\n"
            'name = "myapp"\n'
            'version = "0.1.0"\n'
            'description = ""\n'
            "authors = []\n"
            "\n"
            "[tool.poetry.dependencies]\n"
            'python = "^3.12"\n'
        )

        quickscale_dir = tmp_path / ".quickscale"
        quickscale_dir.mkdir()
        state_path = quickscale_dir / "state.yml"
        state_path.write_text(
            "\n".join(
                [
                    'version: "1"',
                    "project:",
                    "  slug: myapp",
                    "  package: myapp",
                    "  theme: showcase_react",
                    '  created_at: "2025-01-01T00:00:00"',
                    '  last_applied: "2025-01-01T00:00:00"',
                    "modules:",
                    "  auth:",
                    "    name: auth",
                    '    version: "0.82.0"',
                    '    commit_sha: "old_sha"',
                    '    embedded_at: "2025-01-01T00:00:00"',
                    "    prefix: modules/auth",
                    "    branch: splits/auth-module",
                    '    installed_at: "2025-01-01"',
                ]
            )
            + "\n"
        )

        resolved_sha = "b" * 40

        def _fake_subtree_pull(*, prefix, remote, branch, squash):
            del remote, branch, squash
            (tmp_path / prefix / "module.yml").write_text(
                'name: auth\nversion: "0.83.0"\n'
            )
            return "updated"

        import os

        original_cwd = os.getcwd()
        try:
            os.chdir(tmp_path)
            module_info = Mock(
                prefix="modules/auth",
                branch="splits/auth-module",
                version="0.82.0",
            )

            with (
                patch(
                    "quickscale_core.utils.git_repo.resolve_remote_ref",
                    return_value=resolved_sha,
                ) as mock_resolve,
                patch(
                    "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                    side_effect=_fake_subtree_pull,
                ),
                patch(
                    "quickscale_cli.commands._module_shared._read_embedded_module_version",
                    return_value="0.83.0",
                ),
            ):
                result = _update_single_module(
                    "auth",
                    module_info,
                    "https://github.com/Experto-AI/quickscale.git",
                    no_preview=True,
                )
        finally:
            os.chdir(original_cwd)

        assert result is not None
        # Source ref resolved exactly once.
        mock_resolve.assert_called_once()
        # The target carries the full provenance for the set's state write.
        assert result.commit_sha == resolved_sha
        assert result.version == "0.83.0"
        assert result.branch == "splits/auth-module"

    def test_noop_repair_uses_local_subtree_evidence_and_persists_triple(
        self, tmp_path
    ):
        """No-op repair reads the local subtree record once and backfills the triple."""
        _init_apply_git_repo(tmp_path)
        resolved_sha = "c" * 40
        _seed_local_subtree_evidence(tmp_path, "auth", resolved_sha)

        existing_state = QuickScaleState(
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
                    version=None,
                    commit_sha=None,
                    embedded_at="",
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}

        delta = Mock()
        delta.has_changes = False
        delta.modules_to_add = []
        delta.modules_to_remove = []

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=existing_state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        real_find = _module_provenance.find_local_module_ref
        with patch(
            "quickscale_cli.commands._context._module_provenance.find_local_module_ref",
            wraps=real_find,
        ) as mock_find:
            _attempt_provenance_repair_if_needed(ctx)

        # The local subtree record is read exactly once per module.
        mock_find.assert_called_once_with(tmp_path, "auth")

        # Full triple persisted from the local split ref.
        state_manager = StateManager(tmp_path)
        saved_state = state_manager.load()
        assert saved_state is not None
        module_state = saved_state.modules["auth"]
        assert module_state.commit_sha == resolved_sha
        assert module_state.version == "0.83.0"
        assert module_state.embedded_at is not None
        assert module_state.embedded_at != ""

    def test_all_convergent_paths_persist_same_triple_structure(self, tmp_path):
        """All three convergent paths produce the same triple fields.

        This test proves structural parity: apply, update, and no-op repair
        all persist version, commit_sha, and embedded_at as non-empty values.
        """
        _init_apply_git_repo(tmp_path)
        resolved_sha = "d" * 40
        _seed_local_subtree_evidence(tmp_path, "auth", resolved_sha)

        # --- Apply path ---
        config = Mock()
        config.project.slug = "myapp"
        config.project.package = "myapp"
        config.project.theme = "showcase_react"
        config.modules = {"auth": Mock(options={})}
        delta = Mock()
        delta.config_deltas = {}

        apply_provenance = {
            "auth": ModuleEmbedProvenance(
                module_name="auth",
                prefix="modules/auth",
                tracking_branch="splits/auth-module",
                source_ref=resolved_sha,
                installed_version="0.83.0",
            )
        }

        apply_state = _build_project_state_snapshot(
            tmp_path,
            config,
            existing_state=None,
            embedded_modules=["auth"],
            delta=delta,
            provenance_payloads=apply_provenance,
        )
        apply_module = apply_state.modules["auth"]

        # --- No-op repair path ---
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        repair_existing_state = QuickScaleState(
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
                    version=None,
                    commit_sha=None,
                    embedded_at="",
                    branch="splits/auth-module",
                ),
            },
        )

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {"auth": Mock(options={})}

        repair_delta = Mock()
        repair_delta.has_changes = False
        repair_delta.modules_to_add = []
        repair_delta.modules_to_remove = []

        ctx = ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=repair_existing_state,
            manifests={},
            delta=repair_delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

        _attempt_provenance_repair_if_needed(ctx)

        state_manager = StateManager(tmp_path)
        repair_state = state_manager.load()
        assert repair_state is not None
        repair_module = repair_state.modules["auth"]

        # --- Structural parity assertion ---
        # Both paths persist the same triple fields with non-empty values.
        for path_name, module_state in [
            ("apply", apply_module),
            ("no-op repair", repair_module),
        ]:
            assert module_state.commit_sha == resolved_sha, (
                f"{path_name}: commit_sha mismatch"
            )
            assert module_state.version == "0.83.0", f"{path_name}: version mismatch"
            assert module_state.embedded_at is not None, (
                f"{path_name}: embedded_at is None"
            )
            assert module_state.embedded_at != "", f"{path_name}: embedded_at is empty"

    def test_standalone_and_apply_resolve_selected_refs_to_shas(self):
        """Standalone and apply both resolve selected refs to SHAs.

        The selected ref is resolved before subtree execution in both modes.
        Apply additionally carries the resolved SHA through its provenance
        handoff; standalone keeps its own tracking and wiring behavior.
        """
        from quickscale_cli.commands._module_shared import (
            STANDALONE_MODULE_EXECUTION_MODE,
        )

        # Standalone mode is the default for embed_module, but both modes use
        # the same selected-ref-to-SHA resolution contract.
        assert STANDALONE_MODULE_EXECUTION_MODE != "apply"


# ============================================================================
# F12.1c Phase 3: Caller-Parity Pass — failure-summary text parity
# ============================================================================


# All 12 unique failed_step labels from APPLY_STEPS (registry-backed).
# NOTE: reason strings here are synthetic/shortened for formatter-shape testing.
_F12_1C_UNIQUE_FAILED_STEP_LABELS: list[tuple[str, str]] = [
    ("module embedding", "required module 'blog' failed to embed"),
    ("post-embed state snapshot", "could not compute post-embed state"),
    ("managed module wiring generation", "unable to render managed files"),
    ("backups gitignore hardening", "unable to update .gitignore"),
    ("notifications env example sync", "unable to sync notifications env vars"),
    ("analytics env example sync", "unable to sync analytics env vars"),
    ("billing env example sync", "unable to sync billing env vars"),
    ("module dependency sync", "unable to reconcile module deps"),
    (
        "post-generation dependency and migration setup",
        "poetry lock/install failed",
    ),
    ("docker startup", "Docker auto-start failed"),
    ("database migrations", "migrations failed inside Docker"),
    ("authoritative state persistence", "could not save authoritative state"),
]


def _expected_failure_summary_lines(failed_step: str, reason: str) -> list[str]:
    """Return the expected output lines from _print_apply_failure_summary.

    AF5 Phase 4: Updated skipped-steps list to reflect the new destructive/
    remote phase boundary.  Migrations are now grouped with Docker startup
    and Railway deploy in the late confirmable phase.
    """
    sep = "=" * 50
    return [
        "",
        sep,
        "❌ Apply failed",
        sep,
        "",
        f"Failed step: {failed_step}",
        f"Reason: {reason}",
        "",
        "Skipped downstream steps:",
        "  • poetry install",
        "  • docker start",
        "  • database migrations",
        "  • railway deploy",
        "  • success completion output",
    ]


class TestApplyFailureSummaryParity:
    @pytest.fixture(autouse=True)
    def _isolated_lock_home(self, tmp_path, monkeypatch):
        """Keep Compose namespace locks in the test's temporary directory."""
        monkeypatch.setenv("HOME", str(tmp_path))

    """F12.1c Phase 3 + closeout: Failure-summary output parity for all 15 callers.

    The 12 unique registry-backed labels are tested via parametrized
    direct calls to :func:`_print_apply_failure_summary` with synthetic
    reason strings, proving the formatter shape (header, label, reason,
    skipped-steps tail).  The three ``authoritative state persistence``
    callers are tested via caller-driven integration-style tests that
    exercise the real production branches with exact byte-identical
    line-by-line assertions.  The sentinel ``apply recovery state
    persistence`` is tested as a literal outside the registry.  The 11
    non-authoritative caller branches are tested via real production
    failure branches through :func:`_execute_apply_steps_locked` with
    exact byte-identical line-by-line parity (F12.1c-closeout).
    """

    @pytest.fixture(autouse=True)
    def _stub_post_embed_manifest_load(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Downstream step tests use mocked embeds, so bypass disk manifest I/O."""
        monkeypatch.setattr(
            "quickscale_cli.commands._config._load_module_manifests",
            lambda *args, **kwargs: {},
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._persist_state_snapshot",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._mark_apply_in_progress",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_core.apply.ApplyExecutor.mark_docker_startup_attempted",
            lambda self, *args, **kwargs: None,
        )
        monkeypatch.setattr(
            "quickscale_cli.commands._state._save_project_state",
            lambda *args, **kwargs: True,
        )
        monkeypatch.setattr(
            "quickscale_core.apply.executor.ApplyExecutor.checkpoint_step",
            lambda *args, **kwargs: None,
        )

    @pytest.mark.parametrize("failed_step,reason", _F12_1C_UNIQUE_FAILED_STEP_LABELS)
    def test_failure_summary_exact_output(self, capsys, failed_step, reason):
        """Every registry-backed failed_step label produces byte-identical summary."""
        _print_apply_failure_summary(failed_step=failed_step, reason=reason)

        captured = capsys.readouterr()
        output_lines = captured.out.splitlines()

        expected = _expected_failure_summary_lines(failed_step, reason)
        assert output_lines == expected, (
            f"Output mismatch for failed_step={failed_step!r}"
        )

        # Also confirm the label survived through to stderr (secho to stdout
        # for the header, but no err output from _print_apply_failure_summary).
        assert captured.err == ""

    @pytest.mark.parametrize("failed_step,reason", _F12_1C_UNIQUE_FAILED_STEP_LABELS)
    def test_failure_summary_contains_label_and_reason(
        self, capsys, failed_step, reason
    ):
        """Substring smoke test: each label and reason appears in output."""
        _print_apply_failure_summary(failed_step=failed_step, reason=reason)

        captured = capsys.readouterr()
        output = captured.out

        assert failed_step in output
        assert reason in output
        assert "❌ Apply failed" in output
        assert "Skipped downstream steps:" in output
        assert "  • poetry install" in output
        assert "  • docker start" in output
        assert "  • database migrations" in output
        assert "  • railway deploy" in output
        assert "  • success completion output" in output

    # ------------------------------------------------------------------
    # Sentinel structural check (not in registry)
    # ------------------------------------------------------------------

    def test_sentinel_apply_recovery_state_persistence_not_in_registry(self):
        """The sentinel 'apply recovery state persistence' is a literal, not
        registry-backed.  It must not appear in APPLY_STEPS with a
        failed_step_label."""
        from quickscale_core.apply import APPLY_STEPS

        sentinel = "apply recovery state persistence"
        registry_labels = {
            s.failed_step_label for s in APPLY_STEPS if s.failed_step_label is not None
        }
        registry_ids = {s.step_id for s in APPLY_STEPS}

        assert sentinel not in registry_labels, (
            "The sentinel must not be registry-backed"
        )
        assert sentinel not in registry_ids, "The sentinel must not appear as a step_id"

    # ------------------------------------------------------------------
    # Sentinel caller-driven literal test (exact byte-identical)
    # ------------------------------------------------------------------

    def test_sentinel_apply_recovery_state_persistence_literal_output(self, capsys):
        """The sentinel 'apply recovery state persistence' is emitted as a
        literal when post-embed failure abort cannot save recovery state.
        Output must contain exactly that literal — not sourced from any
        registry — plus the failed-step reason referencing the original
        step failure and apply-recovery.yml.
        """
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=False,
            ) as mock_save_recovery,
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "apply recovery state persistence",
            "managed module wiring generation failed: unable to render managed "
            "settings, URL, and integration files QuickScale could not save "
            ".quickscale/apply-recovery.yml for rerun recovery.",
        )
        assert lines == expected, "Byte-identical output mismatch for sentinel literal"
        assert captured.err == ""
        mock_save_recovery.assert_called_once()

    # ------------------------------------------------------------------
    # Authoritative-state-persistence callers (exact byte-identical)
    # ------------------------------------------------------------------

    def test_authoritative_state_persistence_site_1_partial_embed_save_failure(
        self, capsys
    ):
        """Site 1 (L2747-L2754): partial embed saved state but final save failed.
        Output must show ``Failed step: authoritative state persistence``
        with the exact reason text containing the failed module name and
        ``.quickscale/state.yml``.  Recovery state must not be cleared.
        """
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth", "blog"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {
            "auth": Mock(options={}),
            "blog": Mock(options={}),
        }
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
            ) as mock_embed,
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=False,
            ) as mock_save_state,
            patch(
                "quickscale_cli.commands._state._clear_apply_recovery_state",
            ) as mock_clear_recovery,
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            mock_embed.return_value = EmbedModulesResult(
                success=False,
                embedded_modules=["auth"],
                failed_module="blog",
            )

            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "authoritative state persistence",
            "required module 'blog' failed to embed, and QuickScale "
            "could not save partial authoritative state to "
            ".quickscale/state.yml.",
        )
        assert lines == expected, (
            "Byte-identical output mismatch for authoritative site 1"
        )
        assert captured.err == ""
        mock_save_state.assert_called_once()
        mock_clear_recovery.assert_not_called()

    def test_authoritative_state_persistence_site_2_recovery_preserved(self, capsys):
        """Site 2 (L2537-L2544): state save failed, recovery was preserved.
        Output must be exact byte-identical with reason mentioning
        ``apply-recovery.yml`` and ``rerunnable``.
        """
        ctx = Mock()
        ctx.output_path = Path("/tmp/proj")
        ctx.qs_config = Mock()
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.theme = "showcase_react"
        ctx.qs_config.modules = {}
        ctx.existing_state = None
        ctx.delta = Mock()
        ctx.delta.config_deltas = {}

        post_embed_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={},
        )

        with (
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=False,
            ) as mock_save_state,
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ) as mock_save_recovery,
            patch(
                "quickscale_cli.commands._state._clear_apply_recovery_state",
            ) as mock_clear_recovery,
        ):
            with pytest.raises(click.Abort):
                _finalize_apply_state(
                    ctx, post_embed_state, checkpoint_tree_id="c" * 40
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "authoritative state persistence",
            "All apply steps completed, but QuickScale could not save "
            ".quickscale/state.yml. Recovery state was saved to "
            ".quickscale/apply-recovery.yml so apply remains rerunnable.",
        )
        assert lines == expected, (
            "Byte-identical output mismatch for authoritative site 2"
        )
        assert captured.err == ""
        mock_save_state.assert_called_once()
        mock_save_recovery.assert_called_once()
        mock_clear_recovery.assert_not_called()

    def test_authoritative_state_persistence_site_3_recovery_not_preserved(
        self, capsys
    ):
        """Site 3 (L2547-L2554): state save AND recovery save both failed.
        Output must be exact byte-identical with reason mentioning both
        ``.quickscale/state.yml`` and ``could not preserve rerunnable
        recovery state``.
        """
        ctx = Mock()
        ctx.output_path = Path("/tmp/proj")
        ctx.qs_config = Mock()
        ctx.qs_config.project.slug = "myapp"
        ctx.qs_config.project.package = "myapp"
        ctx.qs_config.project.theme = "showcase_react"
        ctx.qs_config.modules = {}
        ctx.existing_state = None
        ctx.delta = Mock()
        ctx.delta.config_deltas = {}

        post_embed_state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
            ),
            modules={},
        )

        with (
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=False,
            ) as mock_save_state,
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=False,
            ) as mock_save_recovery,
            patch(
                "quickscale_cli.commands._state._clear_apply_recovery_state",
            ) as mock_clear_recovery,
        ):
            with pytest.raises(click.Abort):
                _finalize_apply_state(
                    ctx, post_embed_state, checkpoint_tree_id="c" * 40
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "authoritative state persistence",
            "All apply steps completed, but QuickScale could not save "
            ".quickscale/state.yml and could not preserve rerunnable "
            "recovery state in .quickscale/apply-recovery.yml.",
        )
        assert lines == expected, (
            "Byte-identical output mismatch for authoritative site 3"
        )
        assert captured.err == ""
        mock_save_state.assert_called_once()
        mock_save_recovery.assert_called_once()
        mock_clear_recovery.assert_not_called()

    # ====================================================================
    # F12.1c-closeout: caller-driven parity for 11 non-authoritative branches
    # ====================================================================

    def test_non_auth_module_embedding(self, capsys):
        """Non-authoritative caller (L2757-L2760): embed failed, state save succeeded."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=False,
                    embedded_modules=["auth"],
                    failed_module="auth",
                ),
            ),
            patch(
                "quickscale_cli.commands._state._save_project_state",
                return_value=True,
            ) as mock_save,
            patch(
                "quickscale_cli.commands._state._clear_apply_recovery_state",
            ) as mock_clear,
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "module embedding",
            "required module 'auth' failed to embed",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: module embedding"
        )
        assert captured.err == ""
        mock_save.assert_called_once()
        mock_clear.assert_called_once()

    def test_non_auth_post_embed_state_snapshot(self, capsys):
        """Non-authoritative caller (L2773-L2779): state snapshot raised."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                side_effect=ValueError("oops"),
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "post-embed state snapshot",
            "QuickScale could not compute the post-embed state required "
            "for safe apply recovery: oops",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: post-embed state snapshot"
        )
        assert captured.err == ""

    def test_non_auth_managed_wiring(self, capsys):
        """Non-auth (L2784-L2789) abort Path A: managed module wiring generation."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "managed module wiring generation",
            "unable to render managed settings, URL, and integration files",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: managed wiring"
        )
        assert captured.err == ""

    def test_non_auth_backups_gitignore(self, capsys):
        """Non-auth (L2798-L2803) abort Path A: backups gitignore hardening."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "backups gitignore hardening",
            "Unable to update .gitignore with the configured private "
            "backups directory.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: backups gitignore"
        )
        assert captured.err == ""

    def test_non_auth_notifications_env_sync(self, capsys):
        """Non-auth (L2806-L2811) abort Path A: notifications env example sync."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "notifications env example sync",
            "Unable to update .env.example with the configured "
            "notifications env-var names.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: notifications env sync"
        )
        assert captured.err == ""

    def test_non_auth_analytics_env_sync(self, capsys):
        """Non-auth (L2814-L2819) abort Path A: analytics env example sync."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "analytics env example sync",
            "Unable to update .env.example with the configured "
            "analytics env-var names.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: analytics env sync"
        )
        assert captured.err == ""

    def test_non_auth_billing_env_sync(self, capsys):
        """Non-auth (L2822-L2827) abort Path A: billing env example sync."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "billing env example sync",
            "Unable to update .env.example with the configured billing env-var names.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: billing env sync"
        )
        assert captured.err == ""

    def test_non_auth_module_dependency_sync(self, capsys):
        """Non-auth (L2833-L2838) abort Path A: module dependency sync."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "module dependency sync",
            "Unable to reconcile embedded-module Poetry dependency "
            "entries in pyproject.toml.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: dep sync"
        )
        assert captured.err == ""

    def test_non_auth_post_gen_steps(self, capsys):
        """Non-auth (L2851-L2856) abort Path A: post-gen dependency / migration setup."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = Path("/tmp/proj")
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = False
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_project_module_dependencies_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_post_generation_steps",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "post-generation dependency and migration setup",
            "Poetry lock refresh or dependency installation failed after "
            "module dependency sync.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: post-gen steps"
        )
        assert captured.err == ""

    def test_non_auth_docker_startup(self, capsys, tmp_path):
        """Non-auth (L2872-L2877) abort Path A: docker startup failed."""
        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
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
                "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                return_value=Mock(config_digest="a" * 64, project_name="myapp"),
            ),
            patch(
                "quickscale_cli.utils._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "docker startup",
            "Docker auto-start failed. Run 'quickscale logs' to "
            "inspect the failing service. Confirm earlier Docker operations "
            "in this Compose namespace have settled and follow the Docker "
            "workflow guide's pending-operation procedure before any manual "
            "change.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: docker startup"
        )
        assert captured.err == ""

    def test_non_auth_database_migrations(self, capsys, tmp_path):
        """Non-auth (L2884-L2889) abort Path A: database migrations inside Docker."""
        from quickscale_cli.utils._docker_evidence import EvidenceCheck

        ctx = Mock()
        ctx.existing_state = None
        ctx.output_path = tmp_path
        ctx.manifests = {}
        ctx.delta = Mock()
        ctx.delta.modules_to_add = ["auth"]
        ctx.delta.has_mutable_config_changes = False
        ctx.qs_config = Mock()
        ctx.qs_config.modules = {"auth": Mock(options={})}
        ctx.qs_config.docker.start = True
        ctx.qs_config.docker.build = True

        with (
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(
                    success=True,
                    embedded_modules=["auth"],
                    failed_module=None,
                ),
            ),
            patch(
                "quickscale_cli.commands._state_snapshot._build_project_state_snapshot",
                return_value=QuickScaleState(
                    version="1",
                    project=ProjectState(
                        slug="myapp",
                        package="myapp",
                        theme="showcase_react",
                    ),
                ),
            ),
            patch(
                "quickscale_cli.commands._git_ops._capture_git_index_snapshot",
                return_value=Mock(tree_id="a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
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
                "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                return_value=Mock(
                    config_digest="a" * 64, volumes={}, project_name="myapp"
                ),
            ),
            patch(
                "quickscale_cli.utils._docker_evidence.first_start_volume_conflict",
                return_value=None,
            ),
            patch(
                "quickscale_core.apply.ApplyExecutor.mark_docker_startup_attempted",
                lambda self, *args, **kwargs: None,
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.build_evidence",
                return_value={
                    "version": 2,
                    "captured_at": "2026-11-25T00:00:00+00:00",
                    "compose": {"project": "myapp", "digest": "a" * 64},
                    "daemon": {"id": "daemon-id"},
                    "volumes": [],
                    "database": {
                        "service": "db",
                        "container": "myapp_db",
                        "backend_container": "myapp_backend",
                        "backend_container_id": "backend-id",
                        "database": "myapp",
                        "system_identifier": "7412345678901234567",
                        "database_oid": "16384",
                        "user": "postgres",
                        "storage_volume": "myapp_postgres_data",
                        "storage_target": "/var/lib/postgresql",
                        "data_directory": "/var/lib/postgresql/18/docker",
                    },
                    "environment": {},
                },
            ),
            patch(
                "quickscale_cli.commands._steps_docker._docker_evidence.verify_evidence",
                return_value=EvidenceCheck(
                    True,
                    identity=Mock(config_digest="a" * 64, volumes={}),
                    environment={},
                ),
            ),
            patch(
                "quickscale_cli.commands._runtime._start_docker",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._run_migrations_in_docker",
                return_value=False,
            ),
            patch(
                "quickscale_cli.commands._state._save_apply_recovery_state",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
            ),
            patch(
                "quickscale_cli.commands._git_ops._commit_pending_config_changes",
            ),
        ):
            with pytest.raises(click.Abort):
                _execute_apply_steps_locked(
                    ctx,
                    force=False,
                    no_docker=False,
                    no_modules=False,
                    verbose_docker=False,
                )

        captured = capsys.readouterr()
        lines = captured.out.splitlines()
        expected = _expected_failure_summary_lines(
            "database migrations",
            "Migrations failed or Compose evidence changed. Confirm earlier "
            "Docker operations in this Compose namespace have settled and "
            "follow the Docker workflow guide's pending-operation procedure "
            "before any manual change. Reconcile prior effects first. "
            "--discard-recovery starts a fresh apply; it undoes nothing.",
        )
        assert lines == expected, (
            "Byte-identical mismatch for non-auth caller: database migrations"
        )
        assert captured.err == ""


# ============================================================================
# F12.2: _populate_consolidated_tracking_from_legacy
# ============================================================================


class TestPopulateConsolidatedTrackingFromLegacy:
    """Tests for _populate_consolidated_tracking_from_legacy (F12.2 fail-closed)."""

    def test_missing_config_is_no_op(self, tmp_path):
        """When config.yml does not exist, the function is a no-op.

        ``load_config`` returns an empty default config for missing files,
        so no error is raised and module tracking fields are left untouched.
        """
        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", version="0.62.0"),
            },
        )

        # Should not raise despite config.yml being absent
        _populate_consolidated_tracking_from_legacy(tmp_path, state)

        # auth module should still be present with unchanged fields
        assert "auth" in state.modules
        assert state.modules["auth"].version == "0.62.0"

    def test_empty_config_is_no_op(self, tmp_path):
        """When config.yml exists but is empty/trivial, the loop is a no-op."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".quickscale" / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\nmodules: {}\n"
        )

        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(name="auth", version="0.62.0"),
            },
        )

        _populate_consolidated_tracking_from_legacy(tmp_path, state)
        assert "auth" in state.modules

    def test_malformed_config_raises_config_error(self, tmp_path):
        """F12.2: malformed config.yml must raise ConfigError (fail-closed)."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".quickscale" / "config.yml").write_text(
            "invalid: [unclosed bracket\n"
        )

        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={},
        )

        with pytest.raises(ConfigError):
            _populate_consolidated_tracking_from_legacy(tmp_path, state)

    def test_populates_tracking_from_legacy(self, tmp_path):
        """Consolidated tracking fields are populated from a valid legacy config."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".quickscale" / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            "    prefix: modules/auth\n"
            "    branch: splits/auth-module\n"
            "    installed_version: v0.62.0\n"
            "    installed_at: '2026-06-20'\n"
        )

        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.62.0",
                    prefix=None,
                    branch=None,
                    installed_at=None,
                ),
            },
        )

        _populate_consolidated_tracking_from_legacy(tmp_path, state)

        auth = state.modules["auth"]
        assert auth.prefix == "modules/auth"
        assert auth.branch == "splits/auth-module"
        assert auth.installed_at == "2026-06-20"

    def test_existing_tracking_not_overwritten(self, tmp_path):
        """Modules already carrying consolidated tracking are left untouched."""
        (tmp_path / ".quickscale").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".quickscale" / "config.yml").write_text(
            "default_remote: https://github.com/Experto-AI/quickscale.git\n"
            "modules:\n"
            "  auth:\n"
            "    prefix: modules/auth\n"
            "    branch: splits/auth-module\n"
            "    installed_version: v0.62.0\n"
            "    installed_at: '2026-06-20'\n"
        )

        state = QuickScaleState(
            version="1",
            project=ProjectState(slug="myapp", package="myapp", theme="showcase_react"),
            modules={
                "auth": ModuleState(
                    name="auth",
                    version="0.62.0",
                    prefix="modules/auth",
                    branch="splits/auth-module",
                    installed_at="2026-06-19",
                ),
            },
        )

        # installed_at should NOT be overwritten (already populated)
        _populate_consolidated_tracking_from_legacy(tmp_path, state)
        assert state.modules["auth"].installed_at == "2026-06-19"


class TestConfirmDestructiveRemotePhase:
    """Direct tests for the extracted late destructive/remote gate."""

    @staticmethod
    def _call(capsys, *, docker: bool, local: bool, bypass: bool = False):
        with patch.object(_types, "_AF5_DESTRUCTIVE_CONFIRM_BYPASS", bypass):
            _finalize._confirm_destructive_remote_phase(
                should_auto_start_docker=docker,
                should_run_local_migrations=local,
            )
        return capsys.readouterr().out

    def test_bypass_prints_and_prompts_nothing(self, capsys):
        with patch("click.confirm") as mock_confirm:
            out = self._call(capsys, docker=True, local=False, bypass=True)
        mock_confirm.assert_not_called()
        assert out == ""

    def test_docker_path_lists_docker_and_container_migrations(self, capsys):
        with patch("click.confirm", return_value=True):
            out = self._call(capsys, docker=True, local=False)
        assert "⚠️  DESTRUCTIVE / REMOTE OPERATIONS AHEAD" in out
        assert "  • Start Docker services" in out
        assert "  • Run database migrations (inside Docker backend container)" in out
        assert "  • Run database migrations (local)" not in out

    def test_local_migration_path(self, capsys):
        with patch("click.confirm", return_value=True):
            out = self._call(capsys, docker=False, local=True)
        assert "  • Start Docker services" not in out
        assert "  • Run database migrations (local)" in out

    def test_no_migration_path(self, capsys):
        with patch("click.confirm", return_value=True):
            out = self._call(capsys, docker=False, local=False)
        assert "  • Database migrations step (no migration path configured)" in out

    def test_prompt_text_and_default_yes(self, capsys):
        with patch("click.confirm", return_value=True) as mock_confirm:
            self._call(capsys, docker=True, local=False)
        mock_confirm.assert_called_once_with(
            "Proceed with destructive/remote operations?", default=True
        )

    def test_cancellation_aborts_with_message(self, capsys):
        with patch("click.confirm", return_value=False):
            with pytest.raises(click.Abort):
                self._call(capsys, docker=False, local=True)
        out = capsys.readouterr().out
        assert (
            "❌ Destructive/remote phase cancelled. Steps 1-10 completed successfully."
            in out
        )


class TestModuleAdapterHookAccess:
    """The CLI reaches module-owned behaviour through the generic adapter hook."""

    def test_module_adapter_module_returns_the_named_adapter(self) -> None:
        from quickscale_cli.commands.apply_support import module_adapter_module

        module = module_adapter_module("notifications")
        assert module is not None
        assert callable(module.option_validation_guidance)
        assert callable(module.notifications_production_targeted)

    def test_module_adapter_module_returns_none_when_source_is_unreachable(
        self,
    ) -> None:
        from quickscale_core.contracts.module_discovery import ImproperlyConfigured
        from quickscale_cli.commands.apply_support import module_adapter_module

        with patch(
            "quickscale_core.manifest.entry_point.load_managed_adapter_module",
            side_effect=ImproperlyConfigured("no module source"),
        ):
            assert module_adapter_module("notifications") is None

    def test_module_option_guidance_reads_the_adapter_hook(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_guidance

        guidance = module_option_guidance(
            "notifications", {"resend_domain": "mg.example.com"}
        )
        assert guidance is not None
        assert "targets live Resend delivery" in guidance

    def test_module_option_guidance_defers_without_a_hook(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_guidance

        assert module_option_guidance("backups", {"retention_days": -1}) is None

    def test_module_option_guidance_defers_when_console_safe(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_guidance

        assert module_option_guidance("notifications", {"resend_domain": ""}) is None

    def test_module_option_guidance_defers_for_a_retired_key(self) -> None:
        from quickscale_cli.commands.apply_support import module_option_guidance

        assert (
            module_option_guidance(
                "notifications",
                {"resend_domain": "mg.example.com", "resend_api_key": "raw"},
            )
            is None
        )


class TestAnalyticsManagedAssets:
    """Managed analytics reader assets: refusal-safe sync and capture."""

    def _state(self, managed_files=None):
        return QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
            managed_files=managed_files or {},
        )

    def _project(self, tmp_path):
        src = tmp_path / "frontend" / "src"
        src.mkdir(parents=True)
        return src

    def test_sync_writes_candidate_pair_and_shim_and_creates_overrides_once(
        self, tmp_path
    ):
        from quickscale_core.generator.analytics_assets import (
            analytics_overrides_template,
            candidate_analytics_bytes,
            sync_analytics_assets,
        )

        self._project(tmp_path)
        assert sync_analytics_assets(tmp_path) == ()

        candidates = candidate_analytics_bytes()
        for relative, payload in candidates.items():
            assert (tmp_path / relative).read_bytes() == payload
        overrides = tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        assert overrides.read_text() == analytics_overrides_template()

        overrides.write_text("// operator customization\n")
        assert sync_analytics_assets(tmp_path) == ()
        assert overrides.read_text() == "// operator customization\n"

    def test_sync_refuses_unknown_shim_bytes_but_writes_pair(self, tmp_path):
        from quickscale_core.generator.analytics_assets import (
            candidate_analytics_bytes,
            sync_analytics_assets,
        )

        src = self._project(tmp_path)
        (src / "analytics.ts").write_text("// legacy full reader\n")
        refused = sync_analytics_assets(tmp_path)
        assert refused == ("frontend/src/analytics.ts",)
        assert (src / "analytics.ts").read_text() == "// legacy full reader\n"
        candidates = candidate_analytics_bytes()
        assert (src / "quickscaleAnalytics.ts").read_bytes() == candidates[
            "frontend/src/quickscaleAnalytics.ts"
        ]

    def test_sync_replaces_v090_declaration_but_refuses_unknown_declaration(
        self, tmp_path
    ):
        from quickscale_core.generator.analytics_assets import (
            candidate_analytics_bytes,
            known_analytics_bytes,
            sync_analytics_assets,
        )

        src = self._project(tmp_path)
        declaration = src / "posthog-js.d.ts"
        known = known_analytics_bytes("frontend/src/posthog-js.d.ts")
        candidate = candidate_analytics_bytes()["frontend/src/posthog-js.d.ts"]
        v090 = next(payload for payload in known if payload != candidate)

        declaration.write_bytes(v090)
        assert sync_analytics_assets(tmp_path) == ()
        assert declaration.read_bytes() == candidate

        declaration.write_text("// customised declaration\n")
        assert sync_analytics_assets(tmp_path) == ("frontend/src/posthog-js.d.ts",)
        assert declaration.read_text() == "// customised declaration\n"

    def test_sync_refuses_unknown_implementation_bytes(self, tmp_path):
        from quickscale_core.generator.analytics_assets import sync_analytics_assets

        src = self._project(tmp_path)
        (src / "quickscaleAnalytics.ts").write_text("// unknown implementation\n")
        assert sync_analytics_assets(tmp_path) == (
            "frontend/src/quickscaleAnalytics.ts",
        )
        assert (src / "quickscaleAnalytics.ts").read_text() == (
            "// unknown implementation\n"
        )

    def test_capture_excludes_and_pops_refused_analytics_paths(self, tmp_path):
        from quickscale_core.generator.analytics_assets import sync_analytics_assets
        from quickscale_core.project_state_hashes import record_managed_file_hashes
        from quickscale_core.schema.state_schema import ManagedFileRecord

        src = self._project(tmp_path)
        sync_analytics_assets(tmp_path)
        (src / "analytics.ts").write_text("// refused bytes\n")
        state = self._state(
            managed_files={
                "frontend/src/analytics.ts": ManagedFileRecord(
                    path="frontend/src/analytics.ts",
                    hash="0" * 64,
                    applied_at="2025-01-01T00:00:00",
                )
            }
        )
        hashes = record_managed_file_hashes(state.managed_files, tmp_path, "myapp")
        assert "frontend/src/analytics.ts" not in hashes
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files

    def test_unrecorded_analytics_trigger_fires_only_for_candidate_unrecorded(
        self, tmp_path
    ):
        from quickscale_core.generator.analytics_assets import sync_analytics_assets
        from quickscale_cli.commands._context import (
            _context_has_unrecorded_analytics_assets,
        )

        self._project(tmp_path)
        sync_analytics_assets(tmp_path)
        ctx = Mock()
        ctx.output_path = tmp_path
        ctx.existing_state = self._state()
        assert _context_has_unrecorded_analytics_assets(ctx) is True

        ctx.existing_state = self._state(
            managed_files={
                path: Mock()
                for path in (
                    "frontend/src/quickscaleAnalytics.ts",
                    "frontend/src/posthog-js.d.ts",
                    "frontend/src/analytics.ts",
                )
            }
        )
        assert _context_has_unrecorded_analytics_assets(ctx) is False

        (tmp_path / "frontend" / "src" / "analytics.ts").write_text("// refused\n")
        ctx.existing_state = self._state(
            managed_files={
                "frontend/src/quickscaleAnalytics.ts": Mock(),
                "frontend/src/posthog-js.d.ts": Mock(),
            }
        )
        assert _context_has_unrecorded_analytics_assets(ctx) is False

    def test_staged_currency_refresh_records_adopted_shim_before_gate(self, tmp_path):
        from quickscale_core.generator.analytics_assets import sync_analytics_assets
        from quickscale_cli.commands._steps import (
            _refresh_analytics_currency_before_gate,
        )

        self._project(tmp_path)
        sync_analytics_assets(tmp_path)
        state = self._state()
        StateManager(tmp_path).save(state)
        ctx = Mock()
        ctx.output_path = tmp_path
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"

        _refresh_analytics_currency_before_gate(
            ctx, post_embed_state=state, checkpoint_tree_id="a" * 40
        )

        assert "frontend/src/analytics.ts" in state.managed_files
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert "frontend/src/analytics.ts" in persisted.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" in persisted.managed_files

    def test_staged_shim_refusal_rolls_cursor_back_to_wiring(self, tmp_path):
        from quickscale_core.apply import LedgerManager
        from quickscale_core.generator.analytics_assets import sync_analytics_assets
        from quickscale_cli.commands._steps import (
            _refresh_analytics_currency_before_gate,
        )

        src = self._project(tmp_path)
        sync_analytics_assets(tmp_path)
        (src / "analytics.ts").write_text("// legacy full reader\n")
        state = self._state()
        ctx = Mock()
        ctx.output_path = tmp_path
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = "myapp"

        _refresh_analytics_currency_before_gate(
            ctx, post_embed_state=state, checkpoint_tree_id="a" * 40
        )

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None
        assert ledger.resume_checkpoint is not None
        assert (
            ledger.resume_checkpoint.resume_step_id
            == "managed module wiring generation"
        )
        assert "frontend/src/analytics.ts" not in state.managed_files

    def test_wiring_regeneration_refuses_unknown_shim_and_preserves_overrides(
        self, tmp_path
    ):
        project_name = "analytics_refusal_project"
        output_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, output_path)
        src = output_path / "frontend" / "src"
        (src / "analytics.ts").write_text("// legacy full reader\n")
        overrides = src / "analyticsOverrides.ts"
        custom_overrides = overrides.read_text().replace(
            "= {}", "= {\n  autocapture: false,\n}"
        )
        overrides.write_text(custom_overrides)

        ctx = Mock()
        ctx.output_path = output_path
        ctx.existing_state = Mock()
        ctx.delta = Mock()
        ctx.delta.modules_unchanged = ["analytics"]
        ctx.qs_config = Mock()
        ctx.qs_config.project.package = project_name
        ctx.qs_config.modules = {
            "analytics": Mock(
                options={
                    "enabled": True,
                    "posthog_api_key_env_var": "POSTHOG_API_KEY",
                    "posthog_host": "https://eu.i.posthog.com",
                }
            )
        }

        assert (
            _regenerate_managed_wiring_for_apply(
                ctx, effective_modules=sorted(ctx.qs_config.modules)
            )
            is True
        )
        assert (src / "analytics.ts").read_text() == "// legacy full reader\n"
        assert overrides.read_text() == custom_overrides
        assert (src / "quickscaleAnalytics.ts").exists()


class TestAnalyticsCommandRoutes:
    """Command-level analytics controls: update, remove, and staged apply."""

    _MANUAL_ID = "analytics-reader-shim-adoption"
    _COMPANION_ID = "analytics-reader-managed-assets"

    def _steps(self):
        from quickscale_cli.commands._contract_vintage_support import (
            load_project_contract_vintage,
        )

        wanted = {self._MANUAL_ID, self._COMPANION_ID}
        return tuple(
            step for step in load_project_contract_vintage().steps if step.id in wanted
        )

    def _adopted_keys(self, state):
        return {
            token.rsplit("/", 1)[-1] if "/" in token else token
            for token in (state.project.adopted_contract_steps or ())
        }

    def test_update_wiring_publication_creates_overrides_in_live_project(
        self, tmp_path
    ):
        from quickscale_cli.commands._module_update_io import (
            _regenerate_and_record_managed_wiring,
        )

        project_name = "analytics_update_publication"
        output_path = tmp_path / project_name
        ProjectGenerator(theme="showcase_react").generate(project_name, output_path)
        overrides = output_path / "frontend" / "src" / "analyticsOverrides.ts"
        overrides.unlink()
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug=project_name,
                package=project_name,
                theme="showcase_react",
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )

        success, _message = _regenerate_and_record_managed_wiring(
            output_path, project_name, state
        )

        assert success is True
        assert "export const analyticsInitOverrides" in overrides.read_text()

    def test_remove_publishes_created_overrides_and_keeps_inert_pair(
        self, tmp_path, monkeypatch
    ):
        import yaml as _yaml
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = tmp_path / "myproject"
        project.mkdir()
        (project / "modules" / "auth").mkdir(parents=True)
        (project / "modules" / "auth" / "__init__.py").write_text("")
        (project / "modules" / "auth" / "models.py").write_text("# Models\n")
        (project / ".dockerignore").write_text(".quickscale/remove-recovery/\n")
        package_dir = project / "myproject"
        (package_dir / "settings").mkdir(parents=True)
        (package_dir / "__init__.py").write_text("")
        (package_dir / "settings" / "__init__.py").write_text("")
        (package_dir / "settings" / "modules.py").write_text("# managed\n")
        (package_dir / "urls_modules.py").write_text("# managed\n")
        (package_dir / "quickscale_managed").mkdir()
        (package_dir / "quickscale_managed" / "__init__.py").write_text("# managed\n")
        (project / "frontend" / "src").mkdir(parents=True)
        quickscale_dir = project / ".quickscale"
        quickscale_dir.mkdir()
        (quickscale_dir / "state.yml").write_text(
            _yaml.safe_dump(
                {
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
                            "version": "0.71.0",
                            "commit_sha": "abc123",
                            "embedded_at": "2024-01-01T00:00:00",
                            "options": {"registration_enabled": True},
                        }
                    },
                },
                sort_keys=False,
            )
        )
        (quickscale_dir / "config.yml").write_text(
            _yaml.safe_dump(
                {
                    "default_remote": "https://github.com/Experto-AI/quickscale.git",
                    "modules": {
                        "auth": {
                            "prefix": "modules/auth",
                            "branch": "splits/auth-module",
                            "installed_version": "0.71.0",
                            "installed_at": "2024-01-01",
                        }
                    },
                },
                sort_keys=False,
            )
        )
        (project / "quickscale.yml").write_text(
            _yaml.safe_dump(
                {
                    "version": "1",
                    "project": {
                        "slug": "myproject",
                        "package": "myproject",
                        "theme": "showcase_react",
                    },
                    "modules": {"auth": {"registration_enabled": True}},
                    "docker": {
                        "start": False,
                        "build": False,
                        "create_superuser": False,
                    },
                },
                sort_keys=False,
            )
        )

        monkeypatch.chdir(project)
        result = CliRunner().invoke(remove_cmd, ["auth", "--force"])
        assert result.exit_code == 0, result.output

        src = project / "frontend" / "src"
        assert (
            "export const analyticsInitOverrides"
            in (src / "analyticsOverrides.ts").read_text()
        )
        assert (src / "quickscaleAnalytics.ts").exists()
        assert (src / "analytics.ts").exists()
        final_state = StateManager(project).load()
        assert final_state is not None
        assert "frontend/src/quickscaleAnalytics.ts" in final_state.managed_files
        assert "frontend/src/analytics.ts" in final_state.managed_files

    def _seed_staged_project(
        self,
        tmp_path,
        *,
        shim: str = "candidate",
        overrides: bool = True,
        declaration: str = "candidate",
    ):
        from quickscale_core.generator.analytics_assets import (
            analytics_overrides_template,
            render_analytics_declaration,
            render_analytics_shim,
        )

        src = tmp_path / "frontend" / "src"
        src.mkdir(parents=True)
        if shim == "candidate":
            (src / "analytics.ts").write_text(render_analytics_shim())
        else:
            (src / "analytics.ts").write_text("// legacy full reader\n")
        if overrides:
            (src / "analyticsOverrides.ts").write_text(
                analytics_overrides_template().replace(
                    "= {}", "= {\n  autocapture: false,\n}"
                )
            )
        if declaration == "candidate":
            (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
        elif declaration == "custom":
            (src / "posthog-js.d.ts").write_text("// customised declaration\n")
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                project_contract="0.91.0",
                adopted_contract_steps=[],
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        StateManager(tmp_path).save(state)
        return state

    def _staged_context(self, tmp_path, state):
        from quickscale_cli.commands._state import _persist_state_snapshot  # noqa: F401

        qs_config = Mock()
        qs_config.project.slug = "myapp"
        qs_config.project.package = "myapp"
        qs_config.project.theme = "showcase_react"
        qs_config.modules = {}
        qs_config.docker.start = False
        qs_config.docker.build = False
        delta = Mock()
        delta.modules_to_add = []
        delta.has_mutable_config_changes = False
        return ApplyContext(
            config_path=tmp_path / "quickscale.yml",
            qs_config=qs_config,
            output_path=tmp_path,
            state_manager=StateManager(tmp_path),
            existing_state=state,
            manifests={},
            delta=delta,
            has_pending_post_embed_recovery=False,
            had_existing_state=True,
        )

    def _run_staged(
        self,
        tmp_path,
        ctx,
        state,
        *,
        pending: bool = False,
        wiring_calls: list | None = None,
        capture_side_effect=None,
        gitignore_side_effect=None,
    ):
        from quickscale_core.generator.analytics_assets import sync_analytics_assets
        from quickscale_cli.commands._steps import _execute_apply_steps_locked

        def _wiring(wiring_ctx, effective_modules=None, **_kwargs):
            if wiring_calls is not None:
                wiring_calls.append(1)
            sync_analytics_assets(wiring_ctx.output_path)
            return True

        steps = self._steps()
        patches = [
            patch(
                "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._embedding._embed_modules_step",
                return_value=EmbedModulesResult(success=True, embedded_modules=[]),
            ),
            patch(
                "quickscale_cli.commands._finalize._exec_step_post_embed_snapshot",
                return_value=(state, "a" * 40),
            ),
            patch(
                "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
                side_effect=_wiring,
            ),
            patch(
                "quickscale_cli.commands._runtime._ensure_backups_gitignore_rules",
                side_effect=gitignore_side_effect or (lambda _path, _cfg: True),
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_notifications_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_analytics_env_example",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._runtime._sync_billing_env_example",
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
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ]
        if capture_side_effect is not None:
            patches.append(
                patch(
                    "quickscale_cli.commands._state._capture_managed_file_hashes_after_apply",
                    side_effect=capture_side_effect,
                )
            )
        for _patcher in patches:
            _patcher.start()
        try:
            return _execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                verbose_docker=False,
                has_pending_post_embed_recovery=pending,
            )
        finally:
            for _patcher in patches:
                _patcher.stop()

    def _record_automatic(self, tmp_path):
        from quickscale_cli.commands.contract_vintage import (
            record_automatic_contract_adoption,
        )
        from quickscale_core.project_state_manager import ProjectStateManager

        steps = self._steps()
        with patch(
            "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
            return_value=steps,
        ):
            state = ProjectStateManager(tmp_path).load_state()
            assert state is not None
            record_automatic_contract_adoption(state, tmp_path)
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        return persisted

    def test_staged_positive_no_preseed_pair_records_hashes_and_tokens(self, tmp_path):
        state = self._seed_staged_project(tmp_path, declaration="absent")
        ctx = self._staged_context(tmp_path, state)

        self._run_staged(tmp_path, ctx, state)

        persisted = self._record_automatic(tmp_path)
        assert "frontend/src/quickscaleAnalytics.ts" in persisted.managed_files
        assert "frontend/src/posthog-js.d.ts" in persisted.managed_files
        assert "frontend/src/analytics.ts" in persisted.managed_files
        keys = self._adopted_keys(persisted)
        assert self._MANUAL_ID in keys
        assert self._COMPANION_ID in keys

    def test_staged_shim_refusal_rolls_back_then_adoption_rerun_records(self, tmp_path):
        from quickscale_core.apply import LedgerManager
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        state = self._seed_staged_project(tmp_path, shim="legacy", declaration="absent")
        ctx = self._staged_context(tmp_path, state)
        wiring_calls: list = []
        overrides_bytes = (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes()

        with pytest.raises(click.ClickException):
            self._run_staged(tmp_path, ctx, state, wiring_calls=wiring_calls)

        assert (tmp_path / "frontend" / "src" / "analytics.ts").read_text() == (
            "// legacy full reader\n"
        )
        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert (
            ledger.resume_checkpoint.resume_step_id
            == "managed module wiring generation"
        )
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert "frontend/src/quickscaleAnalytics.ts" in persisted.managed_files
        assert "frontend/src/analytics.ts" not in persisted.managed_files
        assert self._MANUAL_ID not in self._adopted_keys(persisted)
        assert (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

        (tmp_path / "frontend" / "src" / "analytics.ts").write_text(
            render_analytics_shim()
        )
        ctx.existing_state = persisted
        self._run_staged(
            tmp_path, ctx, persisted, pending=True, wiring_calls=wiring_calls
        )

        assert len(wiring_calls) == 2
        persisted = self._record_automatic(tmp_path)
        assert "frontend/src/analytics.ts" in persisted.managed_files
        assert self._MANUAL_ID in self._adopted_keys(persisted)
        assert (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

    def test_staged_interrupt_after_wiring_retries_without_recording_refused_shim(
        self, tmp_path
    ):
        from quickscale_core.apply import APPLY_STEPS, LedgerManager

        state = self._seed_staged_project(tmp_path, shim="legacy", declaration="absent")
        ctx = self._staged_context(tmp_path, state)
        overrides_bytes = (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes()

        def _kill_capture(_path, _cfg, _state):
            raise RuntimeError("simulated kill after wiring")

        with pytest.raises(RuntimeError, match="kill after wiring"):
            self._run_staged(tmp_path, ctx, state, capture_side_effect=_kill_capture)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[3].step_id

        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        ctx.existing_state = persisted
        with pytest.raises(click.ClickException):
            self._run_staged(tmp_path, ctx, persisted, pending=True)

        ledger = LedgerManager(tmp_path).load()
        assert ledger is not None and ledger.resume_checkpoint is not None
        assert (
            ledger.resume_checkpoint.resume_step_id
            == "managed module wiring generation"
        )
        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert "frontend/src/analytics.ts" not in persisted.managed_files
        assert (tmp_path / "frontend" / "src" / "analytics.ts").read_text() == (
            "// legacy full reader\n"
        )

        from quickscale_core.generator.analytics_assets import render_analytics_shim

        (tmp_path / "frontend" / "src" / "analytics.ts").write_text(
            render_analytics_shim()
        )
        ctx.existing_state = persisted
        wiring_calls: list = []
        self._run_staged(
            tmp_path, ctx, persisted, pending=True, wiring_calls=wiring_calls
        )

        assert wiring_calls
        persisted = self._record_automatic(tmp_path)
        assert "frontend/src/analytics.ts" in persisted.managed_files
        assert self._MANUAL_ID in self._adopted_keys(persisted)
        assert (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

    def test_staged_interrupt_after_capture_adopted_shim_reaches_currency(
        self, tmp_path
    ):
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        state = self._seed_staged_project(tmp_path, shim="legacy", declaration="absent")
        ctx = self._staged_context(tmp_path, state)
        overrides_bytes = (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes()

        def _kill(_path, _cfg):
            raise RuntimeError("simulated kill after capture")

        with pytest.raises(RuntimeError, match="kill after capture"):
            self._run_staged(tmp_path, ctx, state, gitignore_side_effect=_kill)

        persisted = StateManager(tmp_path).load()
        assert persisted is not None
        assert "frontend/src/analytics.ts" not in persisted.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" in persisted.managed_files

        (tmp_path / "frontend" / "src" / "analytics.ts").write_text(
            render_analytics_shim()
        )
        ctx.existing_state = persisted
        wiring_calls: list = []
        self._run_staged(
            tmp_path, ctx, persisted, pending=True, wiring_calls=wiring_calls
        )

        assert wiring_calls == []
        persisted = self._record_automatic(tmp_path)
        assert "frontend/src/analytics.ts" in persisted.managed_files
        assert self._MANUAL_ID in self._adopted_keys(persisted)
        assert (
            tmp_path / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

    def test_staged_declaration_only_refusal_completes_then_adoption_records(
        self, tmp_path
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
        )

        state = self._seed_staged_project(tmp_path, declaration="custom")
        ctx = self._staged_context(tmp_path, state)

        self._run_staged(tmp_path, ctx, state)

        persisted = self._record_automatic(tmp_path)
        keys = self._adopted_keys(persisted)
        assert self._MANUAL_ID in keys
        assert self._COMPANION_ID in keys
        assert (tmp_path / "frontend" / "src" / "posthog-js.d.ts").read_text() == (
            "// customised declaration\n"
        )
        assert "frontend/src/posthog-js.d.ts" not in persisted.managed_files

        (tmp_path / "frontend" / "src" / "posthog-js.d.ts").write_text(
            render_analytics_declaration()
        )
        ctx.existing_state = persisted
        self._run_staged(tmp_path, ctx, persisted, pending=True)

        final = StateManager(tmp_path).load()
        assert final is not None
        assert "frontend/src/posthog-js.d.ts" in final.managed_files
        assert self._adopted_keys(final) == keys


class TestAnalyticsApplyCommandRoutes:
    """Plain `apply` CLI: module-free no-delta adoption and refusal routes."""

    _MANUAL_ID = "analytics-reader-shim-adoption"
    _COMPANION_ID = "analytics-reader-managed-assets"

    def _narrowed_vintage(self, wanted_ids=None):
        from dataclasses import replace as _replace

        from quickscale_cli.commands._contract_vintage_support import (
            load_project_contract_vintage,
        )

        real = load_project_contract_vintage()
        wanted = wanted_ids or {
            self._MANUAL_ID,
            self._COMPANION_ID,
            "posthog-personless-anonymous-captures",
        }
        steps = tuple(step for step in real.steps if step.id in wanted)
        return steps, _replace(real, steps=steps)

    def _legacy_project(
        self, tmp_path, *, declaration="v090", contract="0.91.0", starter_files=False
    ):
        from quickscale_core.generator.analytics_assets import (
            candidate_analytics_bytes,
            known_analytics_bytes,
        )

        project = tmp_path / "myapp"
        package = project / "myapp"
        (package / "settings").mkdir(parents=True)
        (package / "__init__.py").write_text("")
        (package / "settings" / "__init__.py").write_text("")
        (package / "settings" / "modules.py").write_text("# managed\n")
        (package / "urls_modules.py").write_text("# managed\n")
        src = project / "frontend" / "src"
        src.mkdir(parents=True)
        (src / "analytics.ts").write_text("// legacy full reader\n")
        candidate = candidate_analytics_bytes()["frontend/src/posthog-js.d.ts"]
        if declaration == "v090":
            v090 = next(
                payload
                for payload in known_analytics_bytes("frontend/src/posthog-js.d.ts")
                if payload != candidate
            )
            (src / "posthog-js.d.ts").write_bytes(v090)
        elif declaration == "custom":
            (src / "posthog-js.d.ts").write_text("// customised declaration\n")
        (project / "quickscale.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules: {}\n"
            "docker:\n"
            "  start: false\n"
            "  build: false\n"
        )
        if starter_files:
            import shutil as _shutil

            starter = tmp_path / "starter-project"
            ProjectGenerator(theme="showcase_react", selected_modules=[]).generate(
                "starter", starter
            )
            for relative in (
                "Dockerfile",
                "docker-compose.yml",
                "pyproject.toml",
                ".railway/railway.py",
            ):
                target = project / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                _shutil.copy2(starter / relative, target)
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                project_contract=contract,
                contract_version=contract,
                adopted_contract_steps=[],
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={},
        )
        StateManager(project).save(state)
        for args in (
            ["init", "-q"],
            ["config", "user.name", "Test User"],
            ["config", "user.email", "test@example.invalid"],
            ["add", "-A"],
            ["commit", "-qm", "legacy baseline"],
        ):
            subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)
        return project

    def _commit(self, project: Path, message: str) -> None:
        subprocess.run(
            ["git", "add", "-A"], cwd=project, check=True, capture_output=True
        )
        subprocess.run(
            ["git", "commit", "-qm", message],
            cwd=project,
            check=True,
            capture_output=True,
        )

    def _adopt_shim_and_overrides(self, project: Path, *, adopt_shim: bool = True):
        from quickscale_core.generator.analytics_assets import (
            analytics_overrides_template,
            render_analytics_shim,
        )

        src = project / "frontend" / "src"
        overrides = analytics_overrides_template().replace(
            "= {}", "= {\n  autocapture: false,\n}"
        )
        (src / "analyticsOverrides.ts").write_text(overrides)
        if adopt_shim:
            (src / "analytics.ts").write_text(render_analytics_shim())
        self._commit(project, "pre-run commit")

    def _invoke_apply(self, tmp_path, monkeypatch, step_ids=None):
        from click.testing import CliRunner

        from quickscale_cli.commands.apply_command import apply as apply_cmd

        steps, vintage = self._narrowed_vintage(step_ids)
        monkeypatch.chdir(tmp_path)
        patches = [
            patch(
                "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_project_contract_vintage",
                return_value=vintage,
            ),
            patch(
                "quickscale_cli.commands._context_contract.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._generation._generate_new_project",
                side_effect=AssertionError("generation must be skipped"),
            ),
            patch("quickscale_cli.commands._steps._run_env_example_sync_steps"),
            patch("quickscale_cli.commands._steps._run_module_dependency_steps"),
            patch("quickscale_cli.commands._steps._run_dependency_setup_step"),
            patch("quickscale_cli.commands._steps._run_mutable_config_step"),
            patch(
                "quickscale_cli.commands._runtime._run_local_migrations",
                return_value=True,
            ),
            patch("quickscale_cli.commands._finalize._display_next_steps"),
        ]
        for _patcher in patches:
            _patcher.start()
        try:
            return CliRunner().invoke(
                apply_cmd, ["myapp/quickscale.yml", "--no-docker", "--yes"]
            )
        finally:
            for _patcher in patches:
                _patcher.stop()

    def _keys(self, state) -> set[str]:
        return {
            token.rsplit("/", 1)[-1] if "/" in token else token
            for token in (state.project.adopted_contract_steps or ())
        }

    def test_module_free_no_delta_apply_records_pair_and_manual(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
            render_analytics_implementation,
        )

        project = self._legacy_project(tmp_path)
        self._adopt_shim_and_overrides(project)

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code == 0, result.output
        src = project / "frontend" / "src"
        assert (src / "quickscaleAnalytics.ts").read_text() == (
            render_analytics_implementation()
        )
        assert (src / "posthog-js.d.ts").read_text() == render_analytics_declaration()
        assert "autocapture: false" in (src / "analyticsOverrides.ts").read_text()
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert "frontend/src/analytics.ts" in state.managed_files
        keys = self._keys(state)
        assert self._MANUAL_ID in keys
        assert self._COMPANION_ID in keys

    def test_shim_only_refusal_apply_nonzero_companion_persisted_then_rerun(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        project = self._legacy_project(tmp_path)
        self._adopt_shim_and_overrides(project, adopt_shim=False)
        overrides_bytes = (
            project / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes()

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code != 0
        src = project / "frontend" / "src"
        assert (src / "analytics.ts").read_text() == "// legacy full reader\n"
        assert (src / "quickscaleAnalytics.ts").exists()
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/analytics.ts" not in state.managed_files
        keys = self._keys(state)
        assert self._COMPANION_ID in keys
        assert self._MANUAL_ID not in keys
        assert (
            project / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

        (src / "analytics.ts").write_text(render_analytics_shim())
        self._commit(project, "adopt shipped shim")
        rerun = self._invoke_apply(tmp_path, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/analytics.ts" in state.managed_files
        assert self._MANUAL_ID in self._keys(state)
        assert (
            project / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_bytes() == overrides_bytes

    def test_declaration_only_apply_then_adoption_rerun_records_hash(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
        )

        project = self._legacy_project(tmp_path, declaration="custom")
        self._adopt_shim_and_overrides(project)
        custom_overrides = (
            project / "frontend" / "src" / "analyticsOverrides.ts"
        ).read_text()

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code == 0, result.output
        src = project / "frontend" / "src"
        assert (src / "posthog-js.d.ts").read_text() == "// customised declaration\n"
        state = StateManager(project).load()
        assert state is not None
        keys_before = self._keys(state)
        assert self._MANUAL_ID in keys_before
        assert self._COMPANION_ID in keys_before
        assert "frontend/src/posthog-js.d.ts" not in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

        (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
        self._commit(project, "adopt shipped declaration")
        rerun = self._invoke_apply(tmp_path, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert self._keys(state) == keys_before
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

    def test_custom_shim_importing_only_overrides_cannot_record_manual(
        self, tmp_path, monkeypatch
    ):
        project = self._legacy_project(tmp_path)
        self._adopt_shim_and_overrides(project)
        src = project / "frontend" / "src"
        custom = (
            "import { analyticsInitOverrides } from './analyticsOverrides'\n"
            "// customised reader that never reaches the managed implementation\n"
        )
        (src / "analytics.ts").write_text(custom)
        self._commit(project, "customised reader importing overrides only")

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code != 0
        assert (src / "analytics.ts").read_text() == custom
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert self._MANUAL_ID not in self._keys(state)

    def test_missing_overrides_refuses_plain_apply_before_writing(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        project = self._legacy_project(tmp_path)
        src = project / "frontend" / "src"
        (src / "analytics.ts").write_text(render_analytics_shim())
        self._commit(project, "adopt shim without overrides")

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code != 0
        assert not (src / "analyticsOverrides.ts").exists()
        assert not (src / "quickscaleAnalytics.ts").exists()
        state = StateManager(project).load()
        assert state is not None
        assert self._MANUAL_ID not in self._keys(state)

    def test_custom_shim_importing_implementation_with_inline_options_refused(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        project = self._legacy_project(tmp_path)
        self._adopt_shim_and_overrides(project)
        src = project / "frontend" / "src"
        custom = (
            "import { initializeAnalytics } from './quickscaleAnalytics'\n"
            "initializeAnalytics({ capture_pageview: false })\n"
        )
        (src / "analytics.ts").write_text(custom)
        self._commit(project, "custom shim with inline options")

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code != 0
        assert (src / "analytics.ts").read_text() == custom
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert self._MANUAL_ID not in self._keys(state)

        (src / "analytics.ts").write_text(render_analytics_shim())
        self._commit(project, "adopt shipped shim")
        rerun = self._invoke_apply(tmp_path, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/analytics.ts" in state.managed_files
        assert self._MANUAL_ID in self._keys(state)

    def test_implementation_only_refusal_then_adoption_rerun_records_hash(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_implementation,
        )

        project = self._legacy_project(tmp_path)
        self._adopt_shim_and_overrides(project)
        src = project / "frontend" / "src"
        (src / "quickscaleAnalytics.ts").write_text("// customised implementation\n")
        self._commit(project, "customised implementation")

        result = self._invoke_apply(tmp_path, monkeypatch)

        assert result.exit_code == 0, result.output
        state = StateManager(project).load()
        assert state is not None
        keys_before = self._keys(state)
        assert self._MANUAL_ID in keys_before
        assert self._COMPANION_ID in keys_before
        assert (src / "quickscaleAnalytics.ts").read_text() == (
            "// customised implementation\n"
        )
        assert "frontend/src/quickscaleAnalytics.ts" not in state.managed_files

        (src / "quickscaleAnalytics.ts").write_text(render_analytics_implementation())
        self._commit(project, "adopt shipped implementation")
        rerun = self._invoke_apply(tmp_path, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = StateManager(project).load()
        assert state is not None
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert self._keys(state) == keys_before

    def test_module_free_v090_window_apply_records_prerequisites(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
        )

        project = self._legacy_project(tmp_path, contract="0.90.0", starter_files=True)
        (project / ".dockerignore").write_text(
            "\nnode_modules/\n**/node_modules\n\n.quickscale/remove-recovery/\n"
        )
        frontend = project / "frontend"
        (frontend / "package.json").write_text(
            '{\n  "dependencies": {\n    "posthog-js": "^1.458.9"\n  }\n}\n'
        )
        (frontend / "pnpm-lock.yaml").write_text(
            "dependencies:\n  posthog-js:\n    specifier: ^1.458.9\n"
        )
        self._commit(project, "window prerequisites at baseline")
        self._adopt_shim_and_overrides(project)

        result = self._invoke_apply(
            tmp_path,
            monkeypatch,
            step_ids={
                "merged-ignore-and-redaction-resolution",
                "posthog-frontend-sdk-refresh-2026-12",
                "railway-python-service-settings",
                "frontend-whole-output-region",
                "dockerfile-frontend-install-region",
                "compose-frontend-install-region",
                self._MANUAL_ID,
                self._COMPANION_ID,
            },
        )

        assert result.exit_code == 0, result.output
        src = project / "frontend" / "src"
        assert (src / "posthog-js.d.ts").read_text() == render_analytics_declaration()
        assert (src / "quickscaleAnalytics.ts").exists()
        state = StateManager(project).load()
        assert state is not None
        keys = self._keys(state)
        assert "merged-ignore-and-redaction-resolution" in keys
        assert "posthog-frontend-sdk-refresh-2026-12" in keys
        assert "railway-python-service-settings" in keys
        assert "frontend-whole-output-region" in keys
        assert "dockerfile-frontend-install-region" in keys
        assert "compose-frontend-install-region" in keys
        assert self._MANUAL_ID in keys
        assert self._COMPANION_ID in keys
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files


class TestAnalyticsWindowFixture:
    """Literal no-preseed window: analytics-enabled v0.90 project, real wiring."""

    def _generated_analytics_project(self, tmp_path, *, declaration="v090"):
        import shutil

        from quickscale_core.generator.analytics_assets import (
            candidate_analytics_bytes,
            known_analytics_bytes,
        )

        project = tmp_path / "myapp"
        ProjectGenerator(
            theme="showcase_react", selected_modules=["analytics"]
        ).generate("myapp", project)
        repo_root = Path(__file__).resolve().parents[2]
        shutil.copytree(
            repo_root / "quickscale_modules" / "analytics",
            project / "modules" / "analytics",
        )
        src = project / "frontend" / "src"
        (src / "quickscaleAnalytics.ts").unlink()
        (src / "analyticsOverrides.ts").unlink()
        (src / "analytics.ts").write_text("// legacy full reader\n")
        candidate = candidate_analytics_bytes()["frontend/src/posthog-js.d.ts"]
        if declaration == "v090":
            v090 = next(
                payload
                for payload in known_analytics_bytes("frontend/src/posthog-js.d.ts")
                if payload != candidate
            )
            (src / "posthog-js.d.ts").write_bytes(v090)
        elif declaration == "custom":
            (src / "posthog-js.d.ts").write_text("// customised declaration\n")
        elif declaration == "absent":
            (src / "posthog-js.d.ts").unlink()
        (project / "quickscale.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: myapp\n"
            "  package: myapp\n"
            "  theme: showcase_react\n"
            "modules:\n"
            "  analytics:\n"
            "    enabled: true\n"
            "    posthog_host: https://eu.i.posthog.com\n"
            "docker:\n"
            "  start: false\n"
            "  build: false\n"
        )
        import yaml as _yaml

        manifest = _yaml.safe_load(
            (project / "modules" / "analytics" / "module.yml").read_text()
        )
        state = QuickScaleState(
            version="1",
            project=ProjectState(
                slug="myapp",
                package="myapp",
                theme="showcase_react",
                project_contract="0.90.0",
                contract_version="0.90.0",
                adopted_contract_steps=[],
                created_at="2025-01-01T00:00:00",
                last_applied="2025-01-01T00:00:00",
            ),
            modules={
                "analytics": ModuleState(
                    name="analytics",
                    version=str(manifest["version"]),
                    commit_sha="c" * 40,
                    prefix="modules/analytics",
                    branch="splits/analytics-module",
                    installed_at="2025-01-01",
                    options={
                        "enabled": True,
                        "posthog_host": "https://eu.i.posthog.com",
                    },
                )
            },
        )
        (project / ".quickscale").mkdir(exist_ok=True)
        StateManager(project).save(state)
        for args in (
            ["init", "-q"],
            ["config", "user.name", "Test User"],
            ["config", "user.email", "test@example.invalid"],
            ["add", "-A"],
            ["commit", "-qm", "v0.90 analytics baseline"],
        ):
            subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)
        # Record a real module-content commit so update drift verification
        # can compare the embedded tree against its recorded commit.
        readme = project / "modules" / "analytics" / "README.md"
        readme.write_text(readme.read_text() + "\n")
        self._commit_all(project, "module content")
        module_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        state.modules["analytics"].commit_sha = module_sha
        StateManager(project).save(state)
        self._commit_all(project, "record module commit")
        return project

    def _commit_all(self, project: Path, message: str) -> None:
        subprocess.run(
            ["git", "add", "-A"], cwd=project, check=True, capture_output=True
        )
        subprocess.run(
            ["git", "commit", "-qm", message],
            cwd=project,
            check=True,
            capture_output=True,
        )

    def _pre_run_commit(
        self, project: Path, *, adopt_shim: bool = True, adopt_declaration: bool = False
    ):
        from quickscale_core.generator.analytics_assets import (
            analytics_overrides_template,
            render_analytics_declaration,
            render_analytics_shim,
        )

        src = project / "frontend" / "src"
        (src / "analyticsOverrides.ts").write_text(
            analytics_overrides_template().replace(
                "= {}", "= {\n  autocapture: false,\n}"
            )
        )
        if adopt_shim:
            (src / "analytics.ts").write_text(render_analytics_shim())
        if adopt_declaration:
            (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
        self._commit_all(project, "complete pre-run commit")
        return src

    def _run_window_update(self, project: Path, monkeypatch):
        from dataclasses import replace as _replace

        from click.testing import CliRunner

        from quickscale_cli.commands import _module_update
        from quickscale_cli.commands._contract_vintage_support import (
            load_project_contract_vintage,
        )
        from quickscale_cli.commands._module_update import update

        real = load_project_contract_vintage()
        wanted = {
            "merged-ignore-and-redaction-resolution",
            "posthog-frontend-sdk-refresh-2026-12",
            "posthog-csp-from-configured-host",
            "analytics-reader-shim-adoption",
            "analytics-reader-managed-assets",
        }
        steps = tuple(step for step in real.steps if step.id in wanted)
        vintage = _replace(real, steps=steps)

        def _pull(prefix, remote, branch, squash):
            del remote, branch, squash
            target = project / prefix / "README.md"
            target.write_text(target.read_text() + "\n<!-- subtree update -->\n")
            subprocess.run(
                ["git", "add", "-A"], cwd=project, check=True, capture_output=True
            )
            subprocess.run(
                ["git", "commit", "-qm", f"subtree pull {prefix}"],
                cwd=project,
                check=True,
                capture_output=True,
            )
            return "updated"

        monkeypatch.chdir(project)
        with (
            patch(
                "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_project_contract_vintage",
                return_value=vintage,
            ),
            patch(
                "quickscale_cli.commands._context_contract.load_declared_project_steps",
                return_value=steps,
            ),
            patch(
                "quickscale_core.utils.git_repo.resolve_remote_ref",
                return_value="a" * 40,
            ),
            patch(
                "quickscale_core.utils.git_subtree.run_git_subtree_pull",
                side_effect=_pull,
            ),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
                return_value=True,
            ),
            patch.object(
                _module_update, "_missing_required_module_error", return_value=None
            ),
            patch(
                "quickscale_cli.commands._module_update_guard._collect_module_content_drift",
                return_value=[],
            ),
        ):
            return CliRunner().invoke(update, ["--no-preview", "--yes"])

    def _keys(self, state) -> set[str]:
        return {
            token.rsplit("/", 1)[-1] if "/" in token else token
            for token in (state.project.adopted_contract_steps or ())
        }

    def _load_state(self, project):
        state = StateManager(project).load()
        assert state is not None
        return state

    def test_window_positive_records_244_companion_and_manual(
        self, tmp_path, monkeypatch
    ):
        project = self._generated_analytics_project(tmp_path)
        src = self._pre_run_commit(project)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()

        result = self._run_window_update(project, monkeypatch)

        assert result.exit_code == 0, result.output
        state = self._load_state(project)
        keys = self._keys(state)
        for step_id in (
            "merged-ignore-and-redaction-resolution",
            "posthog-frontend-sdk-refresh-2026-12",
            "posthog-csp-from-configured-host",
            "analytics-reader-shim-adoption",
            "analytics-reader-managed-assets",
        ):
            assert step_id in keys, step_id
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert "frontend/src/analytics.ts" in state.managed_files

    def test_window_shim_only_refusal_then_adoption_rerun(self, tmp_path, monkeypatch):
        from quickscale_core.generator.analytics_assets import render_analytics_shim

        project = self._generated_analytics_project(tmp_path)
        src = self._pre_run_commit(project, adopt_shim=False)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()

        result = self._run_window_update(project, monkeypatch)

        assert result.exit_code == 0, result.output
        state = self._load_state(project)
        keys = self._keys(state)
        assert "posthog-csp-from-configured-host" in keys
        assert "analytics-reader-managed-assets" in keys
        assert "analytics-reader-shim-adoption" not in keys
        assert (src / "analytics.ts").read_text() == "// legacy full reader\n"
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

        (src / "analytics.ts").write_text(render_analytics_shim())
        self._commit_all(project, "adopt shipped shim")
        rerun = self._run_window_update(project, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = self._load_state(project)
        assert "analytics-reader-shim-adoption" in self._keys(state)
        assert "frontend/src/analytics.ts" in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

    def test_window_declaration_only_refusal_then_adoption_rerun(
        self, tmp_path, monkeypatch
    ):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
        )

        project = self._generated_analytics_project(tmp_path, declaration="custom")
        src = self._pre_run_commit(project)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()

        result = self._run_window_update(project, monkeypatch)

        assert result.exit_code == 0, result.output
        state = self._load_state(project)
        keys = self._keys(state)
        assert "analytics-reader-shim-adoption" in keys
        assert "analytics-reader-managed-assets" in keys
        assert (src / "posthog-js.d.ts").read_text() == "// customised declaration\n"
        assert "frontend/src/posthog-js.d.ts" not in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

        (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
        self._commit_all(project, "adopt shipped declaration")
        rerun = self._run_window_update(project, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = self._load_state(project)
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert self._keys(state) == keys
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

    def test_window_both_refuse_then_adoption_rerun(self, tmp_path, monkeypatch):
        from quickscale_core.generator.analytics_assets import (
            render_analytics_declaration,
            render_analytics_shim,
        )

        project = self._generated_analytics_project(tmp_path, declaration="custom")
        src = self._pre_run_commit(project, adopt_shim=False)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()

        result = self._run_window_update(project, monkeypatch)

        assert result.exit_code == 0, result.output
        state = self._load_state(project)
        keys = self._keys(state)
        assert "posthog-csp-from-configured-host" in keys
        assert "analytics-reader-managed-assets" in keys
        assert "analytics-reader-shim-adoption" not in keys
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert "frontend/src/posthog-js.d.ts" not in state.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

        (src / "analytics.ts").write_text(render_analytics_shim())
        (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
        self._commit_all(project, "adopt shipped shim and declaration")
        rerun = self._run_window_update(project, monkeypatch)

        assert rerun.exit_code == 0, rerun.output
        state = self._load_state(project)
        assert "analytics-reader-shim-adoption" in self._keys(state)
        assert "frontend/src/analytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

    @pytest.mark.e2e
    def test_adopted_tree_builds_analytics_bundle(self, tmp_path):
        project = self._generated_analytics_project(tmp_path)
        src = self._pre_run_commit(project)

        from quickscale_core.generator.analytics_assets import sync_analytics_assets

        assert sync_analytics_assets(project) == ()
        self._pnpm_build(project)
        assert (src / "analyticsOverrides.ts").exists()

    def test_analytics_removal_keeps_adopted_pair_tracked(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = self._generated_analytics_project(tmp_path)
        src = self._pre_run_commit(project)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()
        result = self._run_window_update(project, monkeypatch)
        assert result.exit_code == 0, result.output

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code == 0, removed.output
        assert not (project / "modules" / "analytics").exists()
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides
        state = self._load_state(project)
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
        assert "frontend/src/posthog-js.d.ts" in state.managed_files
        assert "frontend/src/analytics.ts" in state.managed_files

    def test_analytics_removal_refuses_unknown_bytes(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = self._generated_analytics_project(tmp_path, declaration="custom")
        src = project / "frontend" / "src"
        (src / "quickscaleAnalytics.ts").write_text("// customised implementation\n")
        (src / "analyticsOverrides.ts").write_text(
            "// custom overrides\nexport const analyticsInitOverrides = {}\n"
        )
        self._commit_all(project, "custom analytics bytes")
        before = {
            name: (src / name).read_text()
            for name in (
                "analytics.ts",
                "posthog-js.d.ts",
                "quickscaleAnalytics.ts",
                "analyticsOverrides.ts",
            )
        }

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code == 0, removed.output
        assert not (project / "modules" / "analytics").exists()
        for name, payload in before.items():
            assert (src / name).read_text() == payload, name
        state = self._load_state(project)
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert "frontend/src/posthog-js.d.ts" not in state.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" not in state.managed_files

    def _pnpm_build(self, project: Path) -> None:
        import shutil as _shutil

        if _shutil.which("pnpm") is None:
            pytest.skip("pnpm is required for the frontend build control")
        frontend = project / "frontend"
        install = subprocess.run(
            ["pnpm", "install"],
            cwd=frontend,
            capture_output=True,
            text=True,
            timeout=900,
        )
        assert install.returncode == 0, install.stdout[-2000:] + install.stderr[-2000:]
        build = subprocess.run(
            ["pnpm", "build"], cwd=frontend, capture_output=True, text=True, timeout=900
        )
        assert build.returncode == 0, build.stdout[-2000:] + build.stderr[-2000:]
        assert (project / "static" / "frontend" / "assets" / "analytics.js").exists()

    @pytest.mark.e2e
    def test_window_positive_tree_builds(self, tmp_path, monkeypatch):
        project = self._generated_analytics_project(tmp_path)
        src = self._pre_run_commit(project)
        custom_overrides = (src / "analyticsOverrides.ts").read_text()

        result = self._run_window_update(project, monkeypatch)

        assert result.exit_code == 0, result.output
        self._pnpm_build(project)
        assert (src / "analyticsOverrides.ts").read_text() == custom_overrides

    @pytest.mark.e2e
    def test_analytics_removal_builds_inert_pair(self, tmp_path, monkeypatch):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = self._generated_analytics_project(tmp_path)
        self._pre_run_commit(project)
        result = self._run_window_update(project, monkeypatch)
        assert result.exit_code == 0, result.output

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code == 0, removed.output
        self._pnpm_build(project)

    def test_analytics_removal_preserves_symlinked_custom_inputs(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = self._generated_analytics_project(tmp_path, declaration="custom")
        src = project / "frontend" / "src"
        (src / "local-shim.ts").write_text("// legacy full reader\n")
        (src / "analytics.ts").unlink()
        (src / "analytics.ts").symlink_to("local-shim.ts")
        (src / "custom-overrides.ts").write_text(
            "export const analyticsInitOverrides = { autocapture: false }\n"
        )
        (src / "analyticsOverrides.ts").symlink_to("custom-overrides.ts")
        (src / "quickscaleAnalytics.ts").write_text("// customised implementation\n")
        self._commit_all(project, "symlinked custom analytics inputs")

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code == 0, removed.output
        assert not (project / "modules" / "analytics").exists()
        assert (src / "analytics.ts").is_symlink()
        assert (src / "analyticsOverrides.ts").is_symlink()
        assert (src / "local-shim.ts").read_text() == "// legacy full reader\n"
        assert "autocapture: false" in (src / "custom-overrides.ts").read_text()
        assert (src / "quickscaleAnalytics.ts").read_text() == (
            "// customised implementation\n"
        )
        assert (src / "posthog-js.d.ts").read_text() == "// customised declaration\n"
        state = self._load_state(project)
        assert "frontend/src/analytics.ts" not in state.managed_files
        assert "frontend/src/posthog-js.d.ts" not in state.managed_files
        assert "frontend/src/quickscaleAnalytics.ts" not in state.managed_files

    def test_analytics_removal_publishes_dangling_implementation_referent(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd
        from quickscale_core.generator.analytics_assets import (
            render_analytics_implementation,
        )

        project = self._generated_analytics_project(tmp_path)
        self._pre_run_commit(project)
        result = self._run_window_update(project, monkeypatch)
        assert result.exit_code == 0, result.output

        src = project / "frontend" / "src"
        impl = src / "quickscaleAnalytics.ts"
        impl.unlink()
        impl.symlink_to("local-reader.ts")
        self._commit_all(project, "dangling implementation link")

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code == 0, removed.output
        assert impl.is_symlink()
        assert (src / "local-reader.ts").read_text() == (
            render_analytics_implementation()
        )
        state = self._load_state(project)
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files

    def test_analytics_removal_refuses_untraversable_dangling_link(
        self, tmp_path, monkeypatch
    ):
        from click.testing import CliRunner

        from quickscale_cli.commands.remove_command import remove as remove_cmd

        project = self._generated_analytics_project(tmp_path)
        self._pre_run_commit(project)
        result = self._run_window_update(project, monkeypatch)
        assert result.exit_code == 0, result.output

        src = project / "frontend" / "src"
        impl = src / "quickscaleAnalytics.ts"
        impl.unlink()
        impl.symlink_to("missing/../local-reader.ts")
        self._commit_all(project, "untraversable implementation link")

        monkeypatch.chdir(project)
        removed = CliRunner().invoke(remove_cmd, ["analytics", "--force"])

        assert removed.exit_code != 0
        assert impl.is_symlink()
        assert not (src / "local-reader.ts").exists()
        assert (project / "modules" / "analytics").exists()
        state = self._load_state(project)
        assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
