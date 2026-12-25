"""Controls for the ordinary Listings and Notifications flag-read guard."""

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker


@pytest.mark.parametrize(
    ("name", "path", "setting"),
    [
        ("listings", "services.py", "QS_LISTINGS_ENABLED"),
        ("notifications", "_settings.py", "QS_NOTIFICATIONS_ENABLED"),
    ],
)
def test_enabled_reader_rejects_scalar_coercion(name: str, path: str, setting: str) -> None:
    """Accept the shipped reader and reject wrapping its ordinary flag read."""
    corpus = checker.load_corpus(Path(__file__).resolve().parents[2])
    module = next(module for module in corpus.modules if module.name == name)
    scoped = replace(corpus, modules=(module,))
    assert checker.rule_3_settings_reads(scoped) == []

    read = f"return settings.{setting}"
    source = module.files[path]
    assert source.count(read) == 1
    wrapped = replace(
        module,
        files={**module.files, path: source.replace(read, f"return bool(settings.{setting})")},
    )
    violations = checker.rule_3_settings_reads(replace(scoped, modules=(wrapped,)))
    assert any(
        violation.startswith(f"rule 3: {name}: {path}:")
        and violation.endswith(f"coerces {setting} with bool()")
        for violation in violations
    )
