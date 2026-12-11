"""Control cases for the extension-surface rule (Module Conventions rule 52)."""

from __future__ import annotations

from dataclasses import replace

from scripts import check_module_conventions as checker
from scripts.tests_module_conventions._support import (
    _golden_module,
    _violations,
    _with_files,
)


def _with_surfaces(module, surfaces):
    """Replace a module's manifest extension-surface declaration."""
    return replace(module, manifest={**module.manifest, "extension_surfaces": surfaces})


def _without_surfaces(module):
    """Remove the declaration from a module's manifest."""
    manifest = dict(module.manifest)
    manifest.pop("extension_surfaces", None)
    return replace(module, manifest=manifest)


def _with_structured_answer(module, answer: str):
    """Replace the README's Structured extension points answer."""
    readme = module.root_files["README.md"]
    head, marker, _ = readme.partition("### Structured extension points")
    assert marker, "golden fixture README has no Structured extension points heading"
    return replace(
        module,
        root_files={
            **module.root_files,
            "README.md": f"{head}{marker}\n{answer}\n",
        },
    )


def test_golden_extension_surfaces_pass() -> None:
    assert _violations(checker.rule_52_extension_surfaces, _golden_module()) == []


def test_declaration_is_required() -> None:
    module = _without_surfaces(_golden_module())
    assert _violations(checker.rule_52_extension_surfaces, module) == [
        "rule 52: demo: manifest declares no extension_surfaces"
    ]


def test_unknown_value_is_refused() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "base_classes", "hooks"])
    assert any(
        "'hooks' is not one of" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_missing_settings_is_refused() -> None:
    module = _with_surfaces(_golden_module(), ["templates"])
    assert any(
        "omits 'settings'" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_non_list_declaration_is_refused() -> None:
    module = _with_surfaces(_golden_module(), "settings")
    assert any(
        "must be a list" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_repeated_value_is_refused() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "templates"])
    assert any(
        "repeats 'templates'" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_signals_declaration_needs_signals_file() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "base_classes", "signals"])
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and signals.",
    )
    assert any(
        "declares signals but ships no signals.py" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_signals_file_needs_declaration() -> None:
    module = _with_files(
        _golden_module(),
        **{
            "signals.py": (
                "from django.dispatch import Signal\n\norganization_created = Signal()\n"
            )
        },
    )
    assert any(
        "ships signals.py without declaring signals" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_signals_declaration_with_signal_passes() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "base_classes", "signals"])
    module = _with_files(
        module,
        **{
            "signals.py": (
                "from django.dispatch import Signal\n\norganization_created = Signal()\n"
            )
        },
    )
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and the `organization_created` signal.",
    )
    assert _violations(checker.rule_52_extension_surfaces, module) == []


def test_signals_file_without_a_signal_is_refused() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "base_classes", "signals"])
    module = _with_files(module, **{"signals.py": "VALUE = 1\n"})
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and signals.",
    )
    assert any(
        "signals.py defines no Signal" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_extension_class_declaration_needs_extension_file() -> None:
    module = _with_surfaces(
        _golden_module(), ["settings", "templates", "base_classes", "extension_class"]
    )
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and the extension class.",
    )
    assert any(
        "declares extension_class but ships no extension.py" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_extension_file_needs_declaration() -> None:
    module = _with_files(
        _golden_module(),
        **{"extension.py": "class DemoExtension:\n    pass\n"},
    )
    assert any(
        "ships extension.py without declaring extension_class" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_extension_file_needs_the_named_class() -> None:
    module = _with_surfaces(
        _golden_module(), ["settings", "templates", "base_classes", "extension_class"]
    )
    module = _with_files(module, **{"extension.py": "class OtherExtension:\n    pass\n"})
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and the extension class.",
    )
    assert any(
        "extension.py does not define DemoExtension" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_extension_class_declaration_with_class_passes() -> None:
    module = _with_surfaces(
        _golden_module(), ["settings", "templates", "base_classes", "extension_class"]
    )
    module = _with_files(module, **{"extension.py": "class DemoExtension:\n    pass\n"})
    module = _with_structured_answer(
        module,
        "Settings, project template overrides under `templates/quickscale_demo/`, "
        "base classes, and the extension class.",
    )
    assert _violations(checker.rule_52_extension_surfaces, module) == []


def test_templates_declaration_needs_the_module_template_directory() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates"])
    module = replace(
        module,
        files={
            relative: text
            for relative, text in module.files.items()
            if not relative.startswith("templates/")
        },
    )
    assert any(
        "declares templates but ships no templates/quickscale_demo/" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_module_template_directory_needs_declaration() -> None:
    module = _with_surfaces(_golden_module(), ["settings"])
    assert any(
        "ships templates without declaring templates" in violation
        for violation in _violations(checker.rule_52_extension_surfaces, module)
    )


def test_singular_base_class_is_named() -> None:
    module = _with_structured_answer(
        module=_golden_module(),
        answer="Settings, template overrides, and the admin base class.",
    )
    assert _violations(checker.rule_52_extension_surfaces, module) == []


def test_structured_extension_points_must_name_every_surface() -> None:
    module = _with_structured_answer(module=_golden_module(), answer="Settings only.")
    violations = _violations(checker.rule_52_extension_surfaces, module)
    assert any("does not name 'templates'" in violation for violation in violations)
    assert any("does not name 'base_classes'" in violation for violation in violations)
    assert not any("does not name 'settings'" in violation for violation in violations)


def test_unknown_value_cannot_hide_a_valid_surface() -> None:
    module = _with_surfaces(_golden_module(), ["settings", "templates", "base_classes", "bogus"])
    violations = _violations(checker.rule_52_extension_surfaces, module)
    assert len(violations) == 1
    assert "'bogus'" in violations[0]


def test_sender_template_key_does_not_name_the_templates_surface() -> None:
    """A sender's "template key" is not the module's template override surface."""
    module = _with_structured_answer(
        module=_golden_module(),
        answer="Settings and the sender's template key (`quickscale_demo.purpose`).",
    )
    violations = _violations(checker.rule_52_extension_surfaces, module)
    assert any("does not name 'templates'" in violation for violation in violations)


def test_another_modules_override_path_does_not_name_the_templates_surface() -> None:
    module = _with_structured_answer(
        module=_golden_module(),
        answer="Settings, base classes, and overrides under `templates/quickscale_other/`.",
    )
    violations = _violations(checker.rule_52_extension_surfaces, module)
    assert any("does not name 'templates'" in violation for violation in violations)
