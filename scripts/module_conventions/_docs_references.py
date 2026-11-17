"""
Retired-reference and rule-resolution checks for authoritative documentation.

The population is the **A**-marked documents listed by ``docs/index.md`` plus
the index itself, the same population ``quickscale_core/tests/test_doc_phrasing``
treats as binding.  Historical contract text, release notes, audits, planning
notes and module READMEs are outside it.

A ``rule N`` citation resolves to a heading in ``module_conventions.md``; a
citation to a retired rule is refused unless the line marks the retirement.
A retired seam or client-hook identifier is refused unless its paragraph
marks it retired or compatibility-only, so a document may state that the
artifact is gone without naming it as current.
"""

from __future__ import annotations

import re
from pathlib import Path

from scripts.module_conventions.core import (
    CONVENTIONS_DOC_RELATIVE_PATH,
)

#: The human index that names the **A**-marked authoritative documents.
DOCS_INDEX_RELATIVE_PATH = Path("docs/index.md")

#: Retired identifiers a current authoritative document must not present as live.
RETIRED_IDENTIFIERS = (
    "_SEAM_MODULE_PATHS",
    "_SEAM_MODULE_API_PATHS",
    "_SEAM_DOCUMENT_PATHS",
    "quickscaleSeam.hooks.ts",
)

#: An index row marking its target authoritative: ``](path.md) **A**``.
_AUTHORITATIVE_LINK = re.compile(r"\]\(([^)#]+\.md)\) \*\*A\*\*")

#: A rule heading in module_conventions.md: ``**N. <title>**``.
_RULE_HEADING = re.compile(r"^\*\*(\d+)\.\s+(.*)$", re.MULTILINE)

#: A heading that declares its rule retired.
_RETIRED_RULE_HEADING = re.compile(r"retired\b", re.IGNORECASE)

#: A rule citation, singular or plural, with comma/``and`` lists and ranges.
_RULE_CITATION = re.compile(
    r"\brules?\s+"
    r"(\d+(?:\s*[–-]\s*\d+)?"
    r"(?:\s*(?:,\s*(?:and\s+)?|and\s+)\d+(?:\s*[–-]\s*\d+)?)*)",
    re.IGNORECASE,
)

#: A comma or ``and`` separating two cited rules.
_CITATION_SEPARATOR = re.compile(r"\s*,\s*(?:and\s+)?|\s+and\s+")

#: A cited rule range: ``13–14`` or ``13-14``.
_RULE_RANGE = re.compile(r"^(\d+)\s*[–-]\s*(\d+)$")

#: A single cited rule number.
_RULE_NUMBER = re.compile(r"^\d+$")

#: A retirement or compatibility marker that permits naming a retired artifact.
_RETIREMENT_MARKER = re.compile(
    r"\b(?:retired|retires|retirement|no longer|gone|removed|"
    r"compatibility-only|compatibility only)\b",
    re.IGNORECASE,
)


def _relative(path: Path, repo_root: Path) -> str:
    """Return *path* relative to *repo_root* for a stable finding location."""
    try:
        return path.relative_to(repo_root).as_posix()
    except ValueError:
        return path.as_posix()


def _authoritative_docs(index_path: Path) -> list[Path]:
    """Return the index plus every **A**-marked document it links to."""
    docs_root = index_path.parent
    paths = {index_path}
    for link in _AUTHORITATIVE_LINK.findall(index_path.read_text(encoding="utf-8")):
        if "://" in link:
            continue
        paths.add((docs_root / link).resolve())
    return sorted(paths, key=lambda path: path.as_posix())


def _rule_headings(text: str) -> dict[int, str]:
    """Return every declared rule number mapped to its heading title."""
    return {int(number): title.strip() for number, title in _RULE_HEADING.findall(text)}


def _retired_rules(headings: dict[int, str]) -> set[int]:
    """Return the rule numbers whose headings declare them retired."""
    return {number for number, title in headings.items() if _RETIRED_RULE_HEADING.search(title)}


def _cited_rules(line: str) -> list[str]:
    """Return the rule numbers and ranges one line cites."""
    tokens: list[str] = []
    for match in _RULE_CITATION.finditer(line):
        for token in _CITATION_SEPARATOR.split(match.group(1)):
            if token.strip():
                tokens.append(token.strip())
    return tokens


def _rule_citation_violations(
    path: Path,
    repo_root: Path,
    text: str,
    headings: dict[int, str],
    retired: set[int],
) -> list[str]:
    """Return each cited rule that is undefined or cited as live while retired."""
    relative = _relative(path, repo_root)
    violations: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for token in _cited_rules(line):
            range_match = _RULE_RANGE.match(token)
            if range_match is not None:
                start, end = (int(part) for part in range_match.groups())
                if start not in headings or end not in headings:
                    violations.append(
                        f"docs reference: {relative}:{lineno}: rule range "
                        f"{token} does not resolve to a module_conventions.md heading"
                    )
                elif _RETIREMENT_MARKER.search(line) is None:
                    retired_endpoints = [number for number in (start, end) if number in retired]
                    if retired_endpoints:
                        violations.append(
                            f"docs reference: {relative}:{lineno}: rule range "
                            f"{token} cites retired rule {retired_endpoints[0]} as live"
                        )
                continue
            if _RULE_NUMBER.match(token) is None:
                continue
            number = int(token)
            if number not in headings:
                violations.append(
                    f"docs reference: {relative}:{lineno}: rule {number} does not "
                    "resolve to a module_conventions.md heading"
                )
            elif number in retired and _RETIREMENT_MARKER.search(line) is None:
                violations.append(
                    f"docs reference: {relative}:{lineno}: rule {number} is retired "
                    "and is cited as a live rule"
                )
    return violations


def _paragraphs(text: str) -> list[tuple[int, str]]:
    """Return each non-blank paragraph with the line number it starts on."""
    paragraphs: list[tuple[int, str]] = []
    start = 0
    lines: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.strip():
            if not lines:
                start = lineno
            lines.append(line)
            continue
        if lines:
            paragraphs.append((start, "\n".join(lines)))
            lines = []
    if lines:
        paragraphs.append((start, "\n".join(lines)))
    return paragraphs


def _retired_identifier_violations(path: Path, repo_root: Path, text: str) -> list[str]:
    """Return each retired identifier a paragraph presents without a retirement marker."""
    relative = _relative(path, repo_root)
    violations: list[str] = []
    for lineno, paragraph in _paragraphs(text):
        if _RETIREMENT_MARKER.search(paragraph) is not None:
            continue
        for identifier in RETIRED_IDENTIFIERS:
            if identifier in paragraph:
                violations.append(
                    f"docs reference: {relative}:{lineno}: retired identifier "
                    f"{identifier} is cited as current"
                )
    return violations


def docs_reference_violations(repo_root: Path) -> list[str]:
    """Return the authoritative docs' stale rule citations and retired identifiers."""
    repo_root = Path(repo_root)
    index_path = repo_root / DOCS_INDEX_RELATIVE_PATH
    if not index_path.is_file():
        return [f"docs reference: {DOCS_INDEX_RELATIVE_PATH.as_posix()} is missing"]

    conventions_path = repo_root / CONVENTIONS_DOC_RELATIVE_PATH
    violations: list[str] = []
    headings: dict[int, str] = {}
    retired: set[int] = set()
    if not conventions_path.is_file():
        violations.append(f"docs reference: {CONVENTIONS_DOC_RELATIVE_PATH.as_posix()} is missing")
    else:
        headings = _rule_headings(conventions_path.read_text(encoding="utf-8"))
        retired = _retired_rules(headings)

    documents = _authoritative_docs(index_path)
    if len(documents) == 1:
        violations.append(
            f"docs reference: {DOCS_INDEX_RELATIVE_PATH.as_posix()} marks no authoritative document"
        )

    for path in documents:
        if not path.is_file():
            violations.append(
                f"docs reference: {_relative(path, repo_root)} is marked **A** but is missing"
            )
            continue
        text = path.read_text(encoding="utf-8")
        if headings:
            violations.extend(_rule_citation_violations(path, repo_root, text, headings, retired))
        violations.extend(_retired_identifier_violations(path, repo_root, text))
    return violations


__all__ = [
    "DOCS_INDEX_RELATIVE_PATH",
    "RETIRED_IDENTIFIERS",
    "docs_reference_violations",
]
