"""Apply wires the persisted applied module set, not the desired configuration.

Regression coverage for the ``--no-modules`` boundary: a module present only in
``quickscale.yml`` is not embedded, so it must stay out of managed wiring while
the modules recorded in ``.quickscale/state.yml`` still regenerate.
"""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import Mock, patch

import click
from click.testing import CliRunner
import pytest

from quickscale_cli.commands._context import (
    _prepare_apply_context,
    _regenerate_managed_wiring_for_apply,
)
from quickscale_cli.commands._steps import _run_managed_artifact_steps
from quickscale_cli.commands._steps_docker import (
    _run_docker_startup_step,
    _run_migration_step,
)
from quickscale_cli.commands.apply_command import apply
from quickscale_core.generator import ProjectGenerator
from quickscale_core.schema.config_schema import validate_config
from quickscale_core.schema.delta import compute_delta
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)


_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _stub_post_generation_steps():
    """Keep the CLI regression on apply orchestration, not Poetry tooling."""
    with patch(
        "quickscale_cli.commands._runtime._run_post_generation_steps",
        return_value=True,
    ):
        yield


def _generate_project(tmp_path: Path, name: str = "myapp") -> Path:
    project = tmp_path / name
    ProjectGenerator(theme="showcase_react").generate(name, project)
    return project


def _embed_manifest(project: Path, module: str) -> None:
    """Copy a real manifest into the project's embedded module directory."""
    module_dir = project / "modules" / module
    module_dir.mkdir(parents=True)
    source = _REPO_ROOT / "quickscale_modules" / module / "module.yml"
    (module_dir / "module.yml").write_text(source.read_text())


def _write_unrecorded_module(project: Path, case: str) -> None:
    """Create an embedded module tree whose applied-state record is missing."""
    module_dir = project / "modules" / "notifications"
    module_dir.mkdir(parents=True)
    manifest = _REPO_ROOT / "quickscale_modules" / "notifications" / "module.yml"
    if case in (
        "manifest_and_package",
        "manifest_and_source",
        "manifest_and_nested_source",
        "manifest_only",
    ):
        (module_dir / "module.yml").write_text(manifest.read_text())
    if case in ("manifest_and_package", "package_only"):
        (module_dir / "pyproject.toml").write_text(
            '[project]\nname = "quickscale-module-notifications"\n'
        )
    if case == "manifest_and_source":
        source = module_dir / "src" / "quickscale_modules_notifications"
        source.mkdir(parents=True)
        (source / "__init__.py").write_text("")
    if case == "manifest_and_nested_source":
        source = (
            module_dir
            / "quickscale_modules"
            / "notifications"
            / "src"
            / "quickscale_modules_notifications"
        )
        source.mkdir(parents=True)
        (source / "__init__.py").write_text("")
    if case == "scaffold_only":
        (module_dir / "__init__.py").write_text("")


def _mock_config(package: str, modules: dict[str, dict]) -> Mock:
    config = Mock()
    config.project.package = package
    config.modules = {
        name: Mock(options=dict(options)) for name, options in modules.items()
    }
    return config


def _managed_settings(project: Path, package: str = "myapp") -> str:
    return (project / package / "settings" / "modules.py").read_text()


def test_wiring_uses_the_effective_set_not_the_desired_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An applied-only selection must not acquire a desired-only module.

    The source checkout can resolve adapters for modules that are not embedded,
    which is exactly how the old desired-set wiring masked this defect.
    """
    from quickscale_core.contracts import module_discovery as _module_discovery

    monkeypatch.setattr(
        _module_discovery, "_modules_base_path", _REPO_ROOT / "quickscale_modules"
    )

    project = _generate_project(tmp_path)
    ctx = Mock()
    ctx.output_path = project
    ctx.existing_state = None
    ctx.delta = Mock()
    ctx.qs_config = _mock_config(
        "myapp",
        {"notifications": {}, "crm": {}, "orgs": {}, "auth": {}},
    )

    assert (
        _regenerate_managed_wiring_for_apply(ctx, effective_modules=["notifications"])
        is True
    )

    settings = _managed_settings(project)
    assert "quickscale_modules_notifications" in settings
    assert "quickscale_modules_crm" not in settings
    assert "quickscale_modules_orgs" not in settings


def test_step_three_wires_the_post_embed_applied_set(tmp_path: Path) -> None:
    """Step 3 must pass the applied set recorded by the post-embed snapshot."""
    ctx = Mock()
    ctx.output_path = tmp_path / "myapp"
    ctx.qs_config = _mock_config("myapp", {"notifications": {}, "crm": {}})
    post_embed_state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="myapp",
            package="myapp",
            theme="showcase_react",
        ),
        modules={"notifications": ModuleState(name="notifications")},
    )

    with patch(
        "quickscale_cli.commands._context._regenerate_managed_wiring_for_apply",
        return_value=True,
    ) as regenerate:
        _run_managed_artifact_steps(
            ctx,
            post_embed_state=post_embed_state,
            checkpoint_tree_id="a" * 40,
            should_run=lambda step_id: step_id == "managed module wiring generation",
            checkpoint_step=Mock(),
        )

    regenerate.assert_called_once_with(ctx, ["notifications"])


def test_apply_stages_gate_and_checkpoint_by_step_name() -> None:
    """Every apply command source gates and checkpoints by step name.

    A literal integer order gate or registry subscript in ``commands/`` would
    silently reintroduce positional dispatch that a registry reorder could
    break, so the guard rejects the literal-integer spellings it detects,
    signed ones included.
    """
    commands_dir = _REPO_ROOT / "quickscale_cli/src/quickscale_cli/commands"
    offenders: list[str] = []
    for path in sorted(commands_dir.glob("*.py")):
        text = path.read_text()
        for pattern in (r"should_run\(\s*-?\d", r"APPLY_STEPS\[\s*-?\d+\s*\]"):
            for match in re.finditer(pattern, text):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{path.name}:{line}")
    assert offenders == []


def test_docker_startup_step_gates_and_checkpoints_by_step_name(
    tmp_path: Path,
) -> None:
    """The startup adapter asks for its named step and checkpoints it by name."""
    seen: list[str] = []

    def should_run(step_id: str) -> bool:
        seen.append(step_id)
        return True

    checkpoint = Mock()
    result, _preflight = _run_docker_startup_step(
        Mock(output_path=tmp_path / "myapp"),
        post_embed_state=None,
        checkpoint_tree_id="a" * 40,
        should_auto_start_docker=False,
        verbose_docker=False,
        should_run=should_run,
        checkpoint_step=checkpoint,
    )

    assert seen == ["docker startup"]
    assert result is None
    checkpoint.assert_called_once()
    assert checkpoint.call_args.args[0].step_id == "docker startup"


def test_docker_tail_steps_skip_without_checkpoint_when_gate_closed(
    tmp_path: Path,
) -> None:
    """A closed named gate skips startup and migration with no checkpoint."""

    def should_run(step_id: str) -> bool:
        return False

    checkpoint = Mock()
    ctx = Mock(output_path=tmp_path / "myapp")
    result, _preflight = _run_docker_startup_step(
        ctx,
        post_embed_state=None,
        checkpoint_tree_id="a" * 40,
        should_auto_start_docker=True,
        verbose_docker=False,
        should_run=should_run,
        checkpoint_step=checkpoint,
    )
    assert result is None

    with patch(
        "quickscale_cli.commands._runtime._run_local_migrations",
        return_value=True,
    ) as local_migrations:
        _run_migration_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="a" * 40,
            should_auto_start_docker=False,
            docker_started=None,
            should_run_local_migrations=True,
            should_run=should_run,
            checkpoint_step=checkpoint,
        )
    local_migrations.assert_not_called()
    checkpoint.assert_not_called()


def test_migration_step_native_path_checkpoints_by_step_name(
    tmp_path: Path,
) -> None:
    """The native migration path runs locally and checkpoints by step name."""
    seen: list[str] = []

    def should_run(step_id: str) -> bool:
        seen.append(step_id)
        return True

    checkpoint = Mock()
    ctx = Mock(output_path=tmp_path / "myapp")
    with patch(
        "quickscale_cli.commands._runtime._run_local_migrations",
        return_value=True,
    ) as local_migrations:
        _run_migration_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="a" * 40,
            should_auto_start_docker=False,
            docker_started=None,
            should_run_local_migrations=True,
            should_run=should_run,
            checkpoint_step=checkpoint,
        )

    assert seen == ["database migrations"]
    local_migrations.assert_called_once_with(tmp_path / "myapp")
    checkpoint.assert_called_once()
    assert checkpoint.call_args.args[0].step_id == "database migrations"


def test_migration_step_native_failure_aborts_without_checkpoint(
    tmp_path: Path,
) -> None:
    """A failed native migration aborts instead of checkpointing the step."""
    checkpoint = Mock()
    ctx = Mock(output_path=tmp_path / "myapp")
    with (
        patch(
            "quickscale_cli.commands._runtime._run_local_migrations",
            return_value=False,
        ),
        patch(
            "quickscale_cli.commands._finalize._abort_after_post_embed_failure",
            side_effect=click.Abort,
        ) as abort,
        pytest.raises(click.Abort),
    ):
        _run_migration_step(
            ctx,
            post_embed_state=None,
            checkpoint_tree_id="a" * 40,
            should_auto_start_docker=False,
            docker_started=None,
            should_run_local_migrations=True,
            should_run=lambda step_id: True,
            checkpoint_step=checkpoint,
        )

    abort.assert_called_once()
    checkpoint.assert_not_called()


def test_fresh_apply_with_no_modules_writes_empty_wiring_and_stays_pending(
    tmp_path: Path,
) -> None:
    """`apply --no-modules` on a fresh project must not wire the skipped module."""
    config_text = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  notifications:\n"
        "docker:\n"
        "  start: false\n"
    )
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text(config_text)

    runner = CliRunner()
    with runner.isolated_filesystem(temp_dir=tmp_path):
        Path("quickscale.yml").write_text(config_text)
        result = runner.invoke(
            apply,
            ["quickscale.yml", "--no-modules", "--no-docker"],
            input="y\ny\n",
        )

        assert result.exit_code == 0, result.output

        project = Path("myapp")
        assert "quickscale_modules_notifications" not in _managed_settings(project)

        state = StateManager(project).load()
        assert state is not None
        assert state.modules == {}

        pending = compute_delta(validate_config(config_text), state, {})
        assert pending.modules_to_add == ["notifications"]


def test_legacy_read_through_supplies_the_applied_set_not_desired(
    tmp_path: Path,
) -> None:
    """The verified legacy-state path supplies applied modules, not desired ones."""
    project = _generate_project(tmp_path)
    _embed_manifest(project, "notifications")
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  notifications:\n"
        "  crm:\n"
        "docker:\n"
        "  start: false\n"
    )
    quickscale_dir = project / ".quickscale"
    quickscale_dir.mkdir()
    # state.yml without consolidated tracking: the verified legacy read-through
    # supplies the module-tracking metadata from config.yml.
    (quickscale_dir / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        '  created_at: "2025-01-01T00:00:00"\n'
        '  last_applied: "2025-01-01T00:00:00"\n'
        "modules:\n"
        "  notifications:\n"
        '    version: "0.86.0"\n'
    )
    (quickscale_dir / "config.yml").write_text(
        "default_remote: https://github.com/Experto-AI/quickscale.git\n"
        "modules:\n"
        "  notifications:\n"
        '    installed_version: "0.86.0"\n'
        "    prefix: modules/notifications\n"
        "    branch: splits/notifications-module\n"
        "    installed_at: '2025-01-01'\n"
    )

    ctx = _prepare_apply_context(config_path)

    assert ctx.existing_state is not None
    assert sorted(ctx.existing_state.modules) == ["notifications"]
    assert "crm" in ctx.delta.modules_to_add

    assert (
        _regenerate_managed_wiring_for_apply(
            ctx, effective_modules=sorted(ctx.existing_state.modules)
        )
        is True
    )
    settings = _managed_settings(project)
    assert "quickscale_modules_notifications" in settings
    assert "quickscale_modules_crm" not in settings


@pytest.mark.parametrize(
    "case",
    [
        "manifest_and_package",
        "package_only",
        "manifest_and_source",
        "manifest_and_nested_source",
        "manifest_only",
        "scaffold_only",
    ],
)
def test_unrecorded_embedded_module_refuses_before_rewriting_wiring(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    case: str,
) -> None:
    """An embedded module missing from the applied set must not lose its wiring."""
    project = _generate_project(tmp_path)
    _write_unrecorded_module(project, case)
    settings_path = project / "myapp" / "settings" / "modules.py"
    settings_path.write_bytes(b"# existing settings wiring\r\n")
    urls_path = project / "myapp" / "urls_modules.py"
    urls_path.write_bytes(b"# existing url wiring\n")

    ctx = Mock()
    ctx.output_path = project
    ctx.existing_state = None
    ctx.delta = Mock()
    ctx.qs_config = _mock_config("myapp", {})

    assert _regenerate_managed_wiring_for_apply(ctx, effective_modules=[]) is False

    assert settings_path.read_bytes() == b"# existing settings wiring\r\n"
    assert urls_path.read_bytes() == b"# existing url wiring\n"
    error_output = capsys.readouterr().err
    assert "does not record embedded module(s): notifications" in error_output


def test_fresh_no_modules_publication_omits_desired_module_surfaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fresh `--no-modules` publication excludes the pending module's surfaces."""
    from quickscale_cli.commands._generation import _prepare_apply_project

    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  notifications:\n"
        "docker:\n"
        "  start: false\n"
    )
    ctx = _prepare_apply_context(config_path)
    assert ctx.existing_state is None

    assert _prepare_apply_project(ctx, force=False, no_modules=True) is True

    project = tmp_path / "myapp"
    sources = (project / "frontend" / "src" / "quickscaleSources.css").read_text()
    assert "modules/notifications" not in sources
    ci_env = (project / ".github" / "quickscale-ci-env").read_text()
    assert "QS_NOTIFICATIONS" not in ci_env
    compose = (project / "docker-compose.yml").read_text()
    assert "notifications module environment" not in compose


@pytest.mark.parametrize(
    "case",
    ["package_only", "manifest_only", "manifest_and_nested_source", "scaffold_only"],
)
def test_cli_refuses_to_rewrite_wiring_for_an_unrecorded_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    """The public apply path refuses instead of erasing an unrecorded module's wiring."""
    monkeypatch.chdir(tmp_path)
    config_path = tmp_path / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    project = tmp_path / "myapp"
    (project / "myapp" / "settings").mkdir(parents=True)
    settings_path = project / "myapp" / "settings" / "modules.py"
    settings_path.write_bytes(b"# existing settings wiring\r\n")
    urls_path = project / "myapp" / "urls_modules.py"
    urls_path.write_bytes(b"# existing url wiring\n")
    quickscale_dir = project / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        '  created_at: "2025-01-01T00:00:00"\n'
        '  last_applied: "2025-01-01T00:00:00"\n'
        "modules: {}\n"
        "managed_files: {}\n"
    )
    _write_unrecorded_module(project, case)

    runner = CliRunner()
    result = runner.invoke(
        apply,
        [
            "quickscale.yml",
            "--no-modules",
            "--no-docker",
            "--confirm-contract-adoption",
        ],
        input="y\ny\n",
    )

    assert result.exit_code != 0, result.output
    assert "does not record embedded module(s): notifications" in result.output
    assert settings_path.read_bytes() == b"# existing settings wiring\r\n"
    assert urls_path.read_bytes() == b"# existing url wiring\n"


def test_force_refuses_to_replace_a_project_without_applied_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A forced replacement cannot move embedded evidence before the guard sees it."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )
    project = tmp_path / "myapp"
    (project / "myapp" / "settings").mkdir(parents=True)
    settings_path = project / "myapp" / "settings" / "modules.py"
    settings_path.write_bytes(b"# existing settings wiring\r\n")
    urls_path = project / "myapp" / "urls_modules.py"
    urls_path.write_bytes(b"# existing url wiring\n")
    module_dir = project / "modules" / "notifications"
    module_dir.mkdir(parents=True)
    (module_dir / "module.yml").write_text(
        (_REPO_ROOT / "quickscale_modules" / "notifications" / "module.yml").read_text()
    )

    runner = CliRunner()
    result = runner.invoke(
        apply,
        [
            "quickscale.yml",
            "--no-modules",
            "--no-docker",
            "--force",
            "--confirm-contract-adoption",
        ],
        input="y\ny\n",
    )

    assert result.exit_code != 0, result.output
    assert "embedded module directories (notifications)" in result.output
    assert settings_path.read_bytes() == b"# existing settings wiring\r\n"
    assert urls_path.read_bytes() == b"# existing url wiring\n"
    assert module_dir.is_dir()


def test_cli_no_modules_publication_excludes_module_surfaces_before_step_three(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The CLI handoff must generate a fresh project for the empty effective set."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  notifications:\n"
        "docker:\n"
        "  start: false\n"
    )

    runner = CliRunner()
    with patch(
        "quickscale_cli.commands._steps._run_managed_artifact_steps",
        side_effect=RuntimeError("stop after publication"),
    ):
        result = runner.invoke(
            apply,
            ["quickscale.yml", "--no-modules", "--no-docker"],
            input="y\ny\n",
        )

    assert result.exit_code != 0
    project = tmp_path / "myapp"
    sources = (project / "frontend" / "src" / "quickscaleSources.css").read_text()
    assert "modules/notifications" not in sources
    ci_env = (project / ".github" / "quickscale-ci-env").read_text()
    assert "QS_NOTIFICATIONS" not in ci_env
    compose = (project / "docker-compose.yml").read_text()
    assert "notifications module environment" not in compose


def test_applied_module_without_a_directory_refuses_before_wiring(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An inconsistent applied set is refused instead of treated as desired."""
    project = tmp_path / "myapp"
    project.mkdir()
    config_path = project / "quickscale.yml"
    config_path.write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  notifications:\n"
        "docker:\n"
        "  start: false\n"
    )
    quickscale_dir = project / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        '  created_at: "2025-01-01T00:00:00"\n'
        '  last_applied: "2025-01-01T00:00:00"\n'
        "modules:\n"
        "  notifications:\n"
        '    version: "0.86.0"\n'
    )

    with pytest.raises(click.Abort):
        _prepare_apply_context(config_path)

    error_output = capsys.readouterr().err
    assert "Installed module manifest error" in error_output
    assert "notifications" in error_output
    assert "module.yml" in error_output
