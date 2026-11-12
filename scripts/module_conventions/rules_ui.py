"""
Rule 51's module UI contract checks (SA393 (b)).

A module template renders kit components only through the kit's ``qs_<component>``
tags, a module stylesheet carries content styling only, and every shipped
manifest declares the kit contract its templates render against.  The kit class
inventory and the supported contract set are read from their shipped
authorities rather than restated here: the class names from the kit stylesheet
the theme imports, the contract values from :mod:`quickscale_core.manifest.schema`.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from quickscale_core.manifest.schema import SUPPORTED_UI_CONTRACTS
from scripts.module_conventions.core import ALLOWED_TEMPLATE_DIRS, Corpus, Module, module_stems

#: The kit stylesheet the generated theme imports, keyed as the corpus stores a
#: shipped product file.  Its class selectors are the rule's class inventory.
KIT_STYLESHEET = "quickscale_ui/src/quickscale_ui/static/quickscale_ui/css/quickscale_ui.css"

#: Content-only module stylesheets the convention accepts, keyed by module name
#: and by the package-relative path below ``static/<module stem>/``.  The design
#: system allows a module stylesheet that carries content styling only (the
#: blog's rendered-Markdown prose); every other module stylesheet is component
#: or page chrome.  The stems are matched in both the ``quickscale_`` and ``qs_``
#: spellings, so the naming migration moves the path without changing this table.
UI_CONTENT_STYLESHEETS: Mapping[str, tuple[str, ...]] = {
    "blog": ("css/prose.css",),
}

_CLASS_ATTRIBUTE = re.compile(r"""(?is)\bclass\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_KIT_CLASS_SELECTOR = re.compile(r"\.(qs-[a-z0-9-]+)")
_KIT_CLASS_TOKEN = re.compile(r"(?<![\w-])(qs-[a-z0-9-]+)(?![\w-])")


def _kit_classes(corpus: Corpus) -> set[str]:
    """Return the kit's component class names read from the shipped stylesheet."""
    stylesheet = corpus.product_files.get(KIT_STYLESHEET)
    if stylesheet is None:
        return set()
    return set(_KIT_CLASS_SELECTOR.findall(stylesheet))


def _ui_contract_violations(module: Module) -> list[str]:
    """Return rule 51's manifest-contract violations for one module."""
    value = module.manifest.get("ui_contract")
    if value is None:
        return [
            f"rule 51: {module.name}: manifest does not declare 'ui_contract: v1' beside 'version'"
        ]
    if not isinstance(value, str) or value not in SUPPORTED_UI_CONTRACTS:
        supported = ", ".join(sorted(SUPPORTED_UI_CONTRACTS))
        return [
            f"rule 51: {module.name}: manifest declares unsupported ui_contract {value!r} "
            f"(this release supports: {supported})"
        ]
    return []


def _module_stylesheet_violations(module: Module) -> list[str]:
    """Return rule 51's unlisted-module-stylesheet violations."""
    stems = module_stems(module.name)
    allowed = UI_CONTENT_STYLESHEETS.get(module.name, ())
    violations: list[str] = []
    for rel in module.files:
        if not rel.startswith("static/") or not rel.endswith(".css"):
            continue
        parts = rel.split("/")
        if len(parts) < 3 or parts[1] not in stems:
            violations.append(
                f"rule 51: {module.name}: {rel}: module stylesheet is not a listed "
                "content stylesheet"
            )
            continue
        if "/".join(parts[2:]) not in allowed:
            violations.append(
                f"rule 51: {module.name}: {rel}: module stylesheet is not a listed "
                "content stylesheet"
            )
    return violations


def _template_class_violations(module: Module, kit_classes: set[str]) -> list[str]:
    """Return rule 51's direct-kit-class violations in a module's templates."""
    violations: list[str] = []
    for rel, text in module.files.items():
        if not rel.startswith("templates/") or not rel.endswith(".html"):
            continue
        parts = rel.split("/")[1:-1]
        if any(part in ALLOWED_TEMPLATE_DIRS for part in parts):
            continue
        for match in _CLASS_ATTRIBUTE.finditer(text):
            value = match.group(1) if match.group(1) is not None else match.group(2)
            for token in _KIT_CLASS_TOKEN.findall(value):
                if token in kit_classes:
                    violations.append(
                        f"rule 51: {module.name}: {rel}: class attribute writes kit class "
                        f"{token!r}; render the component through its qs_ tag"
                    )
    return violations


def rule_51_module_ui(corpus: Corpus) -> list[str]:
    """Return every module UI contract violation in *corpus*."""
    kit_classes = _kit_classes(corpus)
    violations: list[str] = []
    if not kit_classes:
        violations.append(
            f"rule 51: the kit stylesheet {KIT_STYLESHEET} is missing from the corpus"
        )
    for module in corpus.modules:
        violations.extend(_ui_contract_violations(module))
        violations.extend(_module_stylesheet_violations(module))
        if kit_classes:
            violations.extend(_template_class_violations(module, kit_classes))
    return violations
