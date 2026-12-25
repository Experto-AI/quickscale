"""Protect maintainer checkout paths from direct Git subprocess writes."""

import os
import subprocess
from pathlib import Path

import pytest

_VALUE_OPTIONS = {"-C", "-c", "--config-env", "--git-dir", "--work-tree", "--namespace"}
_READ_COMMANDS = {
    "cat-file",
    "diff",
    "diff-files",
    "diff-index",
    "for-each-ref",
    "grep",
    "log",
    "ls-files",
    "ls-remote",
    "ls-tree",
    "merge-base",
    "rev-list",
    "rev-parse",
    "show",
    "status",
}


def _git_context(
    cwd: Path, argv: list[str], env: dict[str, str]
) -> tuple[Path, list[str], list[Path]]:
    """Resolve the cwd and explicit repository paths of the suite's Git calls."""
    redirects = {
        option: env.get(name)
        for option, name in (
            ("--git-dir", "GIT_DIR"),
            ("--work-tree", "GIT_WORK_TREE"),
            ("index", "GIT_INDEX_FILE"),
            ("objects", "GIT_OBJECT_DIRECTORY"),
            ("common", "GIT_COMMON_DIR"),
        )
    }
    index = 0
    while index < len(argv) and argv[index].startswith("-"):
        option, separator, value = argv[index].partition("=")
        index += 1
        if option in _VALUE_OPTIONS and not separator:
            if index == len(argv):
                break
            value = argv[index]
            index += 1
        if option == "-C" and value:
            cwd = (cwd / value).resolve()
        if option in ("--git-dir", "--work-tree"):
            redirects[option] = value
    paths = [(cwd / path).resolve() for path in redirects.values() if path]
    return cwd, argv[index:], paths


def _read_only(command: list[str]) -> bool:
    """Allow known queries, not aliases or commands with ambiguous write modes."""
    if not command:
        return True
    verb, *arguments = command
    if verb == "diff" and any(
        arg == "--output" or arg.startswith("--output=") for arg in arguments
    ):
        return False
    return (
        verb in _READ_COMMANDS
        or command == ["branch", "--show-current"]
        or verb == "config"
        and bool(arguments)
        and arguments[0] in {"--get", "--get-all", "--get-regexp", "--list"}
    )


def _destination(cwd: Path, command: list[str]) -> Path:
    """Resolve explicit init or clone destinations used by fixture builders."""
    verb, *arguments = command
    if verb not in {"init", "clone"}:
        return cwd
    operands = [arg for arg in arguments if not arg.startswith("-")]
    if verb == "init" and operands:
        return (cwd / operands[-1]).resolve()
    if verb == "clone" and len(operands) >= 2:
        return (cwd / operands[-1]).resolve()
    return cwd


def protect_checkout(
    monkeypatch: pytest.MonkeyPatch, roots: tuple[Path, ...], nodeid: str
) -> None:
    """Refuse checkout writes before Popen, including Git calls with check=False.

    This covers direct, shell-free Git argv from this process, not arbitrary
    shells or the internals of independently launched CLI processes. Run
    those in disposable projects as well.
    """
    original = subprocess.Popen

    class GuardedPopen(original):
        def __init__(self, args, *positional, **kwargs):
            if kwargs.get("shell") or not isinstance(args, (list, tuple)) or not args:
                super().__init__(args, *positional, **kwargs)
                return
            executable = kwargs.get("executable") or args[0]
            if Path(os.fsdecode(executable)).name in {"git", "git.exe"}:
                cwd = Path(os.fsdecode(kwargs.get("cwd") or os.getcwd())).resolve()
                env = kwargs.get("env")
                if env is None:
                    env = os.environ
                argv = [os.fsdecode(arg) for arg in args[1:]]
                cwd, command, redirects = _git_context(cwd, argv, env)
                target = _destination(cwd, command) if command else cwd
                if any(
                    path.is_relative_to(root)
                    for path in (target, *redirects)
                    for root in roots
                ):
                    if not _read_only(command):
                        pytest.fail(
                            f"{nodeid}: checkout Git write refused: {command!r}"
                        )
                    # In particular, status can refresh the checkout index.
                    kwargs["env"] = {**env, "GIT_OPTIONAL_LOCKS": "0"}
            super().__init__(args, *positional, **kwargs)

    monkeypatch.setattr(subprocess, "Popen", GuardedPopen)
