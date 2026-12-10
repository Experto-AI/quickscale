"""Per-module extension classes selected by a dotted-path setting.

A module's behavior extension is a class named by the module's own
``module.yml``.  The manifest declares the option whose ``django_setting`` is
``QS_<MODULE>_EXTENSION`` and whose default is the module's extension class;
a project overrides that setting with a subclass dotted path.  This module is
the one runtime path modules use to obtain the instance:

* :func:`get_extension` reads ``settings.QS_<MODULE>_EXTENSION``, imports the
  configured class, requires it to subclass the manifest-declared default
  class, and caches one instance per module.  The cache is cleared on Django's
  ``setting_changed`` signal, so ``override_settings`` swaps the instance and
  a project that reloads settings never serves a stale class.
* :func:`check_extensions` is the system check itself.  It validates every
  module whose ``MODULE_SETTINGS_SCHEMA`` declares an extension setting, so an
  unimportable path or a non-subclass is reported with the setting, the
  module, and the expected base class.
* :func:`register_extension_check` wires that check through the shared
  ``register_module_checks`` seam.  A module that ships an extension calls it
  from ``ready()``, so the check runs eagerly at startup (a WSGI process
  refuses a bad extension too) and stays registered for ``manage.py check``.

The helper imports Django, so the ``quickscale_core.runtime`` facade serves it
lazily and a CLI ``plan``/``apply`` process that never resolves an extension
never imports the setting, signal, and check surfaces.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.core.checks import CheckMessage, Error
from django.core.exceptions import ImproperlyConfigured
from django.test.signals import setting_changed
from django.utils.module_loading import import_string

from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback
from quickscale_core.manifest.loader_errors import ManifestError
from quickscale_core.runtime.conventions import register_module_checks

#: The system-check id an invalid extension configuration reports.
_INVALID_EXTENSION_ID = "quickscale_extensions.E001"

#: One resolved extension instance per module name.
_instances: dict[str, Any] = {}


def _setting_name(module: str) -> str:
    """Return the Django setting that selects *module*'s extension class."""
    return f"QS_{module.upper()}_EXTENSION"


def _validate_module_name(module: object) -> str:
    """Return *module* as the package-level name the setting is derived from."""
    if not isinstance(module, str) or not module.strip():
        raise ValueError("get_extension() requires a non-empty module name.")
    return module.strip()


def _declared_default_path(module: str) -> str:
    """Return the extension-class path *module* declares in its ``module.yml``.

    The manifest owns the default: the mutable option whose ``django_setting``
    is ``QS_<MODULE>_EXTENSION`` carries the module's own class as its default.
    A module without that declaration has no extension contract to resolve, so
    the request fails closed instead of guessing a package path.
    """
    setting_name = _setting_name(module)
    manifest = load_module_manifest_with_fallback(module)
    for option in manifest.mutable_options.values():
        if option.django_setting != setting_name:
            continue
        default = option.default
        if isinstance(default, str) and default:
            return default
        raise ImproperlyConfigured(
            f"Module {module!r} declares {setting_name} with a default that is "
            f"not a dotted-path string: {default!r}."
        )
    raise ImproperlyConfigured(
        f"Module {module!r} does not declare a {setting_name} option in its "
        "module.yml, so it has no default extension class."
    )


def _import_extension(path: object, *, module: str, setting_name: str) -> type[Any]:
    """Import and return the class *path* names, refusing anything else."""
    if not isinstance(path, str) or not path:
        raise ImproperlyConfigured(
            f"{setting_name} for module {module!r} must be a dotted path string; "
            f"got {path!r}."
        )
    try:
        extension_class = import_string(path)
    except ImportError as exc:
        raise ImproperlyConfigured(
            f"{setting_name} for module {module!r} names an unimportable "
            f"extension {path!r}: {exc}"
        ) from exc
    if not isinstance(extension_class, type):
        raise ImproperlyConfigured(
            f"{setting_name} for module {module!r} must name a class; "
            f"{path!r} names {type(extension_class).__name__}."
        )
    return extension_class


def _resolve_extension_class(module: str) -> type[Any]:
    """Return *module*'s configured extension class after validating its base.

    The manifest default is imported even when the project overrides the
    setting: the override's contract is that it subclasses that declared
    class, and a bad default is a module defect the check must report rather
    than mask behind a project override.
    """
    setting_name = _setting_name(module)
    default_path = _declared_default_path(module)
    default_class = _import_extension(
        default_path, module=module, setting_name=setting_name
    )
    configured_path = getattr(settings, setting_name, default_path)
    configured_class = _import_extension(
        configured_path, module=module, setting_name=setting_name
    )
    if not issubclass(configured_class, default_class):
        raise ImproperlyConfigured(
            f"{setting_name} for module {module!r} must name a subclass of the "
            f"declared default {default_path!r}; got {configured_path!r}."
        )
    return configured_class


def get_extension(module: str) -> Any:
    """Return the cached instance of *module*'s configured extension class.

    The class is read from ``settings.QS_<MODULE>_EXTENSION`` and defaulted
    from the module's own ``module.yml``.  It must subclass that declared
    default; a project overrides behavior by naming a subclass.  One instance
    is created per module and reused until the setting changes.

    Args:
        module: The module name as its package uses it (for example
            ``"notifications"``).

    Returns:
        The module's resolved extension instance.

    Raises:
        ValueError: when *module* is not a non-empty string.
        ImproperlyConfigured: when the module declares no extension option,
            the setting or the manifest default is not an importable class
            path, or the configured class does not subclass the default.
    """
    module = _validate_module_name(module)
    if module not in _instances:
        _instances[module] = _resolve_extension_class(module)()
    return _instances[module]


def _clear_extension_cache(*, setting: str | None = None, **kwargs: object) -> None:
    """Drop cached instances when *setting* changes, or all of them for ``None``.

    Connected to Django's ``setting_changed`` signal.  A changed setting
    invalidates only the module it selects; a full settings clear (``setting``
    is ``None``) drops every cached instance.
    """
    if setting is None:
        _instances.clear()
        return
    for module in tuple(_instances):
        if setting == _setting_name(module):
            del _instances[module]


setting_changed.connect(
    _clear_extension_cache, dispatch_uid="quickscale_core_extension_cache"
)


def _modules_declaring_extension() -> list[str]:
    """Return the modules whose settings schema declares their extension setting.

    ``quickscale apply`` writes ``MODULE_SETTINGS_SCHEMA`` for every installed
    module, so it is the project's inventory of settings that must be valid.
    A project without the schema has no declared module settings to check.
    """
    schema = getattr(settings, "MODULE_SETTINGS_SCHEMA", None)
    if not isinstance(schema, Mapping):
        return []
    modules: list[str] = []
    for module, entries in schema.items():
        if not isinstance(module, str) or not isinstance(entries, Mapping):
            continue
        setting_name = _setting_name(module)
        if any(
            isinstance(entry, Mapping) and entry.get("setting") == setting_name
            for entry in entries.values()
        ):
            modules.append(module)
    return sorted(modules)


def check_extensions(
    _app_configs: object = None, **kwargs: object
) -> list[CheckMessage]:
    """Return one error per module whose extension configuration is invalid.

    The shared runner calls this eagerly from a module's ``ready()`` and
    registers it as a system check; the project's ``MODULE_SETTINGS_SCHEMA``
    already names every module that declares an extension setting, so the
    protocol's ``app_configs`` argument is not consulted.
    """
    errors: list[CheckMessage] = []
    for module in _modules_declaring_extension():
        try:
            _resolve_extension_class(module)
        except (ImproperlyConfigured, ManifestError) as exc:
            errors.append(Error(str(exc), id=_INVALID_EXTENSION_ID))
    return errors


def register_extension_check(app_config: AppConfig) -> None:
    """Run the extension check eagerly and register it for *app_config*.

    A module that ships an extension class calls this from its ``ready()``.
    The shared runner executes the check in every process and registers the
    same callable as a system check tagged with *app_config*'s label, so a bad
    dotted path or a non-subclass refuses startup everywhere, not only in
    ``manage.py check``.
    """
    register_module_checks(app_config, [check_extensions])
