"""Current docs name only commands and options the shipped CLI declares.

A fenced example that runs ``quickscale`` (bare or through ``poetry run``) or
``manage.py`` is an operator claim, not prose. This check walks the Click command
tree in ``quickscale_cli.main`` for every ``quickscale`` span and resolves every
``manage.py`` span against Django's installed management commands plus the
shipped module commands. A bare ``<placeholder>`` stands for a caller-supplied
value and is accepted; a placeholder where a command group's child would go is
accepted without checking that unknown child's options.

Planning drafts, release notes and audit snapshots are excluded: they may name
planned or retired surfaces and are not claims about the shipped command tree.
"""

from __future__ import annotations

import importlib.util
import pkgutil
import re
import shlex
import subprocess
from collections.abc import Iterator, Mapping
from pathlib import Path

import click
import django.contrib
import django.core.management.commands

from quickscale_cli.main import cli

ROOT = Path(__file__).resolve().parents[2]

#: Documentation that states current behavior. Planning, historical release and
#: audit material may quote future or retired commands and stays out of the
#: contract this check enforces.
_NON_CURRENT_PREFIXES = ("docs/others/", "docs/planning/", "docs/releases/")
_FENCE = re.compile(r"^\s*(```+|~~~+)")
_SHELL_PROMPT = re.compile(r"^[$>]\s*")
_PLACEHOLDER = re.compile(r"^<[^<>]+>$")
_CONTRIB_COMMANDS = "management.commands"


def _tracked_docs() -> list[Path]:
    """Return the tracked Markdown docs whose examples claim current behavior."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", "docs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(
        ROOT / name
        for name in listing.split("\0")
        if name.endswith(".md") and not name.startswith(_NON_CURRENT_PREFIXES)
    )


def _fenced_commands(text: str) -> list[tuple[int, str]]:
    """Return the shell commands of every fenced block, with their start line."""
    commands: list[tuple[int, str]] = []
    in_fence = False
    pending = ""
    pending_line = 0
    for number, line in enumerate(text.splitlines(), 1):
        if _FENCE.match(line):
            in_fence = not in_fence
            pending = ""
            continue
        if not in_fence:
            continue
        stripped = _SHELL_PROMPT.sub("", line.strip())
        if pending:
            stripped = f"{pending} {stripped}"
        else:
            pending_line = number
        if stripped.endswith("\\"):
            pending = stripped[:-1].rstrip()
            continue
        pending = ""
        if stripped and not stripped.startswith("#"):
            commands.append((pending_line, stripped))
    return commands


def _tokens(command: str) -> list[str]:
    """Split one shell line into words, dropping shell comments."""
    try:
        return shlex.split(command, comments=True)
    except ValueError:
        return []


def _cli_tree() -> dict[tuple[str, ...], click.Command]:
    """Return every command in the CLI tree by its command path."""

    def walk(
        command: click.Command, path: tuple[str, ...] = ()
    ) -> Iterator[tuple[tuple[str, ...], click.Command]]:
        yield path, command
        if isinstance(command, click.Group):
            for name, child in command.commands.items():
                yield from walk(child, path + (name,))

    return dict(walk(cli))


def _declared_options(command: click.Command) -> set[str]:
    """Return the option spellings a command declares, plus its help option."""
    options = {"--help"}
    for param in command.params:
        options.update(getattr(param, "opts", []))
        options.update(getattr(param, "secondary_opts", []))
    return options


def _management_commands() -> set[str]:
    """Return Django's installed management commands plus the shipped modules'."""
    commands = {
        info.name
        for info in pkgutil.iter_modules(django.core.management.commands.__path__)
        if not info.name.startswith("_")
    }
    for contrib in pkgutil.iter_modules(django.contrib.__path__):
        package = f"django.contrib.{contrib.name}.{_CONTRIB_COMMANDS}"
        try:
            spec = importlib.util.find_spec(package)
        except ImportError, ModuleNotFoundError:
            continue
        if spec and spec.submodule_search_locations:
            commands.update(
                info.name
                for info in pkgutil.iter_modules(spec.submodule_search_locations)
                if not info.name.startswith("_")
            )
    module_commands = (ROOT / "quickscale_modules").glob(
        "*/src/quickscale_modules_*/management/commands/*.py"
    )
    commands.update(
        command.stem
        for command in module_commands
        if command.stem != "__init__" and not command.stem.startswith("_")
    )
    return commands


def _cli_violations(
    tokens: list[str], tree: Mapping[tuple[str, ...], click.Command]
) -> list[str]:
    """Return the undeclared command paths and options in one ``quickscale`` span."""
    path: tuple[str, ...] = ()
    command = tree[path]
    index = 1
    while index < len(tokens):
        name = tokens[index]
        if name.startswith("-"):
            break
        if _PLACEHOLDER.match(name):
            if isinstance(command, click.Group):
                # A placeholder can name any child of this group; its options
                # cannot be checked without knowing the command.
                return []
            index += 1
            continue
        if isinstance(command, click.Group):
            if name not in command.commands:
                return [f"undeclared command 'quickscale {' '.join(path + (name,))}'"]
            path += (name,)
            command = command.commands[name]
            index += 1
            continue
        # A bare token after a leaf command is a positional argument.
        index += 1
    if path == ("manage",):
        # ``quickscale manage`` forwards its arguments to Django.
        return []
    options = _declared_options(command)
    violations: list[str] = []
    for token in tokens[index:]:
        if token in {"\\", "--help"} or not token.startswith("-") or token == "-":
            continue
        option = token.split("=", 1)[0]
        if option not in options:
            violations.append(
                f"undeclared option '{option}' for 'quickscale {' '.join(path)}'"
            )
    return violations


def _manage_violations(tokens: list[str], commands: set[str]) -> list[str]:
    """Return an undeclared Django management command in one ``manage.py`` span."""
    try:
        index = tokens.index("manage.py")
    except ValueError:
        return []
    if index + 1 >= len(tokens):
        return []
    name = tokens[index + 1]
    if name.startswith(("-", "<")) or name in commands:
        return []
    return [f"undeclared management command '{name}'"]


def _cli_tokens(tokens: list[str]) -> list[str] | None:
    """Return the tokens from ``quickscale`` onward, dropping a Poetry wrapper."""
    if tokens[:1] == ["quickscale"]:
        return tokens
    if tokens[:3] == ["poetry", "run", "quickscale"]:
        return tokens[2:]
    return None


def _violations(
    command: str,
    tree: Mapping[tuple[str, ...], click.Command] | None = None,
    commands: set[str] | None = None,
) -> list[str]:
    """Return every command-parity violation in one fenced shell line."""
    tokens = _tokens(command)
    if not tokens:
        return []
    cli_tokens = _cli_tokens(tokens)
    if cli_tokens is not None:
        return _cli_violations(cli_tokens, tree if tree is not None else _cli_tree())
    if "manage.py" in tokens:
        return _manage_violations(
            tokens, commands if commands is not None else _management_commands()
        )
    return []


def test_current_docs_name_declared_commands() -> None:
    """Every current doc example passes the shipped command surfaces."""
    tree = _cli_tree()
    commands = _management_commands()
    violations: list[str] = []
    for path in _tracked_docs():
        for line, command in _fenced_commands(path.read_text(encoding="utf-8")):
            for violation in _violations(command, tree, commands):
                violations.append(
                    f"{path.relative_to(ROOT)}:{line}: {violation} ({command})"
                )
    assert not violations, "\n".join(violations)


def test_user_manual_examples_name_declared_commands() -> None:
    """The manual's worked examples are executable against the shipped CLI."""
    manual = ROOT / "docs/technical/user_manual.md"
    tree = _cli_tree()
    commands = _management_commands()
    violations = [
        f"{line}: {violation} ({command})"
        for line, command in _fenced_commands(manual.read_text(encoding="utf-8"))
        for violation in _violations(command, tree, commands)
    ]
    assert not violations, "\n".join(violations)


def test_stale_plan_flag_is_rejected() -> None:
    """The removed ``--overwrite`` example fails the parity check."""
    assert _violations("quickscale plan myapp --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale plan'"
    ]


def test_stale_backup_command_is_rejected() -> None:
    """Bare backups command names fail; the shipped names carry the module prefix."""
    assert _violations("poetry run python manage.py backups_create") == [
        "undeclared management command 'backups_create'"
    ]
    assert _violations("poetry run python manage.py backups_restore 12") == [
        "undeclared management command 'backups_restore'"
    ]


def test_undeclared_cli_command_is_rejected() -> None:
    """An unsupported top-level or group command fails the parity check."""
    assert _violations("quickscale eject blog") == [
        "undeclared command 'quickscale eject'"
    ]
    assert _violations("quickscale dr caputre") == [
        "undeclared command 'quickscale dr caputre'"
    ]


def test_poetry_wrapper_is_still_a_command_claim() -> None:
    """A ``poetry run`` prefix does not bypass the parity check."""
    assert _violations("poetry run quickscale plan testproject --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale plan'"
    ]
    assert _violations("poetry run quickscale --version") == []


def test_placeholder_does_not_hide_a_literal_flag() -> None:
    """A positional placeholder keeps its adjacent literal options checked."""
    assert _violations("quickscale remove <module> --overwrite") == [
        "undeclared option '--overwrite' for 'quickscale remove'"
    ]


def test_declared_examples_and_placeholders_pass() -> None:
    """Real examples and angle-bracket placeholders are accepted."""
    examples = (
        "quickscale plan myapp --output ./configs/myapp.yml",
        "quickscale plan <project_slug> --package <python_package>",
        "quickscale dr capture --route <label> --source-service <service>",
        "quickscale dr execute --route <label> --snapshot-id <snapshot_id> --database",
        "quickscale remove <module> --force",
        "quickscale --help",
        "quickscale manage <cmd>",
        "poetry run quickscale plan myapp",
        "poetry run python manage.py migrate",
        "poetry run python manage.py quickscale_backups_restore 12 --dry-run",
        "railway ssh --service myapp python manage.py createsuperuser",
    )
    for example in examples:
        assert _violations(example) == [], example
