"""The ENV rename map and the generated settings' retired-name refusal.

ENV rules 1-4 (``docs/technical/roadmap.md``, Decisions locked) retire every
``QUICKSCALE_*`` name for ``QS_*``, keep a QuickScale-owned database name on
``_DB_`` and never ``_DATABASE_``, and exempt the one platform-provided
``DATABASE_URL``.  This module is the executable form of that map.

The generated ``settings/base.py`` imports
:func:`require_no_retired_env_vars` through the public
:mod:`quickscale_core.runtime.settings` facade and calls it immediately after
defining ``BASE_DIR``, so the process environment and the configuration file
``python-decouple`` reads are both visible at settings load.  It lives beside
the facade rather than in it so the facade stays a small re-export surface.
The module itself imports no Django, so the CLI's deploy preflight reuses the
same refusal against the host platform's variable map.

Three sources name a replacement, in this order: the explicit hand list for
names the rewrite would spell wrongly (the backups URL family), the module
manifests' ``retired_settings`` maps (a module declares its own rename and
message), and the prefix and database-marker rewrites that cover the rest.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

from quickscale_core.contracts.module_discovery import ImproperlyConfigured

_RETIRED_ENV_PREFIX = "QUICKSCALE_"
_CURRENT_ENV_PREFIX = "QS_"
_RETIRED_DATABASE_MARKER = "_DATABASE_"
_CURRENT_DATABASE_MARKER = "_DB_"
_PLATFORM_ENV_NAMES = frozenset({"DATABASE_URL"})

#: The settings module directory decouple searches when it is not named
#: through ``DJANGO_SETTINGS_MODULE``: the process's own working directory is
#: the last resort only for a project whose settings cannot be located.
_DJANGO_SETTINGS_MODULE_ENV = "DJANGO_SETTINGS_MODULE"

#: The local configuration files ``python-decouple`` reads, in its own
#: precedence order: ``settings.ini`` wins over ``.env`` in each directory its
#: search visits.  The generator derives the emitted ``.dockerignore`` and
#: ``.gitignore`` exclusions from this declaration, so every local-settings
#: input generated settings accept is kept out of an image build and source
#: staging from one list; a test pins it to ``decouple.AutoConfig.SUPPORTED``.
LOCAL_SETTINGS_FILENAMES: tuple[str, ...] = ("settings.ini", ".env")

#: A module manifest names its retired setting's replacement in the message
#: ("Use 'QS_ORGS_MODE' instead").  The one prose form is pinned by the
#: manifests' conformance test, so the replacement is readable without a
#: second structured field.
_MODULE_REPLACEMENT_PATTERN = re.compile(r"Use\s+'([A-Z][A-Z0-9_]*)'\s+instead")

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
    rewritten too.  The literal entries above win before either rewrite; a
    name a module manifest declares as retired is corrected from that
    manifest's own rename map in :func:`_retired_env_var_candidates`.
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


@lru_cache(maxsize=1)
def _module_retired_settings() -> Mapping[str, tuple[str | None, str]]:
    """Return each module-declared retired setting's replacement and message.

    The maps come from the shipped ``module.yml`` files, so a module's rename
    reaches this core guard without a module name or a duplicate list here.
    A message that names a current setting pairs it with that name; a
    message that says to remove the setting pairs ``None`` with its text.
    The lookup only enriches a refusal the prefix and marker rules already
    decided, so an unreadable manifest keeps the generic advice instead of
    failing settings load; the manifest conformance test pins the map shape.
    """
    try:
        from quickscale_core.contracts.module_discovery import (
            resolve_manifest_base_path,
        )
        from quickscale_core.manifest.loader import load_manifest_from_path
    except ImportError:  # pragma: no cover - both modules ship with core
        return {}

    try:
        manifest_paths = sorted(resolve_manifest_base_path().glob("*/module.yml"))
    except ImproperlyConfigured, OSError:
        return {}

    retired: dict[str, tuple[str | None, str]] = {}
    for manifest_path in manifest_paths:
        try:
            manifest = load_manifest_from_path(manifest_path)
        except Exception:  # noqa: BLE001 - advice only; the refusal still runs
            manifest = None
        if manifest is None:
            continue
        for name, message in manifest.retired_settings.items():
            replacement_match = _MODULE_REPLACEMENT_PATTERN.search(str(message))
            retired[str(name)] = (
                replacement_match.group(1) if replacement_match is not None else None,
                " ".join(str(message).split()),
            )
    return retired


def _decouple_search_path(base_dir: str | os.PathLike[str]) -> Path:
    """Return the directory ``python-decouple`` starts its search from.

    Generated settings call ``decouple.config`` from
    ``<BASE_DIR>/<package>/settings``, so decouple walks that directory and
    then its parents, taking the first ``settings.ini`` (which wins) or
    ``.env`` it finds.  The settings module named by
    ``DJANGO_SETTINGS_MODULE`` locates that directory under *base_dir*; when
    it cannot be resolved there, the search starts at *base_dir* itself, the
    pre-existing scope.
    """
    root = Path(base_dir)
    module_name = os.environ.get(_DJANGO_SETTINGS_MODULE_ENV, "").strip()
    if module_name:
        module_path = root.joinpath(*module_name.split("."))
        if module_path.is_dir():
            return module_path
        module_file = module_path.with_suffix(".py")
        if module_file.is_file():
            return module_file.parent
    return root


def _dotenv_values(base_dir: str | os.PathLike[str]) -> Mapping[str, str]:
    """Read the names in the configuration file generated settings read.

    ``python-decouple`` is a generated-project dependency.  The file and its
    precedence are decouple's own: ``AutoConfig`` searches from the settings
    module's directory upward and prefers ``settings.ini`` over ``.env`` in
    each directory.  A process that imports this module without decouple
    (maintainer tooling) keeps the environment-only behavior instead of
    failing on an optional import.
    """
    try:
        from decouple import AutoConfig, RepositoryEnv, RepositoryIni
    except ImportError:
        return {}

    try:
        reader = AutoConfig(search_path=str(_decouple_search_path(base_dir)))
        # A missing probe name falls through to the default only after
        # decouple has located and loaded its repository.
        reader("_QS_ENV_RETIREMENT_PROBE", default="")
        repository = reader.config.repository
    except Exception:  # noqa: BLE001 - decouple's loader is fail-soft
        return {}

    if isinstance(repository, RepositoryEnv):
        return {str(name): str(value) for name, value in repository.data.items()}
    if isinstance(repository, RepositoryIni):
        try:
            # Presence is the trigger, so read only the option names:
            # ConfigParser interpolates values on access, and an unrelated
            # value carrying a bare percent sign must not hide the file's
            # retired names behind an interpolation error.
            names = repository.parser.options(repository.SECTION)
        except Exception:  # noqa: BLE001 - a missing [settings] section is empty
            return {}
        # ConfigParser lowercases option names; decouple reads them
        # case-insensitively, so compare them in their environment spelling.
        return {str(name).upper(): "" for name in names}
    return {}


def retired_env_var_replacements(
    environ: Mapping[str, str] | None = None,
    *,
    base_dir: str | os.PathLike[str] | None = None,
) -> dict[str, str]:
    """Return every retired name that is present, with its replacement.

    ``environ`` defaults to the process environment.  When *base_dir* names
    the project root, the configuration file ``python-decouple`` reads is
    read too, because decouple reads it for a current name.  Presence is the
    trigger, so an empty or whitespace-only value is refused as well: the
    leftover name is what the operator must delete.  Names retired without a
    successor are not included here; they are reported by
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

    The purge-journal names are the core set: the file journal is retired, so
    the operator deletes the name instead of renaming it.  A module manifest
    may declare the same for its own retired setting; its message is the fix.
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
    if not candidates:
        return candidates
    module_retired = _module_retired_settings()
    for name in list(candidates):
        module_entry = module_retired.get(name)
        if module_entry is not None:
            # The module's rename map is authoritative for its own name: the
            # prefix rewrite would say ``QS_MODE`` where orgs reads
            # ``QS_ORGS_MODE``, and a removed setting has no successor at all.
            candidates[name] = module_entry[0]
    return candidates


def _retired_name_detail(
    name: str,
    replacement: str | None,
    module_retired: Mapping[str, tuple[str | None, str]],
) -> str:
    """Return the operator fix for one refused name."""
    if replacement is not None:
        return f"  - {name} is retired; set {replacement} and delete the old name."
    module_entry = module_retired.get(name)
    if module_entry is not None:
        return f"  - {module_entry[1]}"
    return (
        f"  - {name} is retired; purge history lives in the database, "
        "so delete the old name."
    )


def require_no_retired_env_vars(
    base_dir: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> None:
    """Refuse a leftover retired QuickScale environment name.

    Generated ``settings/base.py`` calls this immediately after it defines
    ``BASE_DIR``.  A project that still sets a retired ``QUICKSCALE_*`` or
    unprefixed ``RUNTIME_*`` name, in the process environment or the
    configuration file ``python-decouple`` reads, fails at settings load in
    every Django process and is told the ``QS_*`` name to set instead; a
    module-declared rename uses the module's own replacement, and a setting
    its manifest retires without a successor is refused with that manifest's
    removal message.  A retired purge-journal name fails the same way and
    names the database history that replaced the file journal, so the
    operator deletes it.  Values are never read, copied or logged.
    ``DATABASE_URL`` is the one platform-provided name and is never refused.
    A retired module setting is also refused by that module's own generic
    settings check.

    Raises:
        ImproperlyConfigured: when any retired name is present.  This is the
            shared contract error; the Django settings facade re-raises it as
            Django's own exception.
    """
    candidates = _retired_env_var_candidates(environ, base_dir=base_dir)
    if not candidates:
        return
    module_retired = _module_retired_settings()
    details = "\n".join(
        _retired_name_detail(name, replacement, module_retired)
        for name, replacement in sorted(candidates.items())
    )
    raise ImproperlyConfigured(
        "Retired QuickScale environment variables are still set. There is no "
        "fallback read:\n" + details
    )
