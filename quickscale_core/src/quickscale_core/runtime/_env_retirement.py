"""The ENV rename map and the generated settings' retired-name refusal.

ENV rules 1-4 (``docs/technical/roadmap.md``, Decisions locked) retire every
``QUICKSCALE_*`` name for ``QS_*``, keep a QuickScale-owned database name on
``_DB_`` and never ``_DATABASE_``, and exempt the one platform-provided
``DATABASE_URL``.  This module is the executable form of that map.

The generated ``settings/base.py`` imports
:func:`require_no_retired_env_vars` through the public
:mod:`quickscale_core.runtime.settings` facade and calls it immediately after
defining ``BASE_DIR``, so the process environment and the project's ``.env``
are both visible at settings load.  It lives beside the facade rather than in
it so the facade stays a small re-export surface.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from django.core.exceptions import ImproperlyConfigured

_RETIRED_ENV_PREFIX = "QUICKSCALE_"
_CURRENT_ENV_PREFIX = "QS_"
_RETIRED_DATABASE_MARKER = "_DATABASE_"
_CURRENT_DATABASE_MARKER = "_DB_"
_PLATFORM_ENV_NAMES = frozenset({"DATABASE_URL"})

#: Retired names whose replacement the prefix and marker rules would name
#: wrongly.  The backups URL family merges two old spellings into one current
#: name, so only an explicit entry can name it; the step that adopted the
#: rename names the same replacement.
_RETIRED_ENV_NAME_REPLACEMENTS: Mapping[str, str] = MappingProxyType(
    {
        "QUICKSCALE_BACKUP_DATABASE_URL": "QS_BACKUPS_DB_URL",
        "QS_BACKUP_DATABASE_URL": "QS_BACKUPS_DB_URL",
    }
)

#: The unprefixed QuickScale names retired by ENV rule G4.  Their replacement
#: is the ordinary ``QS_`` prefix plus the database-marker rewrite, so no
#: literal replacement needs to be stored beside the name.
_RETIRED_UNPREFIXED_ENV_NAMES = frozenset(
    {
        "RUNTIME_DATABASE_URL",
        "RUNTIME_DB_ROLE",
        "RUNTIME_DB_PASSWORD",
    }
)

#: QuickScale names retired without a successor.  The purge history lives in the
#: database, so the file-journal location and its local-storage allowance have
#: nothing to rename to; the operator deletes them after importing an existing
#: journal.
_RETIRED_WITHOUT_REPLACEMENT_ENV_NAMES = frozenset(
    {
        "QS_PURGE_AUTHORITY_DIRECTORY",
        "QS_ALLOW_LOCAL_PURGE_AUTHORITY",
    }
)


def _env_var_replacement(name: str) -> str | None:
    """Return the current name replacing retired *name*, or ``None``.

    A ``QUICKSCALE_*`` name first loses the retired prefix, then the database
    marker applies to the result, so ``QUICKSCALE_FOO_DATABASE_URL`` names
    ``QS_FOO_DB_URL`` and not the still-retired intermediate spelling.  An
    unprefixed retired name gains the ``QS_`` prefix and the same marker
    rewrite; a QuickScale-owned ``QS_*`` name that carries the marker is
    rewritten too.  The literal entries above win before either rewrite.
    """
    if not name or name in _PLATFORM_ENV_NAMES:
        return None
    explicit = _RETIRED_ENV_NAME_REPLACEMENTS.get(name)
    if explicit is not None:
        return explicit
    if name in _RETIRED_UNPREFIXED_ENV_NAMES:
        return _CURRENT_ENV_PREFIX + name.replace(
            _RETIRED_DATABASE_MARKER, _CURRENT_DATABASE_MARKER
        )
    if name.startswith(_RETIRED_ENV_PREFIX):
        current_name = _CURRENT_ENV_PREFIX + name[len(_RETIRED_ENV_PREFIX) :]
        if _RETIRED_DATABASE_MARKER in current_name:
            current_name = current_name.replace(
                _RETIRED_DATABASE_MARKER, _CURRENT_DATABASE_MARKER
            )
        return current_name
    if name.startswith(_CURRENT_ENV_PREFIX) and _RETIRED_DATABASE_MARKER in name:
        return name.replace(_RETIRED_DATABASE_MARKER, _CURRENT_DATABASE_MARKER)
    return None


def _dotenv_values(base_dir: str | os.PathLike[str]) -> Mapping[str, str]:
    """Read the project ``.env`` exactly as generated settings read it.

    ``python-decouple`` is a generated-project dependency.  A process that
    imports the facade without it (maintainer tooling) keeps the
    environment-only behavior instead of failing on an optional import.
    """
    env_path = Path(base_dir) / ".env"
    if not env_path.is_file():
        return {}
    try:
        from decouple import RepositoryEnv
    except ImportError:
        return {}
    values = RepositoryEnv(str(env_path)).data
    return {str(name): str(value) for name, value in values.items()}


def retired_env_var_replacements(
    environ: Mapping[str, str] | None = None,
    *,
    base_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
    """Return every retired name that is present, with its replacement.

    ``environ`` defaults to the process environment.  When *base_dir* names
    the project root, the generated ``.env`` file is read too, because
    ``python-decouple`` reads it for a current name.  Presence is the trigger,
    so an empty or whitespace-only value is refused as well: the leftover name
    is what the operator must delete.  Names retired without a successor are
    not included here; they are reported by
    :func:`retired_without_replacement_env_names`.
    """
    return {
        name: replacement
        for name, replacement in _retired_env_var_candidates(
            environ, base_dir=base_dir
        ).items()
        if replacement is not None
    }


def retired_without_replacement_env_names(
    environ: Mapping[str, str] | None = None,
    *,
    base_dir: str | os.PathLike[str] | None = None,
) -> tuple[str, ...]:
    """Return every present retired name that has no replacement.

    The purge-journal names are the current set: the file journal is retired,
    so the operator deletes the name instead of renaming it.
    """
    return tuple(
        sorted(
            name
            for name, replacement in _retired_env_var_candidates(
                environ, base_dir=base_dir
            ).items()
            if replacement is None
        )
    )


def _retired_env_var_candidates(
    environ: Mapping[str, str] | None,
    *,
    base_dir: str | os.PathLike[str] | None,
) -> dict[str, str | None]:
    """Return every present retired name and its replacement, if any."""
    process_names = set(os.environ if environ is None else environ)
    dotenv = _dotenv_values(base_dir) if base_dir is not None else {}
    candidates: dict[str, str | None] = {}
    for name in sorted(process_names | set(dotenv)):
        if name in _RETIRED_WITHOUT_REPLACEMENT_ENV_NAMES:
            candidates[name] = None
            continue
        replacement = _env_var_replacement(name)
        if replacement is not None:
            candidates[name] = replacement
    return candidates


def require_no_retired_env_vars(
    base_dir: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Refuse a leftover retired QuickScale environment name.

    Generated ``settings/base.py`` calls this immediately after it defines
    ``BASE_DIR``.  A project that still sets a retired ``QUICKSCALE_*`` or
    unprefixed ``RUNTIME_*`` name, in the process environment or its ``.env``,
    fails at settings load in every Django process and is told the ``QS_*``
    name to set instead.  A retired purge-journal name fails the same way and
    names the database history that replaced the file journal, so the operator
    deletes it.  Values are never read, copied or logged.  ``DATABASE_URL`` is
    the one platform-provided name and is never refused.  A retired module
    setting is refused by that module's own generic settings check, which names
    its replacement; core names no module setting here.
    """
    candidates = _retired_env_var_candidates(environ, base_dir=base_dir)
    if not candidates:
        return
    details = "\n".join(
        (
            f"  - {name} is retired; set {replacement} and delete the old name."
            if replacement is not None
            else (
                f"  - {name} is retired; purge history lives in the database, "
                "so delete the old name."
            )
        )
        for name, replacement in sorted(candidates.items())
    )
    raise ImproperlyConfigured(
        "Retired QuickScale environment variables are still set. There is no "
        "fallback read:\n" + details
    )
