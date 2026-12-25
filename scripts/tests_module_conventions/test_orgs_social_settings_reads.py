"""Controls for the ordinary Orgs and Social flag-read guard."""

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker


@pytest.mark.parametrize(
    ("name", "setting"), [("orgs", "QS_ORGS_ENABLED"), ("social", "QS_SOCIAL_ENABLED")]
)
def test_enabled_reader_rejects_scalar_coercion(name: str, setting: str) -> None:
    """Reject the old wrapper while accepting the shipped readers."""
    corpus = checker.load_corpus(Path(__file__).resolve().parents[2])
    module = next(module for module in corpus.modules if module.name == name)
    path = "services.py"
    read = f"return settings.{setting}"
    wrapped_read = f"return bool(settings.{setting})"
    source = module.files[path]
    assert source.count(read) + source.count(wrapped_read) == 1
    wrapped = replace(module, files={**module.files, path: source.replace(read, wrapped_read)})
    violations = checker.rule_3_settings_reads(replace(corpus, modules=(wrapped,)))
    assert any(
        violation.startswith(f"rule 3: {name}: {path}:")
        and violation.endswith(f"coerces {setting} with bool()")
        for violation in violations
    )
    assert checker.rule_3_settings_reads(replace(corpus, modules=(module,))) == []
