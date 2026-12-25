"""Controls for the ordinary Backups flag-read guard."""

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker


@pytest.mark.parametrize("filename", ["checks.py", "services.py"])
def test_backups_flag_reader_rejects_scalar_coercion(filename: str) -> None:
    """Accept the shipped reader and reject the same reader with its flag wrapped."""
    corpus = checker.load_corpus(Path(__file__).resolve().parents[2])
    backups = next(module for module in corpus.modules if module.name == "backups")
    scoped = replace(corpus, modules=(backups,))
    assert checker.rule_3_settings_reads(scoped) == []

    setting = "settings.QS_BACKUPS_ENABLED"
    source = backups.files[filename]
    assert setting in source
    wrapped = replace(
        backups, files={**backups.files, filename: source.replace(setting, f"bool({setting})")}
    )
    violations = checker.rule_3_settings_reads(replace(scoped, modules=(wrapped,)))
    assert any(
        violation.startswith(f"rule 3: backups: {filename}:")
        and violation.endswith("coerces QS_BACKUPS_ENABLED with bool()")
        for violation in violations
    )
