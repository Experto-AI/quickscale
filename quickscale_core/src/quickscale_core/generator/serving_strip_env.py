"""The module-declared names the generated serving launcher strips.

The generated ``start.sh``, ``README.md`` and ``OPERATIONS.md`` name the
privileged maintenance credentials the serving process must not inherit.  Core
owns only the platform-injected URLs; each module declares its own names in
``module.yml``'s ``project_blocks.serving_strip_env`` list, so a new maintenance
credential or a rename reaches the generated project from the module manifest
instead of from a core template edit.

Generation renders the block for the whole shipped module set rather than the
selected one: the strip is a serving-process safety boundary, so a project that
embeds the module later still has the names in the launcher it generated.  The
rendered ``start.sh`` block stays byte-identical to the earlier core-owned
literal block, so a project that already adopted it keeps its content check
passing.
"""

from __future__ import annotations

from collections.abc import Iterable

from quickscale_core.contracts.module_discovery import release_module_inventory
from quickscale_core.contracts.resolvers import load_release_module_manifest

__all__ = [
    "CORE_SERVING_STRIP_ENV_VARS",
    "serving_strip_env_names",
    "serving_strip_env_template_context",
]

#: The platform-injected URLs the serving launcher always removes.  They are
#: core-owned names, not module declarations, so they stay outside a manifest.
CORE_SERVING_STRIP_ENV_VARS: tuple[str, ...] = (
    "DATABASE_URL",
    "DATABASE_PUBLIC_URL",
)


def _module_names(module_names: Iterable[str] | None) -> list[str]:
    """Return the module names in deterministic order.

    ``None`` is the fail-hard release inventory, not the embedded runtime
    subset: the launcher must carry a shipped module's declaration even when
    the calling process points manifest discovery at a project that does not
    install it, and an incomplete release source must refuse rather than
    silently omit a credential.
    """
    names = release_module_inventory() if module_names is None else list(module_names)
    return sorted(dict.fromkeys(names))


def serving_strip_env_names(
    module_names: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Return the environment names the serving launcher removes.

    The core-owned platform URLs come first, then each module's declared
    ``project_blocks.serving_strip_env`` entries in module-name and declaration
    order.  A duplicate declaration contributes once, so two modules naming the
    same credential still produce one ``unset`` line.

    Args:
        module_names: The modules whose declarations are read; ``None`` means
            the whole shipped module set, and an empty iterable means no
            module.

    Returns:
        The ordered environment-variable names.
    """
    names = list(CORE_SERVING_STRIP_ENV_VARS)
    for module_name in _module_names(module_names):
        manifest = load_release_module_manifest(module_name)
        blocks = manifest.project_blocks
        if blocks is None:
            continue
        for name in blocks.serving_strip_env:
            if name not in names:
                names.append(name)
    return tuple(names)


def _render_commands(names: Iterable[str]) -> str:
    """Return one ``unset`` command per environment name."""
    return "\n".join(f"unset {name}" for name in names)


def _render_display(names: Iterable[str]) -> str:
    """Return a Markdown list of module-declared names, or an empty string."""
    entries = [f"`{name}`" for name in names]
    if not entries:
        return ""
    if len(entries) == 1:
        return entries[0]
    return ", ".join(entries[:-1]) + " and " + entries[-1]


def serving_strip_env_template_context(
    module_names: Iterable[str] | None = None,
) -> dict[str, str]:
    """Return the two template values the generated files render.

    ``serving_strip_env_commands`` is the shell block ``start.sh`` emits;
    ``serving_strip_env_display`` is the Markdown list of module-declared names
    the user-owned guides append after the core-owned platform URLs.  Both are
    empty-safe: a project with no module declarations still strips the platform
    URLs and the guides still name them.
    """
    names = serving_strip_env_names(module_names)
    declared = tuple(name for name in names if name not in CORE_SERVING_STRIP_ENV_VARS)
    return {
        "serving_strip_env_commands": _render_commands(names),
        "serving_strip_env_display": _render_display(declared),
    }
