"""
Extension-surface declaration rule.

Rule 52 keeps a module's ``extension_surfaces`` declaration, its README's
``### Structured extension points`` answer, and the files it actually ships in
agreement.  The declaration is the manifest's closed-vocabulary statement of
which extension mechanisms the module supports; the check exists so a surface
cannot be claimed without its documented answer or its file, and a shipped
extension file cannot go undeclared.
"""

from __future__ import annotations

import ast
import re

from scripts.module_conventions._docs_readme import _readme_sections, _subsections
from scripts.module_conventions.core import Corpus, Module, module_stems

#: Rule 52's closed vocabulary, in the order the manifest documents it.
EXTENSION_SURFACES = (
    "settings",
    "templates",
    "base_classes",
    "extension_class",
    "signals",
)

#: Every module supports configurable settings.
REQUIRED_EXTENSION_SURFACE = "settings"

#: How each value is named in a README's Structured extension points answer.
#: ``base_classes`` accepts the subclassing prose the shipped READMEs use; the
#: other three use their own name. ``templates`` is checked separately because
#: its answer must name the module's project override path, not the word
#: "template" (a sender's "template key" is a different mechanism).
_SURFACE_NAMES: dict[str, re.Pattern[str]] = {
    "settings": re.compile(r"\bsettings?\b", re.IGNORECASE),
    "base_classes": re.compile(
        r"\bbase[- ]class(?:es)?\b|\bsubclass(?:es|ed|ing)?\b", re.IGNORECASE
    ),
    "extension_class": re.compile(r"\bextension[- ]class(?:es)?\b", re.IGNORECASE),
    "signals": re.compile(r"\bsignals?\b", re.IGNORECASE),
}

#: How a ``templates`` answer names its surface: the module's project override
#: path, or an explicit template-override/presentation-surface phrase.
_TEMPLATES_SURFACE_PHRASE = re.compile(
    r"\btemplate[- ]overrides?\b|\bpresentation[- ]surfaces?\b", re.IGNORECASE
)

#: The one file that carries a module's extension class.
EXTENSION_FILE = "extension.py"

#: The one file that carries a module's outgoing signals.
SIGNALS_FILE = "signals.py"


def _declared_surfaces(module: Module) -> tuple[list[str], list[str]] | None:
    """
    Return the valid declared surfaces and their declaration findings.

    ``None`` means the manifest declares no list at all, so the per-file and
    per-README checks are skipped and only the absent declaration is reported.
    """
    declared = module.manifest.get("extension_surfaces")
    if declared is None:
        return None
    if not isinstance(declared, list):
        return [], [f"rule 52: {module.name}: extension_surfaces must be a list"]
    surfaces: list[str] = []
    violations: list[str] = []
    for value in declared:
        if not isinstance(value, str) or value not in EXTENSION_SURFACES:
            allowed = ", ".join(EXTENSION_SURFACES)
            violations.append(
                f"rule 52: {module.name}: extension_surfaces value {value!r} "
                f"is not one of: {allowed}"
            )
            continue
        if value in surfaces:
            violations.append(f"rule 52: {module.name}: extension_surfaces repeats {value!r}")
            continue
        surfaces.append(value)
    if REQUIRED_EXTENSION_SURFACE not in surfaces:
        violations.append(
            f"rule 52: {module.name}: extension_surfaces omits {REQUIRED_EXTENSION_SURFACE!r}"
        )
    return surfaces, violations


def _class_names(source: str) -> set[str]:
    """Return every class name defined in a module source file."""
    return {node.name for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ClassDef)}


def _defines_signal(source: str) -> bool:
    """Return whether a source file constructs at least one ``Signal``."""
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        function = node.func
        if isinstance(function, ast.Name) and function.id == "Signal":
            return True
        if isinstance(function, ast.Attribute) and function.attr == "Signal":
            return True
    return False


def _module_template_prefixes(module: Module) -> tuple[str, ...]:
    """Return the accepted ``templates/<app-label>/`` prefixes for a module."""
    return tuple(f"templates/{stem}/" for stem in module_stems(module.name))


def _ships_module_templates(module: Module) -> bool:
    """Return whether the module ships its own ``templates/<app label>/`` tree."""
    prefixes = _module_template_prefixes(module)
    return any(relative.startswith(prefixes) for relative in module.files)


def _extension_class_violations(module: Module, declared: bool) -> list[str]:
    """Rule 52: ``extension_class`` and ``extension.py`` agree."""
    source = module.files.get(EXTENSION_FILE)
    if declared:
        if source is None:
            return [
                f"rule 52: {module.name}: declares extension_class but ships no {EXTENSION_FILE}"
            ]
        expected = f"{module.name.capitalize()}Extension"
        if expected not in _class_names(source):
            return [f"rule 52: {module.name}: {EXTENSION_FILE} does not define {expected}"]
        return []
    if source is not None:
        return [f"rule 52: {module.name}: ships {EXTENSION_FILE} without declaring extension_class"]
    return []


def _signal_violations(module: Module, declared: bool) -> list[str]:
    """Rule 52: ``signals`` and ``signals.py`` agree."""
    source = module.files.get(SIGNALS_FILE)
    if declared:
        if source is None:
            return [f"rule 52: {module.name}: declares signals but ships no {SIGNALS_FILE}"]
        if not _defines_signal(source):
            return [f"rule 52: {module.name}: {SIGNALS_FILE} defines no Signal"]
        return []
    if source is not None:
        return [f"rule 52: {module.name}: ships {SIGNALS_FILE} without declaring signals"]
    return []


def _template_violations(module: Module, declared: bool) -> list[str]:
    """Rule 52: ``templates`` and the module's ``templates/<app label>/`` agree."""
    ships_templates = _ships_module_templates(module)
    if declared and not ships_templates:
        labels = " or ".join(f"templates/{stem}/" for stem in module_stems(module.name))
        return [f"rule 52: {module.name}: declares templates but ships no {labels}"]
    if not declared and ships_templates:
        return [f"rule 52: {module.name}: ships templates without declaring templates"]
    return []


def _structured_extension_points(module: Module) -> str | None:
    """
    Return the README's Structured extension points answer, or ``None``.

    Rule 38 owns a missing Extending section or subsection, so a module with
    no answer reports no naming finding here instead of duplicating it.
    """
    readme = module.root_files.get("README.md")
    if readme is None:
        return None
    extending = _readme_sections(readme).get("Extending", "")
    return _subsections(extending).get("Structured extension points")


def _names_templates_surface(module: Module, answer: str) -> bool:
    """Return whether the answer names the module's project template overrides."""
    stems = "|".join(re.escape(stem) for stem in module_stems(module.name))
    override_path = re.compile(rf"templates/(?:{stems})/")
    return bool(override_path.search(answer) or _TEMPLATES_SURFACE_PHRASE.search(answer))


def _surface_is_named(module: Module, surface: str, answer: str) -> bool:
    """Return whether the README answer names one declared extension surface."""
    if surface == "templates":
        return _names_templates_surface(module, answer)
    return _SURFACE_NAMES[surface].search(answer) is not None


def _readme_violations(module: Module, surfaces: list[str]) -> list[str]:
    """Rule 52: each declared surface is named in the README's answer."""
    answer = _structured_extension_points(module)
    if answer is None:
        return []
    return [
        f"rule 52: {module.name}: Structured extension points does not name {surface!r}"
        for surface in surfaces
        if not _surface_is_named(module, surface, answer)
    ]


def rule_52_extension_surfaces(corpus: Corpus) -> list[str]:
    """Rule 52: each manifest declares extension surfaces that agree with its README and files."""
    violations: list[str] = []
    for module in corpus.modules:
        declaration = _declared_surfaces(module)
        if declaration is None:
            violations.append(f"rule 52: {module.name}: manifest declares no extension_surfaces")
            continue
        surfaces, declaration_violations = declaration
        violations.extend(declaration_violations)
        violations.extend(_extension_class_violations(module, "extension_class" in surfaces))
        violations.extend(_signal_violations(module, "signals" in surfaces))
        violations.extend(_template_violations(module, "templates" in surfaces))
        violations.extend(_readme_violations(module, surfaces))
    return violations
