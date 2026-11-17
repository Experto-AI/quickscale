"""Dark-mode toggle tag for ``qs_ui`` (SA392)."""

from __future__ import annotations

from django.utils.safestring import SafeString

from quickscale_ui.templatetags._core import (
    _attribute_markup,
    _nonempty,
    _render,
    register,
)


@register.simple_tag
def qs_theme_toggle(label: str = "Toggle dark mode", attrs: str = "") -> SafeString:
    """Render the kit's light/dark toggle button.

    The button's ``qsThemeToggle`` Alpine component reads and writes the same
    ``localStorage`` key as the pre-paint bootstrap in ``{% qs_shell_head %}``
    and ``{% qs_head %}``, so the ``dark`` class it toggles survives the next
    page load.  Pass a translated ``label`` to localize the accessible name.
    """
    return _render(
        "qs_ui/theme_toggle.html",
        label=_nonempty(label, tag="qs_theme_toggle", parameter="label"),
        attributes=_attribute_markup(attrs),
    )
