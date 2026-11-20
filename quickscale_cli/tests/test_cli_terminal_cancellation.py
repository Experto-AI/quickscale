"""Contract tests for terminal CLI cancellation (SA350 a).

Every terminal operator decline of a proceed gate leaves the process with the
shared aborted exit code (1).  Completed idempotent no-ops stay 0 and usage
errors stay 2.  Command discovery cannot tell an optional choice from a
terminal cancellation, so every prompt call site in the command package carries
one reviewed semantic case here; a new prompt must be classified before it can
land.

The six reviewed workflows are ``plan``, ``apply``, ``update``, ``remove``,
``push`` and ``deploy railway``.  Each has one behavioural decline case, and
the remaining reviewed sites are classified as optional choices or
non-terminal actions so a future prompt cannot silently reuse their shape.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

import quickscale_cli.commands._module_update as _module_update
import quickscale_cli.commands._plan_new_project as _plan_new_project
import quickscale_cli.commands.plan_selection as _plan_selection
import quickscale_cli.commands.remove_command as _remove_command
from quickscale_cli.commands._module_push import push
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands.deployment_commands import railway
from quickscale_cli.commands.interaction import EXIT_ABORTED
from quickscale_cli.commands.plan_command import plan
from quickscale_cli.commands.remove_command import remove

_COMMANDS_DIR = (
    Path(__file__).resolve().parents[1] / "src" / "quickscale_cli" / "commands"
)

_WORKFLOWS = ("plan", "apply", "update", "remove", "push", "deploy railway")


@dataclass(frozen=True)
class ReviewedPrompt:
    """One prompt call site and its reviewed terminal/optional meaning."""

    workflow: str
    file: str
    function: str
    prompt: str
    occurrence: int
    kind: str
    reason: str
    case: str = ""


_TERMINAL = "terminal"
_OPTIONAL = "optional"
_ACTION = "action"

_REVIEWED_PROMPTS = (
    # -- plan -------------------------------------------------------------
    ReviewedPrompt(
        "plan",
        "_plan_new_project.py",
        "_configure_docker",
        "'  Start Docker services after apply?'",
        1,
        _OPTIONAL,
        "A Docker start preference; declining keeps planning and writes start: false.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_new_project.py",
        "_configure_docker",
        "'  Build Docker images?'",
        1,
        _OPTIONAL,
        "A Docker build preference; declining keeps planning and writes build: false.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_new_project.py",
        "_configure_docker",
        "'  Create Django superuser on first startup?'",
        1,
        _OPTIONAL,
        "An optional first-start step; declining keeps planning without it.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_new_project.py",
        "_check_output_path_exists",
        "'Overwrite?'",
        1,
        _TERMINAL,
        "Declining the overwrite cancels the plan write.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_new_project.py",
        "_preview_and_save_new_config",
        "'\\n💾 Save configuration?'",
        1,
        _TERMINAL,
        "Declining the save gate cancels the plan command.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_add.py",
        "_preview_and_save_added_config",
        "'\\n💾 Save updated configuration?'",
        1,
        _TERMINAL,
        "Declining the save gate cancels the add-modules plan command.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_reconfigure.py",
        "_handle_reconfigure",
        "'\\n   Add more modules?'",
        1,
        _OPTIONAL,
        "Declining keeps the existing module set and continues reconfiguration.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_reconfigure.py",
        "_handle_reconfigure",
        "'\\n💾 Save configuration?'",
        1,
        _TERMINAL,
        "Declining the save gate cancels the reconfigure command.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "_plan_shared.py",
        "_configure_selected_modules",
        "'Reconfigure  module options?'",
        1,
        _OPTIONAL,
        "Declining keeps stored module options and continues planning.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "plan",
        "module_config.py",
        "_prompt_for_manifest_option",
        "<Name>",
        1,
        _OPTIONAL,
        "A manifest option value prompt; it does not decide whether planning continues.",
        "test_plan_terminal_decline_exits_aborted",
    ),
    # -- apply ------------------------------------------------------------
    ReviewedPrompt(
        "apply",
        "apply_support.py",
        "_confirm_apply",
        "'\\n🐳 Show Docker build output? (useful for debugging build issues)'",
        1,
        _OPTIONAL,
        "A display preference; declining still proceeds with apply.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "apply",
        "apply_support.py",
        "_confirm_apply",
        "'\\n❓ Proceed with apply?'",
        1,
        _TERMINAL,
        "Declining the apply gate cancels before generation or remote effects.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "apply",
        "_delta_gate.py",
        "_handle_delta_and_existing_state",
        "'Continue anyway?'",
        1,
        _TERMINAL,
        "Declining the unsupported theme change cancels the apply.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "apply",
        "_finalize.py",
        "_confirm_destructive_remote_phase",
        "'Proceed with destructive/remote operations?'",
        1,
        _TERMINAL,
        "Declining the destructive/remote gate cancels the remaining apply phases.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "apply",
        "_module_shared.py",
        "_check_auth_module_migrations",
        "'Continue?'",
        1,
        _TERMINAL,
        "Declining stops the auth embed; the failed embed aborts apply.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "apply",
        "_runtime.py",
        "_preflight_stale_docker_volumes",
        "'Remove these volumes and start from a clean database?'",
        1,
        _TERMINAL,
        "Declining stops Docker startup through the post-embed failure abort.",
        "test_apply_terminal_decline_exits_aborted",
    ),
    # -- update -----------------------------------------------------------
    ReviewedPrompt(
        "update",
        "_module_update_flow.py",
        "update",
        "'\\n❓ Continue with update?'",
        1,
        _TERMINAL,
        "Declining a pending-update resume cancels the update.",
        "test_update_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "update",
        "_module_update_flow.py",
        "update",
        "'\\n❓ Continue with update?'",
        2,
        _TERMINAL,
        "Declining the update gate cancels before any pull.",
        "test_update_terminal_decline_exits_aborted",
    ),
    # -- remove -----------------------------------------------------------
    ReviewedPrompt(
        "remove",
        "remove_command.py",
        "remove",
        "\"\\n❓ Remove module ''?\"",
        1,
        _TERMINAL,
        "Declining the removal confirmation cancels before the advisory lock.",
        "test_remove_terminal_decline_exits_aborted",
    ),
    # -- push -------------------------------------------------------------
    ReviewedPrompt(
        "push",
        "_module_push.py",
        "push",
        "'\\n❓ Continue with push?'",
        1,
        _TERMINAL,
        "Declining the push confirmation cancels before any subtree push.",
        "test_push_terminal_decline_exits_aborted",
    ),
    # -- deploy railway ---------------------------------------------------
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_uncommitted_changes_step",
        "'Continue anyway?'",
        1,
        _TERMINAL,
        "Declining the dirty-tree preflight cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_verify_dependencies_step",
        "'Continue anyway?'",
        1,
        _TERMINAL,
        "Declining the missing-dependency preflight cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_poetry_lock_step",
        "\"Run 'poetry lock' to fix?\"",
        1,
        _ACTION,
        "Declining the fix selects the manual-lock branch and asks a follow-up.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_poetry_lock_step",
        "'Continue anyway?'",
        1,
        _TERMINAL,
        "Declining after a failed lock refresh cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_poetry_lock_step",
        "'Continue without fixing?'",
        1,
        _TERMINAL,
        "Declining to continue without a lock fix cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_poetry_lock_step",
        "'Continue anyway?'",
        2,
        _TERMINAL,
        "Declining after a missing lock file cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
    ReviewedPrompt(
        "deploy railway",
        "_deploy_steps.py",
        "_check_and_upgrade_railway_cli",
        "'Continue with current version?'",
        1,
        _TERMINAL,
        "Declining to run an outdated Railway CLI cancels the deployment.",
        "test_deploy_railway_terminal_decline_exits_aborted",
    ),
)


def _prompt_literal(node: ast.AST) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return repr(node.value)
    if isinstance(node, ast.JoinedStr):
        return repr(
            "".join(
                value.value
                for value in node.values
                if isinstance(value, ast.Constant) and isinstance(value.value, str)
            )
        )
    return f"<{type(node).__name__}>"


def _discover_prompt_calls() -> list[tuple[str, str, str, int]]:
    """Return every confirm/input call site in the command package."""
    discovered: list[tuple[str, str, str, int]] = []
    for path in sorted(_COMMANDS_DIR.glob("*.py")):
        if path.name == "interaction.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        stack: list[str] = []
        seen: dict[tuple[str, str, str], int] = {}

        class Visitor(ast.NodeVisitor):
            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                stack.append(node.name)
                self.generic_visit(node)
                stack.pop()

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                stack.append(node.name)
                self.generic_visit(node)
                stack.pop()

            def visit_Call(self, node: ast.Call) -> None:
                function = node.func
                is_prompt = (
                    isinstance(function, ast.Attribute)
                    and function.attr in {"confirm", "confirm_or_cancel"}
                ) or (isinstance(function, ast.Name) and function.id == "input")
                if is_prompt:
                    scope = stack[-1] if stack else "<module>"
                    prompt = _prompt_literal(node.args[0]) if node.args else ""
                    key = (path.name, scope, prompt)
                    occurrence = seen.get(key, 0) + 1
                    seen[key] = occurrence
                    discovered.append((path.name, scope, prompt, occurrence))
                self.generic_visit(node)

        Visitor().visit(tree)
    return sorted(discovered)


def _command_paths(
    group: click.Group, prefix: tuple[str, ...] = ()
) -> set[tuple[str, ...]]:
    paths: set[tuple[str, ...]] = set()
    for name, command in group.commands.items():
        path = prefix + (name,)
        paths.add(path)
        if isinstance(command, click.Group):
            paths |= _command_paths(command, path)
    return paths


def test_reviewed_gate_registry_covers_every_prompt_call_site() -> None:
    reviewed = {
        (gate.file, gate.function, gate.prompt, gate.occurrence)
        for gate in _REVIEWED_PROMPTS
    }
    discovered = set(_discover_prompt_calls())

    assert len(reviewed) == len(_REVIEWED_PROMPTS), "duplicate reviewed gate"
    assert discovered == reviewed, (
        "classify every new prompt call site as terminal, optional, or action; "
        f"unreviewed: {sorted(discovered - reviewed)}; "
        f"stale: {sorted(reviewed - discovered)}"
    )
    assert {gate.kind for gate in _REVIEWED_PROMPTS} == {
        _TERMINAL,
        _OPTIONAL,
        _ACTION,
    }


def test_every_workflow_has_a_reviewed_terminal_case() -> None:
    terminal = {gate.workflow for gate in _REVIEWED_PROMPTS if gate.kind == _TERMINAL}
    assert terminal == set(_WORKFLOWS)

    for workflow in _WORKFLOWS:
        cases = {
            gate.case
            for gate in _REVIEWED_PROMPTS
            if gate.workflow == workflow and gate.kind == _TERMINAL
        }
        assert len(cases) == 1, f"{workflow} must name exactly one decline case"

    for gate in _REVIEWED_PROMPTS:
        assert gate.case.startswith("test_"), (
            f"{gate.file}:{gate.function} has no reviewed case"
        )
        assert callable(globals().get(gate.case)), f"{gate.case} does not exist"


def test_reviewed_workflows_are_registered_cli_commands() -> None:
    from quickscale_cli.main import cli

    paths = _command_paths(cli)
    expected = {
        ("plan",),
        ("apply",),
        ("update",),
        ("remove",),
        ("push",),
        ("deploy", "railway"),
    }
    assert expected <= paths


def test_plan_terminal_decline_exits_aborted(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: False)

    with (
        patch.object(_plan_selection, "_select_theme", return_value="showcase_react"),
        patch.object(_plan_selection, "_select_modules", return_value=[]),
        patch.object(
            _plan_new_project,
            "_configure_docker",
            return_value=(False, False, False),
        ),
        cli_runner.isolated_filesystem(),
    ):
        result = cli_runner.invoke(plan, ["probeapp", "--package", "probeapp"])
        assert not Path("probeapp/quickscale.yml").exists()

    assert result.exit_code == EXIT_ABORTED
    assert "Cancelled" in result.output


def test_apply_terminal_decline_exits_aborted(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: False)
    config = (
        'version: "1"\n'
        "project:\n"
        "  slug: testapp\n"
        "  package: testapp\n"
        "docker:\n"
        "  start: false\n"
    )

    with cli_runner.isolated_filesystem():
        Path("quickscale.yml").write_text(config)
        result = cli_runner.invoke(
            apply, ["quickscale.yml", "--no-modules", "--no-docker"]
        )
        assert not Path("testapp/manage.py").exists()

    assert result.exit_code == EXIT_ABORTED
    assert "Cancelled" in result.output


def test_update_terminal_decline_exits_aborted(cli_runner: CliRunner) -> None:
    state = SimpleNamespace(
        modules={"auth": SimpleNamespace(version="0.90.0")},
        project=SimpleNamespace(package="testapp"),
    )

    with (
        patch("quickscale_cli.commands._module_shared._validate_update_environment"),
        patch.object(_module_update, "_load_update_state", return_value=state),
        patch.object(_module_update, "_validate_update_preconditions"),
        patch.object(_module_update, "_run_update_under_lock") as run_update,
        patch("click.confirm", return_value=False),
        cli_runner.isolated_filesystem(),
    ):
        result = cli_runner.invoke(update)

    assert result.exit_code == EXIT_ABORTED
    assert "Update cancelled" in result.output
    run_update.assert_not_called()


def test_remove_terminal_decline_exits_aborted(cli_runner: CliRunner) -> None:
    with (
        patch.object(_remove_command, "validate_theme_preflight"),
        patch.object(
            _remove_command,
            "_build_removal_plan",
            return_value=SimpleNamespace(state=None),
        ),
        patch.object(
            _remove_command,
            "_check_module_exists",
            return_value=(True, True, None),
        ),
        patch.object(_remove_command, "_show_removal_warning"),
        patch("click.confirm", return_value=False),
        cli_runner.isolated_filesystem(),
    ):
        result = cli_runner.invoke(remove, ["auth"])

    assert result.exit_code == EXIT_ABORTED
    assert "Cancelled" in result.output


def test_push_terminal_decline_exits_aborted(cli_runner: CliRunner) -> None:
    state = SimpleNamespace(modules={"auth": SimpleNamespace(prefix="modules/auth")})

    with (
        patch(
            "quickscale_core.utils.git_repo.is_git_repo",
            return_value=True,
        ),
        patch(
            "quickscale_core.project_state_manager.ProjectStateManager.load_state",
            return_value=state,
        ),
        patch("click.confirm", return_value=False),
        patch("quickscale_core.utils.git_subtree.run_git_subtree_push") as run_push,
        cli_runner.isolated_filesystem(),
    ):
        result = cli_runner.invoke(push, ["--module", "auth"])

    assert result.exit_code == EXIT_ABORTED
    assert "Push cancelled" in result.output
    run_push.assert_not_called()


def test_deploy_railway_terminal_decline_exits_aborted(
    cli_runner: CliRunner,
) -> None:
    with (
        patch(
            "quickscale_core.project_state_manager.ProjectStateManager.load_state",
            return_value=None,
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.enforce_shipped_contract_vintage"
        ),
        patch(
            "quickscale_cli.utils._railway_project.check_uncommitted_changes",
            return_value=(True, "M some_file.py"),
        ),
    ):
        with cli_runner.isolated_filesystem():
            result = cli_runner.invoke(
                railway, ["--project-name", "myapp"], input="n\n"
            )

    assert result.exit_code == EXIT_ABORTED
    assert "Deployment cancelled" in result.output
