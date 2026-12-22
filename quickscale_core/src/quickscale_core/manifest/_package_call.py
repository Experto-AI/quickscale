"""The ``package_call`` declaration vocabulary shared by loader and reader.

The loader validates a declared ``package_call`` value with
:func:`package_call_shape_problem`; the contracts reader proves the same
value against a project file.  Keeping the facade/tag constants here gives
both sides one definition without either importing the other.
"""

from __future__ import annotations

#: The facade modules a ``package_call`` Python target may name.  A declared
#: package call is ``<module>.<symbol>`` for one of these modules; any other
#: module is not a verified package call.
PACKAGE_CALL_MODULES = (
    "quickscale_core.runtime.settings",
    "quickscale_ui.settings",
)

#: The template library a ``package_call`` template target names, declared
#: as ``qs_ui.<tag>``.
PACKAGE_CALL_TEMPLATE_LIBRARY = "qs_ui"


def package_call_shape_problem(value: object) -> str | None:
    """Return why *value* is not a ``package_call`` name, or ``None``.

    The declared forms are a facade symbol (``<module>.<symbol>`` for a
    module in :data:`PACKAGE_CALL_MODULES`) and a kit template tag
    (``qs_ui.<tag>``); every segment after the module or library prefix is
    one identifier.  Anything else, including a bare symbol or a deeper
    dotted path, is refused so a declaration can never name an unverified
    call.
    """
    if not isinstance(value, str) or not value:
        return "must be a non-empty string"
    library_prefix = f"{PACKAGE_CALL_TEMPLATE_LIBRARY}."
    if value.startswith(library_prefix):
        if value.removeprefix(library_prefix).isidentifier():
            return None
    else:
        for module in PACKAGE_CALL_MODULES:
            prefix = f"{module}."
            if value.startswith(prefix) and value.removeprefix(prefix).isidentifier():
                return None
    return (
        "must name a facade symbol as '<module>.<symbol>' for one of "
        f"{', '.join(PACKAGE_CALL_MODULES)} or a template tag as "
        f"'{PACKAGE_CALL_TEMPLATE_LIBRARY}.<tag>'"
    )
