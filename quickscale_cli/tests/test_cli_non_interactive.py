"""Tests for the shared non-interactive CLI contract (SA335).

The contract has three parts: one shared ``--yes``/``--non-interactive``
option, one confirmation/valuation helper that returns declared defaults, and
one cancellation exit path.  These tests run the automated commands with stdin
closed and with every prompt patched to fail, so a prompt that is not routed
through the shared helper cannot silently enter an unattended run.
"""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands._interaction import (
    EXIT_ABORTED,
    EXIT_SUCCESS,
    EXIT_USAGE,
    confirm,
    confirm_or_cancel,
    exit_success,
    prompt_value,
)
from quickscale_cli.commands._module_update import _UpdateOutcome, update
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands.plan_command import plan
from quickscale_cli.commands.remove_command import remove

_COMMANDS_DIR = (
    Path(__file__).resolve().parents[1] / "src" / "quickscale_cli" / "commands"
)

#: Files that own prompts for the four automated commands.  A prompt in one of
#: these modules must go through ``_interaction`` so ``--yes`` can skip it.
_PROMPT_OWNING_MODULES = (
    "apply_command.py",
    "apply_support.py",
    "_context.py",
    "_steps.py",
    "_finalize.py",
    "_runtime.py",
    "_module_update.py",
    "_module_shared.py",
    "remove_command.py",
    "plan_command.py",
    "plan_selection.py",
    "_plan_new_project.py",
    "_plan_add.py",
    "_plan_reconfigure.py",
    "_plan_shared.py",
)


def _fail_if_prompted(*args: object, **kwargs: object) -> None:
    del args, kwargs
    raise AssertionError("non-interactive mode reached an interactive prompt")


@pytest.fixture(autouse=True)
def _stub_post_generation_steps():
    """Keep the apply smoke test focused on prompt routing, not Poetry."""
    with patch(
        "quickscale_cli.commands._runtime._run_post_generation_steps",
        return_value=True,
    ):
        yield


def test_confirm_returns_the_declared_default_without_reading_stdin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(click, "confirm", _fail_if_prompted)

    assert confirm("Proceed?", default=True, non_interactive=True) is True
    assert confirm("Proceed?", default=False, non_interactive=True) is False


def test_prompt_value_returns_the_declared_default_without_reading_stdin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(click, "prompt", _fail_if_prompted)

    assert prompt_value("Name", default="myapp", non_interactive=True) == "myapp"
    assert (
        prompt_value("Modules", default="", non_interactive=True, show_default=False)
        == ""
    )


def test_confirm_or_cancel_uses_the_shared_cancellation_exit(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: False)

    with pytest.raises(click.Abort):
        confirm_or_cancel("Proceed?", default=False)

    assert "Cancelled" in capsys.readouterr().out


def test_plan_yes_uses_declared_defaults_without_prompting(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", _fail_if_prompted)
    monkeypatch.setattr(click, "prompt", _fail_if_prompted)

    with cli_runner.isolated_filesystem():
        result = cli_runner.invoke(plan, ["probeapp", "--yes"], catch_exceptions=False)
        content = Path("probeapp/quickscale.yml").read_text()

    assert result.exit_code == EXIT_SUCCESS
    assert "theme: showcase_react" in content
    assert "start: true" in content
    assert "build: true" in content
    assert "create_superuser: false" in content
    assert "modules:" not in content


def test_apply_yes_runs_with_stdin_closed_and_no_prompts(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", _fail_if_prompted)
    monkeypatch.setattr(click, "prompt", _fail_if_prompted)

    with cli_runner.isolated_filesystem():
        Path("quickscale.yml").write_text(
            'version: "1"\n'
            "project:\n"
            "  slug: testapp\n"
            "  package: testapp\n"
            "docker:\n"
            "  start: false\n"
        )
        result = cli_runner.invoke(
            apply,
            ["quickscale.yml", "--no-modules", "--no-docker", "--yes"],
            catch_exceptions=False,
        )

        assert result.exit_code == EXIT_SUCCESS
        assert Path("testapp/manage.py").is_file()


def test_update_yes_runs_with_stdin_closed_and_no_prompts(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", _fail_if_prompted)
    monkeypatch.setattr(click, "prompt", _fail_if_prompted)
    state = SimpleNamespace(
        modules={"auth": SimpleNamespace(version="0.90.0")},
        project=SimpleNamespace(package="testapp"),
    )

    with (
        patch("quickscale_cli.commands._module_shared._validate_update_environment"),
        patch(
            "quickscale_cli.commands._module_update._load_update_state",
            return_value=state,
        ),
        patch("quickscale_cli.commands._module_update._validate_update_preconditions"),
        patch(
            "quickscale_cli.commands._module_update._run_update_under_lock",
            return_value=_UpdateOutcome([], ["auth"], False, False),
        ) as run_update,
    ):
        result = cli_runner.invoke(update, ["--yes"], catch_exceptions=False)

    assert result.exit_code == EXIT_SUCCESS
    run_update.assert_called_once()


def test_plan_missing_slug_is_a_usage_error(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(plan, ["--yes"])

    assert result.exit_code == EXIT_USAGE
    assert "PROJECT_SLUG is required" in result.output


def test_plan_invalid_slug_is_a_usage_error(cli_runner: CliRunner) -> None:
    result = cli_runner.invoke(plan, ["123invalid", "--yes"])

    assert result.exit_code == EXIT_USAGE
    assert "not a valid project slug" in result.output


@pytest.mark.parametrize(
    ("package", "message"),
    [
        ("", "Package name cannot be empty"),
        ("1bad", "must be a valid Python identifier"),
        ("class", "Python keyword"),
        ("BadName", "must start with a lowercase letter"),
    ],
)
def test_plan_invalid_explicit_package_is_a_usage_error(
    cli_runner: CliRunner, package: str, message: str
) -> None:
    result = cli_runner.invoke(plan, ["myapp", "--package", package, "--yes"])

    assert result.exit_code == EXIT_USAGE
    assert message in result.output


def test_apply_second_run_reports_noop_as_success(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", _fail_if_prompted)
    monkeypatch.setattr(click, "prompt", _fail_if_prompted)
    config = (
        'version: "1"\n'
        "project:\n"
        "  slug: testapp\n"
        "  package: testapp\n"
        "  theme: showcase_react\n"
        "docker:\n"
        "  start: false\n"
    )

    with cli_runner.isolated_filesystem():
        Path("quickscale.yml").write_text(config)
        first = cli_runner.invoke(
            apply,
            ["quickscale.yml", "--no-modules", "--no-docker", "--yes"],
            catch_exceptions=False,
        )
        Path("testapp/quickscale.yml").write_text(config)
        second = cli_runner.invoke(
            apply,
            ["testapp/quickscale.yml", "--no-modules", "--no-docker", "--yes"],
            catch_exceptions=False,
        )

    assert first.exit_code == EXIT_SUCCESS
    assert second.exit_code == EXIT_SUCCESS
    assert "Nothing to do" in second.output


def test_update_cancel_is_not_reported_as_success(
    cli_runner: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(click, "confirm", lambda *args, **kwargs: False)
    state = SimpleNamespace(
        modules={"auth": SimpleNamespace(version="0.90.0")},
        project=SimpleNamespace(package="testapp"),
    )

    with (
        patch("quickscale_cli.commands._module_shared._validate_update_environment"),
        patch(
            "quickscale_cli.commands._module_update._load_update_state",
            return_value=state,
        ),
        patch("quickscale_cli.commands._module_update._validate_update_preconditions"),
        patch(
            "quickscale_cli.commands._module_update._run_update_under_lock"
        ) as run_update,
    ):
        result = cli_runner.invoke(update)

    assert result.exit_code == EXIT_ABORTED
    run_update.assert_not_called()


def test_automated_command_modules_route_prompts_through_the_shared_helper() -> None:
    """A new direct prompt in an automated command is a test failure."""
    offenders: list[str] = []
    for module_name in _PROMPT_OWNING_MODULES:
        source_path = _COMMANDS_DIR / module_name
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            if isinstance(function, ast.Name) and function.id == "input":
                offenders.append(f"{module_name}:{node.lineno} (input)")
                continue
            if not isinstance(function, ast.Attribute):
                continue
            if function.attr not in {"confirm", "prompt"}:
                continue
            value = function.value
            if isinstance(value, ast.Name) and value.id == "click":
                offenders.append(f"{module_name}:{node.lineno}")

    assert not offenders, (
        "route these prompts through quickscale_cli.commands._interaction so "
        f"--yes can skip them: {offenders}"
    )


def test_exit_success_uses_the_success_code() -> None:
    with pytest.raises(click.exceptions.Exit) as excinfo:
        exit_success()

    assert excinfo.value.exit_code == EXIT_SUCCESS


def test_exit_code_contract_is_stable() -> None:
    assert EXIT_SUCCESS == 0
    assert EXIT_ABORTED == 1
    assert EXIT_USAGE == 2


def test_every_automated_command_exposes_the_shared_option(
    cli_runner: CliRunner,
) -> None:
    for command in (plan, apply, update, remove):
        result = cli_runner.invoke(command, ["--help"])

        assert result.exit_code == EXIT_SUCCESS
        assert "--yes" in result.output
        assert "--non-interactive" in result.output
