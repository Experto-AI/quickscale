"""The package-owned launcher env forms the migration grammar proves.

The generated launchers obtain their variable lists and the runtime database
URL's name from ``quickscale_core.runtime.env``.  These are the only
substitutions and alias assignments the migration's positive shell grammar
accepts for that contract; keeping them in one small sibling keeps the shell
grammar module under the repository's file-size limit.
"""

from __future__ import annotations

import re

_PACKAGE_OWNED_RUNTIME_URL_NAME_COMMAND = (
    'env -i PATH="$PATH" python -m quickscale_core.runtime.env runtime-url-name'
)

_PACKAGE_OWNED_ENV_COMMANDS: tuple[str, ...] = (
    'env -i PATH="$PATH" python -m quickscale_core.runtime.env launcher-env start',
    'env -i PATH="$PATH" python -m quickscale_core.runtime.env launcher-env predeploy',
    _PACKAGE_OWNED_RUNTIME_URL_NAME_COMMAND,
)

_PACKAGE_OWNED_SUBSTITUTION_ASSIGNMENT = re.compile(
    r'^[A-Za-z_][A-Za-z0-9_]*="\$\((?P<command>.*)\)"$'
)

_RUNTIME_URL_ALIAS_ASSIGNMENT = re.compile(r"^\s*runtime_database_url_env_name=")


def _is_package_owned_env_command(command: str) -> bool:
    """Return whether *command* is one exact runtime-env helper invocation."""
    normalized = " ".join(command.split())
    return normalized in _PACKAGE_OWNED_ENV_COMMANDS


def _is_runtime_url_alias_assignment(line: str) -> bool:
    """Return whether *line* assigns the runtime-URL-name alias."""
    return _RUNTIME_URL_ALIAS_ASSIGNMENT.match(line) is not None


def _is_package_owned_runtime_url_name_assignment(line: str) -> bool:
    """Return whether *line* binds the alias to the package's name lookup."""
    stripped = line.strip()
    if not stripped.startswith("runtime_database_url_env_name="):
        return False
    match = _PACKAGE_OWNED_SUBSTITUTION_ASSIGNMENT.fullmatch(stripped)
    if match is None:
        return False
    return (
        " ".join(match.group("command").split())
        == _PACKAGE_OWNED_RUNTIME_URL_NAME_COMMAND
    )
