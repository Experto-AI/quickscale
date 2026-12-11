"""Django form rendering on the QuickScale UI kit.

Set ``FORM_RENDERER = "quickscale_ui.forms.QuickScaleFormRenderer"`` in a
project's settings, and every form rendered through Django's form API comes out
on the kit's component classes: ``{{ form }}``, ``{{ field }}`` and allauth's
``{{ form.as_p }}`` use the templates under ``templates/django/forms/``, while
Django's built-in templates fill in the widgets and parts the kit does not
override.

The renderer owns its template engine instead of borrowing the project engine,
so a form renders identically with or without a project-configured template
engine and with no extra project setup.  ``QuickScaleBoundField`` adds the kit
control class to each widget at render time; a caller-supplied ``class`` is kept
after the kit class.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import django.forms
from django.forms.boundfield import BoundField
from django.forms.renderers import DjangoTemplates as DjangoTemplatesRenderer
from django.forms.widgets import (
    CheckboxInput,
    CheckboxSelectMultiple,
    HiddenInput,
    MultiWidget,
    RadioSelect,
    Select,
    SelectDateWidget,
    Textarea,
)
from django.utils.functional import cached_property

PACKAGE_ROOT = Path(__file__).resolve().parent
KIT_TEMPLATE_DIR = PACKAGE_ROOT / "templates"
DJANGO_FORMS_TEMPLATE_DIR = Path(django.forms.__file__).resolve().parent / "templates"


def kit_control_class(widget: Any) -> str:
    """Return the kit class a Django form widget renders, or an empty string.

    Hidden controls are not styled.  A multi-widget inherits the class its
    subwidgets share, so a split date/time field styles both inputs and a
    select-date field styles all three selects; a multi-widget mixing control
    kinds renders unstyled rather than applying one part's class to another.
    """
    if isinstance(widget, HiddenInput):
        return ""
    if isinstance(widget, CheckboxInput):
        return "qs-checkbox"
    # CheckboxSelectMultiple subclasses RadioSelect in Django, so it must be
    # tested first.
    if isinstance(widget, CheckboxSelectMultiple):
        return "qs-checkbox"
    if isinstance(widget, RadioSelect):
        return "qs-radio"
    if isinstance(widget, (Select, SelectDateWidget)):
        return "qs-select"
    if isinstance(widget, Textarea):
        return "qs-textarea"
    if isinstance(widget, MultiWidget):
        subclasses = {kit_control_class(subwidget) for subwidget in widget.widgets}
        subclasses.discard("")
        return subclasses.pop() if len(subclasses) == 1 else ""
    return "qs-input"


class QuickScaleBoundField(BoundField):
    """A bound field that adds the kit control class to its widget."""

    def build_widget_attrs(
        self,
        attrs: dict[str, Any],
        widget: Any = None,
    ) -> dict[str, Any]:
        """Return the widget attributes with the kit control class merged in.

        The renderer's class leads, so a caller-provided class cannot replace
        it; both names remain on the control.
        """
        widget = widget or self.field.widget
        build_attrs = super().build_widget_attrs(attrs, widget)
        control_class = kit_control_class(widget)
        if control_class:
            existing = build_attrs.get("class") or widget.attrs.get("class", "")
            classes = [control_class, *str(existing).split()]
            build_attrs["class"] = " ".join(dict.fromkeys(classes))
        return build_attrs


class QuickScaleFormRenderer(DjangoTemplatesRenderer):
    """Render Django forms with the QuickScale UI kit field templates."""

    bound_field_class = QuickScaleBoundField

    @cached_property
    def engine(self) -> Any:
        """Return the template engine: kit templates first, Django's second."""
        return self.backend(
            {
                "APP_DIRS": True,
                "DIRS": [KIT_TEMPLATE_DIR, DJANGO_FORMS_TEMPLATE_DIR],
                "NAME": "quickscaleforms",
                "OPTIONS": {},
            }
        )
