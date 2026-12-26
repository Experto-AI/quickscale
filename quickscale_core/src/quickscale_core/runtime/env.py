"""The one owner of the generated launchers' and settings' environment names.

Generated launchers and settings name no QuickScale environment variable
themselves: they call these helpers, so a rename is a package change that
reaches every generated project through the lockstep pin.  The operator
interface — ``.env.example``, the Compose environment, README/OPERATIONS and
the test fixtures that set a variable — keeps naming the variables it asks an
operator to configure.

The module stays Django-free so a generated launcher can call it before any
settings module is importable.  ``python-decouple`` remains the reader for the
values a generated settings module consumes, because the generated project's
``.env``/``settings.ini`` precedence belongs to that project.  A generated
settings module makes its own first ``decouple`` lookup (``base.py`` reads
``SECRET_KEY``), so decouple caches the project's search path before these
helpers run; the migration rewriter keeps that order for a rewritten donor.
The launcher name list is read from the process environment only, exactly as
the emitted launcher scripts read presence before this module owned the list.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any, cast

from quickscale_core.runtime.privilege import (
    RUNTIME_DATABASE_URL_ENV_VAR,
    selected_non_db_command,
    selected_privileged_command,
)

#: ``python-decouple``'s ``config`` callable, or a test double with its shape.
ConfigReader = Callable[..., Any]

#: The production media-durability allowance read by generated settings.
ALLOW_LOCAL_MEDIA_ENV_VAR = "QS_ALLOW_LOCAL_MEDIA"
#: The browser-facing development frontend port read by generated local settings.
FRONTEND_HOST_PORT_ENV_VAR = "QS_FRONTEND_HOST_PORT"
#: The browser-facing development frontend origin read by generated local settings.
FRONTEND_ORIGIN_ENV_VAR = "QS_FRONTEND_ORIGIN"
#: The runtime role name the generated base settings project.
RUNTIME_DATABASE_ROLE_ENV_VAR = "QS_RUNTIME_DB_ROLE"
#: The optional canonical public origin read by generated base settings.
SITE_BASE_URL_ENV_VAR = "QS_SITE_BASE_URL"

#: The variables the serving launcher reports before it starts Gunicorn.
START_LAUNCHER_ENV_VARS: tuple[str, ...] = (
    "DATABASE_URL",
    "SECRET_KEY",
    "DEBUG",
    "DJANGO_SETTINGS_MODULE",
    "ALLOWED_HOSTS",
    "PORT",
    RUNTIME_DATABASE_URL_ENV_VAR,
)
#: The variables the pre-deploy launcher reports before schema work.
PREDEPLOY_LAUNCHER_ENV_VARS: tuple[str, ...] = (
    "DATABASE_URL",
    "SECRET_KEY",
    "DJANGO_SETTINGS_MODULE",
    "ALLOWED_HOSTS",
)
_LAUNCHER_ENV_VARS: dict[str, tuple[str, ...]] = {
    "start": START_LAUNCHER_ENV_VARS,
    "predeploy": PREDEPLOY_LAUNCHER_ENV_VARS,
}

__all__ = [
    "ALLOW_LOCAL_MEDIA_ENV_VAR",
    "ConfigReader",
    "FRONTEND_HOST_PORT_ENV_VAR",
    "FRONTEND_ORIGIN_ENV_VAR",
    "PREDEPLOY_LAUNCHER_ENV_VARS",
    "RUNTIME_DATABASE_ROLE_ENV_VAR",
    "RUNTIME_DATABASE_URL_ENV_VAR",
    "SITE_BASE_URL_ENV_VAR",
    "START_LAUNCHER_ENV_VARS",
    "allow_local_media",
    "frontend_host_port",
    "frontend_origin",
    "launcher_env_vars",
    "main",
    "non_db_command",
    "privileged_command",
    "runtime_database_role",
    "runtime_database_url",
]


def runtime_database_url(config: ConfigReader) -> str | None:
    """Read the restricted runtime-role URL through *config*."""
    return cast("str | None", config(RUNTIME_DATABASE_URL_ENV_VAR, default=None))


def runtime_database_role(config: ConfigReader, default: str) -> str:
    """Read the runtime role name, keeping the generated project's default."""
    return cast(str, config(RUNTIME_DATABASE_ROLE_ENV_VAR, default=default))


def allow_local_media(config: ConfigReader) -> bool:
    """Read the production media-durability allowance."""
    return bool(config(ALLOW_LOCAL_MEDIA_ENV_VAR, default=False, cast=bool))


def frontend_host_port(config: ConfigReader) -> str:
    """Read the development frontend port before the project validates it."""
    return cast(str, config(FRONTEND_HOST_PORT_ENV_VAR, default="5173"))


def frontend_origin(config: ConfigReader) -> str:
    """Read the development frontend origin before the project validates it."""
    return cast(str, config(FRONTEND_ORIGIN_ENV_VAR, default=""))


def privileged_command() -> str:
    """Return the selected one-shot privileged command, if any."""
    return selected_privileged_command()


def non_db_command() -> str:
    """Return the selected one-shot non-database command, if any."""
    return selected_non_db_command()


def launcher_env_vars(launcher: str) -> tuple[str, ...]:
    """Return the variables *launcher* reports without reading their values."""
    try:
        return _LAUNCHER_ENV_VARS[launcher]
    except KeyError as error:
        raise ValueError(f"Unknown generated launcher {launcher!r}.") from error


def main(argv: list[str] | None = None) -> int:
    """Print one package-owned name list for a generated launcher.

    The generated launchers call this module with an environment-free
    interpreter, so the lookup reads no credential and prints only names.
    """
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments[:1] == ["launcher-env"] and len(arguments) == 2:
        try:
            print(" ".join(launcher_env_vars(arguments[1])))
        except ValueError as error:
            print(f"ERROR: {error}", file=sys.stderr)
            return 2
        return 0
    if arguments == ["runtime-url-name"]:
        print(RUNTIME_DATABASE_URL_ENV_VAR)
        return 0
    print(
        "usage: python -m quickscale_core.runtime.env "
        "{launcher-env <start|predeploy>|runtime-url-name}",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
