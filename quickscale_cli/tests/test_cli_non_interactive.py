"""Tests for the shared non-interactive CLI contract (SA335).

The contract has three parts: one shared ``--yes``/``--non-interactive``
option, one confirmation/valuation helper that returns declared defaults, and
one cancellation exit path.  These tests run the automated commands with stdin
closed and with every prompt patched to fail, so a prompt that is not routed
through the shared helper cannot silently enter an unattended run.  They also
discover the four commands' local import trees: a new direct prompt must route
through the shared helper or name a reviewed prompt owner.
"""

from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from quickscale_cli.commands.interaction import (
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
_CLI_SOURCE_ROOT = _COMMANDS_DIR.parents[1]

#: The four commands that promise the shared non-interactive contract.
_AUTOMATED_COMMAND_ROOTS = (
    "quickscale_cli.commands.plan_command",
    "quickscale_cli.commands.apply_command",
    "quickscale_cli.commands._module_update",
    "quickscale_cli.commands.remove_command",
)

#: The shared helper owns the direct Click prompts the automated commands use.
_SHARED_HELPER_MODULE = "quickscale_cli.commands.interaction"


@dataclass(frozen=True)
class _ModuleSource:
    """One parsed CLI module and whether it is a package (``__init__``)."""

    source: str
    is_package: bool


@dataclass(frozen=True)
class _PromptSite:
    """One direct prompt call in the automated-command call trees."""

    module: str
    function: str
    kind: str


@dataclass(frozen=True)
class _ReviewedPromptOwner:
    """A prompt-owning function the call-tree scan accepts after review."""

    module: str
    function: str
    reason: str


#: Manifest-owned option prompts keep each declared default through the
#: non-interactive branch, so their direct Click calls stay on the interactive
#: path while ``--yes`` returns the manifest defaults without reaching them.
_REVIEWED_PROMPT_OWNERS = (
    _ReviewedPromptOwner(
        module="quickscale_cli.commands.module_config",
        function="_prompt_for_manifest_option",
        reason=(
            "Manifest defaults: configure_module_from_manifest returns the "
            "declared defaults without calling this function when "
            "non_interactive is set."
        ),
    ),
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
        ("django", "reserved package name"),
        ("tests", "reserved package name"),
        ("json", "reserved package name"),
        ("asgiref", "reserved package name"),
        ("sqlparse", "reserved package name"),
        ("yaml", "reserved package name"),
        ("pytest_django", "reserved package name"),
        ("staticfiles", "collides with a generated project path"),
        ("modules", "collides with a generated project path"),
        ("htmlcov", "collides with a generated project path"),
        ("makefile", "collides with a generated project path"),
        ("quickscale_core", "reserved package name"),
        ("quickscale_ui", "reserved package name"),
        ("quickscale_modules_orgs", "reserved package name"),
        ("frontend", "collides with a generated project path"),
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


def _cli_sources() -> dict[str, _ModuleSource]:
    """Parse every shipped CLI module without importing it."""
    sources: dict[str, _ModuleSource] = {}
    for path in sorted(_CLI_SOURCE_ROOT.rglob("*.py")):
        parts = list(path.relative_to(_CLI_SOURCE_ROOT).with_suffix("").parts)
        is_package = parts[-1] == "__init__"
        if is_package:
            parts.pop()
        sources[".".join(parts)] = _ModuleSource(
            source=path.read_text(encoding="utf-8"),
            is_package=is_package,
        )
    return sources


def _imported_cli_modules(
    module: str,
    module_source: _ModuleSource,
    known: set[str],
) -> set[str]:
    """Return the CLI modules one source imports, including relative imports."""
    tree = ast.parse(module_source.source)
    package = module.split(".") if module_source.is_package else module.split(".")[:-1]
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names if alias.name in known)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = package[: -(node.level - 1)] if node.level > 1 else package
                base = ".".join(base_parts)
                if node.module:
                    base = f"{base}.{node.module}"
            else:
                base = node.module or ""
            if base in known:
                found.add(base)
            found.update(
                f"{base}.{alias.name}"
                for alias in node.names
                if f"{base}.{alias.name}" in known
            )
    return found


def _automated_command_modules(
    sources: Mapping[str, _ModuleSource],
    roots: Iterable[str] = _AUTOMATED_COMMAND_ROOTS,
) -> set[str]:
    """Return every CLI module reachable from the four command roots."""
    known = set(sources)
    reachable: set[str] = set()
    pending = [root for root in roots if root in known]
    while pending:
        module = pending.pop()
        if module in reachable:
            continue
        reachable.add(module)
        pending.extend(
            _imported_cli_modules(module, sources[module], known) - reachable
        )
    return reachable


def _module_prompt_sites(module: str, source: str) -> set[_PromptSite]:
    """Return the direct ``click.confirm``/``click.prompt``/``input`` calls."""
    tree = ast.parse(source)
    click_module_names = {"click"}
    bare_click_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            click_module_names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == "click"
            )
        elif isinstance(node, ast.ImportFrom) and node.module == "click":
            bare_click_names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name in {"confirm", "prompt"}
            )
    sites: set[_PromptSite] = set()
    stack: list[str] = []

    class Visitor(ast.NodeVisitor):
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            stack.append(node.name)
            self.generic_visit(node)
            stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node: ast.Call) -> None:
            function = node.func
            kind: str | None = None
            if isinstance(function, ast.Name) and function.id == "input":
                kind = "input"
            elif isinstance(function, ast.Name) and function.id in bare_click_names:
                kind = function.id
            elif isinstance(function, ast.Attribute) and function.attr in {
                "confirm",
                "prompt",
            }:
                value = function.value
                if isinstance(value, ast.Name) and value.id in click_module_names:
                    kind = function.attr
                elif (
                    isinstance(value, ast.Attribute)
                    and value.attr == "termui"
                    and isinstance(value.value, ast.Name)
                    and value.value.id in click_module_names
                ):
                    kind = function.attr
            if kind is not None:
                sites.add(_PromptSite(module, stack[-1] if stack else "<module>", kind))
            self.generic_visit(node)

    Visitor().visit(tree)
    return sites


def _direct_prompt_sites(
    sources: Mapping[str, _ModuleSource],
    modules: Iterable[str],
) -> set[_PromptSite]:
    """Return direct prompt sites in the reachable modules but the shared helper."""
    sites: set[_PromptSite] = set()
    for module in modules:
        if module == _SHARED_HELPER_MODULE:
            continue
        sites.update(_module_prompt_sites(module, sources[module].source))
    return sites


def _unreviewed_prompt_sites(
    sources: Mapping[str, _ModuleSource],
    roots: Iterable[str],
    reviewed: Iterable[tuple[str, str]],
) -> set[_PromptSite]:
    """Return prompt sites the call-tree scan finds without a reviewed owner."""
    accepted = set(reviewed)
    modules = _automated_command_modules(sources, roots)
    return {
        site
        for site in _direct_prompt_sites(sources, modules)
        if (site.module, site.function) not in accepted
    }


def test_automated_command_prompts_are_routed_or_reviewed() -> None:
    """A new direct prompt in an automated command is a test failure."""
    sources = _cli_sources()
    modules = _automated_command_modules(sources)
    reviewed = {(owner.module, owner.function) for owner in _REVIEWED_PROMPT_OWNERS}

    assert _SHARED_HELPER_MODULE in modules
    unreviewed = _unreviewed_prompt_sites(sources, _AUTOMATED_COMMAND_ROOTS, reviewed)
    assert not unreviewed, (
        "route automated-command prompts through "
        "quickscale_cli.commands.interaction or add a reviewed prompt owner: "
        f"{sorted(f'{site.module}:{site.function}' for site in unreviewed)}"
    )


def test_reviewed_prompt_owners_are_reachable_and_hold_prompts() -> None:
    """A stale or undocumented exception is a test failure."""
    sources = _cli_sources()
    modules = _automated_command_modules(sources)
    discovered = {
        (site.module, site.function) for site in _direct_prompt_sites(sources, modules)
    }

    for owner in _REVIEWED_PROMPT_OWNERS:
        assert owner.reason, f"{owner.module}.{owner.function} has no reason"
        assert owner.module in modules, f"{owner.module} is not in the call tree"
        assert (owner.module, owner.function) in discovered, (
            f"{owner.module}.{owner.function} no longer prompts directly"
        )


_SYNTHETIC_SOURCES = {
    "quickscale_cli.commands.plan_command": _ModuleSource(
        "from quickscale_cli.commands import _new_step\n",
        is_package=False,
    ),
    "quickscale_cli.commands._new_step": _ModuleSource(
        "import click\n\n\ndef run() -> None:\n    click.confirm('Proceed?')\n",
        is_package=False,
    ),
    "quickscale_cli.commands.deploy_command": _ModuleSource(
        "import click\n\n\ndef deploy() -> None:\n    click.prompt('Project')\n",
        is_package=False,
    ),
}
_SYNTHETIC_ROOTS = ("quickscale_cli.commands.plan_command",)


def test_new_automated_prompt_fails_without_a_file_list_edit() -> None:
    """A prompt in a newly imported module is discovered, with no list to update."""
    assert _unreviewed_prompt_sites(_SYNTHETIC_SOURCES, _SYNTHETIC_ROOTS, ()) == {
        _PromptSite("quickscale_cli.commands._new_step", "run", "confirm"),
    }


def test_scoped_operator_commands_are_outside_the_automated_call_trees() -> None:
    """A separately scoped command's prompt is accepted, not silently listed."""
    modules = _automated_command_modules(_SYNTHETIC_SOURCES, _SYNTHETIC_ROOTS)

    assert "quickscale_cli.commands.deploy_command" not in modules


def test_reviewed_manifest_default_handler_is_accepted() -> None:
    """The reviewed manifest-default owner passes without blocking operator commands."""
    sources = _cli_sources()
    reviewed = {(owner.module, owner.function) for owner in _REVIEWED_PROMPT_OWNERS}
    owner = (
        "quickscale_cli.commands.module_config",
        "_prompt_for_manifest_option",
    )

    assert owner in reviewed
    assert (
        _unreviewed_prompt_sites(sources, _AUTOMATED_COMMAND_ROOTS, reviewed) == set()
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
