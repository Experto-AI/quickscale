"""Controls for the ordinary CRM and Forms flag-read guard."""

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker


@pytest.mark.parametrize(
    ("name", "setting"), [("crm", "QS_CRM_ENABLED"), ("forms", "QS_FORMS_ENABLED")]
)
def test_enabled_reader_rejects_scalar_coercion(name: str, setting: str) -> None:
    """Accept the shipped reader and reject the same reader with its flag wrapped."""
    corpus = checker.load_corpus(Path(__file__).resolve().parents[2])
    module = next(module for module in corpus.modules if module.name == name)
    scoped = replace(corpus, modules=(module,))
    assert checker.rule_3_settings_reads(scoped) == []

    read = f"settings.{setting}"
    source = module.files["services.py"]
    assert read in source
    wrapped = replace(
        module, files={**module.files, "services.py": source.replace(read, f"bool({read})")}
    )
    violations = checker.rule_3_settings_reads(replace(scoped, modules=(wrapped,)))
    assert any(
        violation.startswith(f"rule 3: {name}: services.py:")
        and violation.endswith(f"coerces {setting} with bool()")
        for violation in violations
    )
