"""Control cases for the authoritative-docs retired-reference guard."""

from __future__ import annotations

from pathlib import Path

from scripts.check_module_conventions import docs_reference_violations
from scripts.tests_module_conventions._support import REPO_ROOT

CONVENTIONS = """\
# Module Conventions

**1. Settings names.**
Body.

**2. Identity names.**
Body.

**31. Retired: the React client seam.**
Rule 31 is retired; rule 41 carries module UI paths.

**41. Module UI paths.**
Body.

**52. Extension surfaces.**
Body.
"""


def _write_repo(tmp_path: Path) -> Path:
    """Write a synthetic repository with one **A**-marked clean document."""
    docs = tmp_path / "docs"
    technical = docs / "technical"
    technical.mkdir(parents=True)
    (docs / "index.md").write_text(
        "# Docs\n\n- [clean.md](technical/clean.md) **A**: clean\n",
        encoding="utf-8",
    )
    (technical / "clean.md").write_text("Clean.\n", encoding="utf-8")
    (technical / "module_conventions.md").write_text(CONVENTIONS, encoding="utf-8")
    return tmp_path


def _with_clean_doc(tmp_path: Path, text: str) -> Path:
    root = _write_repo(tmp_path)
    (root / "docs/technical/clean.md").write_text(text, encoding="utf-8")
    return root


def test_clean_tree_accepts(tmp_path: Path) -> None:
    assert docs_reference_violations(_write_repo(tmp_path)) == []


def test_retired_rule_citation_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "This follows rule 31.\n")
    assert any(
        "rule 31 is retired and is cited as a live rule" in violation
        for violation in docs_reference_violations(root)
    )


def test_retired_rule_in_a_plural_list_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "See rules 31, 41.\n")
    assert any(
        "rule 31 is retired and is cited as a live rule" in violation
        for violation in docs_reference_violations(root)
    )


def test_capitalized_rule_citations_are_checked(tmp_path: Path) -> None:
    retired = _with_clean_doc(
        tmp_path / "retired",
        "Rule 31 defines the client seam.\n",
    )
    assert any(
        "rule 31 is retired and is cited as a live rule" in violation
        for violation in docs_reference_violations(retired)
    )
    plural = _with_clean_doc(
        tmp_path / "plural",
        "Rules 31, 41 define module routes.\n",
    )
    assert any(
        "rule 31 is retired and is cited as a live rule" in violation
        for violation in docs_reference_violations(plural)
    )
    undefined = _with_clean_doc(
        tmp_path / "undefined",
        "Rule 99 defines module routes.\n",
    )
    assert any(
        "rule 99 does not resolve to a module_conventions.md heading" in violation
        for violation in docs_reference_violations(undefined)
    )


def test_retired_rule_marked_retired_is_accepted(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "Rule 31 is retired; follow rule 41.\n")
    assert docs_reference_violations(root) == []


def test_undefined_rule_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "This follows rule 99.\n")
    assert any(
        "rule 99 does not resolve to a module_conventions.md heading" in violation
        for violation in docs_reference_violations(root)
    )


def test_rule_range_checks_only_its_endpoints(tmp_path: Path) -> None:
    accepted = _with_clean_doc(tmp_path / "accepted", "The conventions are rules 1–52.\n")
    assert docs_reference_violations(accepted) == []
    rejected = _with_clean_doc(tmp_path / "rejected", "The conventions are rules 1–99.\n")
    assert any(
        "rule range 1–99 does not resolve" in violation
        for violation in docs_reference_violations(rejected)
    )


def test_rule_range_citing_a_retired_endpoint_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "See rules 31–41.\n")
    assert any(
        "rule range 31–41 cites retired rule 31 as live" in violation
        for violation in docs_reference_violations(root)
    )


def test_retired_seam_identifier_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(tmp_path, "Add the module's row to `_SEAM_MODULE_PATHS`.\n")
    assert any(
        "retired identifier _SEAM_MODULE_PATHS is cited as current" in violation
        for violation in docs_reference_violations(root)
    )


def test_retired_seam_identifier_in_a_retirement_statement_is_accepted(
    tmp_path: Path,
) -> None:
    root = _with_clean_doc(
        tmp_path,
        "The retired `_SEAM_MODULE_PATHS` table no longer exists.\n",
    )
    assert docs_reference_violations(root) == []


def test_retired_hooks_identifier_is_rejected(tmp_path: Path) -> None:
    root = _with_clean_doc(
        tmp_path,
        "`frontend/src/quickscaleSeam.hooks.ts` is generated.\n",
    )
    assert any(
        "quickscaleSeam.hooks.ts is cited as current" in violation
        for violation in docs_reference_violations(root)
    )


def test_non_authoritative_document_is_ignored(tmp_path: Path) -> None:
    root = _write_repo(tmp_path)
    history = root / "docs/others/history.md"
    history.parent.mkdir(parents=True)
    history.write_text("The old rule 31 named `_SEAM_MODULE_PATHS`.\n", encoding="utf-8")
    assert docs_reference_violations(root) == []


def test_missing_authoritative_document_is_reported(tmp_path: Path) -> None:
    root = _write_repo(tmp_path)
    (root / "docs/index.md").write_text(
        "# Docs\n\n- [gone.md](technical/gone.md) **A**: gone\n",
        encoding="utf-8",
    )
    assert any(
        "docs/technical/gone.md is marked **A** but is missing" in violation
        for violation in docs_reference_violations(root)
    )


def test_missing_index_is_reported(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    assert docs_reference_violations(tmp_path) == ["docs reference: docs/index.md is missing"]


def test_index_with_no_authoritative_document_is_reported(tmp_path: Path) -> None:
    root = _write_repo(tmp_path)
    (root / "docs/index.md").write_text(
        "# Docs\n\n- [clean.md](technical/clean.md)\n",
        encoding="utf-8",
    )
    assert any(
        "marks no authoritative document" in violation
        for violation in docs_reference_violations(root)
    )


def test_live_tree_passes_the_guard() -> None:
    assert docs_reference_violations(REPO_ROOT) == []
