"""Controls for the ordinary Storage scalar-read guard."""

from dataclasses import replace
from pathlib import Path

import pytest

from scripts import check_module_conventions as checker


@pytest.mark.parametrize(
    ("path", "read", "setting", "wrapper", "count"),
    [
        ("services.py", "return {}", "QS_STORAGE_ENABLED", "bool", 1),
        ("checks.py", "if not {}:", "QS_STORAGE_ENABLED", "bool", 1),
        ("services.py", "public_base_url={},", "QS_STORAGE_PUBLIC_BASE_URL", "str", 1),
        ("services.py", "media_url={},", "MEDIA_URL", "str", 2),
    ],
)
def test_storage_rejects_wrapped_scalar_reads(
    path: str, read: str, setting: str, wrapper: str, count: int
) -> None:
    """Reject the old casts without banning the adapter-owned suffix read."""
    corpus = checker.load_corpus(Path(__file__).resolve().parents[2])
    storage = next(module for module in corpus.modules if module.name == "storage")
    scoped = replace(corpus, modules=(storage,))
    direct_read = read.format(f"settings.{setting}")
    wrapped_read = read.format(f"{wrapper}(settings.{setting})")
    source = storage.files[path]
    assert source.count(direct_read) + source.count(wrapped_read) == count
    wrapped = replace(
        storage, files={**storage.files, path: source.replace(direct_read, wrapped_read)}
    )

    violations = checker.rule_3_settings_reads(replace(scoped, modules=(wrapped,)))
    assert (
        sum(
            violation.startswith(f"rule 3: storage: {path}:")
            and violation.endswith(f"coerces {setting} with {wrapper}()")
            for violation in violations
        )
        == count
    )
    assert checker.rule_3_settings_reads(scoped) == []
