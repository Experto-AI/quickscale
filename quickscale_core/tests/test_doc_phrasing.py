"""Tracked docs must be indexed; authoritative docs state binding rules.

The index check discovers every tracked Markdown file under ``docs/`` and
accepts only a directory link or a documented agent-include exception for the
ones the human index does not name. The prose checks stay limited to the
**A**-marked authoritative documents; audits and archives keep their own
non-binding wording.
"""

from __future__ import annotations

import re
import subprocess
from collections.abc import Iterable, Mapping
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
OWNERSHIP_MAP = ROOT / "docs/technical/decisions.md"
SOFT_WORDS = re.compile(
    r"\b(should|prefer|preferred|preferably|consider|ideally|typically|usually|"
    r"generally|recommended|where possible|if possible|try to|may want)\b",
    re.IGNORECASE,
)
DATED_LOG = re.compile(r"^(Audited:|>\s*\*\*Re-run pass)", re.MULTILINE)
INDEX = ROOT / "docs/index.md"
MAX_AUTHORITATIVE_LINES = 1000

#: Tracked docs that are agent-hydration includes rather than index targets.
#: Their include graph is documented in docs/technical/ai_hydration_topology.md.
_INCLUDE_EXCEPTIONS = {
    "adaptive.rules.md": (
        "Adaptive role include (docs/technical/ai_hydration_topology.md); "
        "it is not a human navigation target in docs/index.md."
    ),
}


def _authoritative_docs() -> list[Path]:
    """Read the **A** rows of decisions.md § Document Responsibilities."""
    text = OWNERSHIP_MAP.read_text(encoding="utf-8")
    section = text.split("## Document Responsibilities", 1)[1].split("\n## ", 1)[0]
    docs = []
    for name in re.findall(
        r"^\| ([\w./-]+\.md) \|[^\n]*\| \*\*A\*\* \|$", section, re.MULTILINE
    ):
        candidates = (
            [ROOT / name]
            if "/" in name
            else [ROOT / "docs/technical" / name, ROOT / name]
        )
        path = next((c for c in candidates if c.is_file()), None)
        assert path is not None, f"ownership map names a missing document: {name}"
        docs.append(path)
    return docs


def _prose(text: str) -> str:
    """Drop code blocks, inline code, quoted terms and comments, which may name soft words."""
    text = re.sub(
        r"```.*?```|<!--.*?-->",
        lambda m: "\n" * m.group().count("\n"),
        text,
        flags=re.DOTALL,
    )
    return re.sub(r"`[^`\n]*`|\"[^\"\n]*\"", "", text)


def _tracked_docs() -> list[Path]:
    """Return every tracked Markdown file under ``docs/``."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", "docs"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sorted(ROOT / name for name in listing.split("\0") if name.endswith(".md"))


def _linked_docs(index_text: str) -> tuple[set[str], set[str]]:
    """Return the index's direct document links and its directory links."""
    direct: set[str] = set()
    directories: set[str] = set()
    for target in re.findall(r"\]\(([^)#]+)\)", index_text):
        target = target.strip()
        if target.endswith("/"):
            directories.add(target.rstrip("/"))
        elif target.endswith(".md"):
            direct.add(target)
    return direct, directories


def _unindexed_docs(
    index_text: str,
    docs: Iterable[str],
    include_exceptions: Mapping[str, str] = _INCLUDE_EXCEPTIONS,
) -> set[str]:
    """Return tracked docs that ``docs/index.md`` neither links nor documents away."""
    direct, directories = _linked_docs(index_text)
    unindexed: set[str] = set()
    for doc in docs:
        if doc == "index.md" or doc in include_exceptions or doc in direct:
            continue
        if any(doc.startswith(f"{directory}/") for directory in directories):
            continue
        unindexed.add(doc)
    return unindexed


def test_ownership_map_names_authoritative_docs() -> None:
    assert len(_authoritative_docs()) >= 5


@pytest.mark.parametrize("path", _authoritative_docs(), ids=lambda p: p.name)
def test_authoritative_doc_uses_binding_wording(path: Path) -> None:
    lines = _prose(path.read_text(encoding="utf-8")).splitlines()
    soft = [
        f"{n}: {line.strip()}"
        for n, line in enumerate(lines, 1)
        if SOFT_WORDS.search(line)
    ]
    assert not soft, (
        "soft wording in an authoritative doc (use MUST / MUST NOT):\n"
        + "\n".join(soft)
    )


@pytest.mark.parametrize("path", _authoritative_docs(), ids=lambda p: p.name)
def test_authoritative_doc_carries_no_audit_log(path: Path) -> None:
    assert not DATED_LOG.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", _authoritative_docs(), ids=lambda p: p.name)
def test_authoritative_doc_fits_line_cap(path: Path) -> None:
    lines = len(path.read_text(encoding="utf-8").splitlines())
    assert lines < MAX_AUTHORITATIVE_LINES, (
        f"{path.name} has {lines} lines; split it by topic"
    )


def test_index_marks_the_same_authoritative_docs() -> None:
    marked = {
        (INDEX.parent / link).resolve()
        for link in re.findall(
            r"\]\(([^)#]+\.md)\) \*\*A\*\*", INDEX.read_text(encoding="utf-8")
        )
    }
    assert marked == {path.resolve() for path in _authoritative_docs()}


def test_every_tracked_content_doc_is_indexed() -> None:
    docs = {path.relative_to(INDEX.parent).as_posix() for path in _tracked_docs()}
    unindexed = _unindexed_docs(INDEX.read_text(encoding="utf-8"), docs)

    assert not unindexed, (
        "link each tracked content document from docs/index.md or add a "
        f"documented directory/include exception: {sorted(unindexed)}"
    )


def test_an_orphan_doc_fails_without_editing_an_index_list() -> None:
    index = "# Docs\n\n- [Roadmap](technical/roadmap.md)\n"

    assert _unindexed_docs(
        index, {"technical/roadmap.md", "planning/new-orphan.md"}
    ) == {"planning/new-orphan.md"}


def test_release_notes_are_covered_by_their_directory_link() -> None:
    index = "- [releases/](releases/): one note per version\n\n"

    assert (
        _unindexed_docs(
            index,
            {"releases/release-v0.90.0.md", "releases/release-v0.91.0.md"},
        )
        == set()
    )


def test_agent_include_exceptions_are_documented_and_tracked() -> None:
    docs = {path.relative_to(INDEX.parent).as_posix() for path in _tracked_docs()}

    assert set(_INCLUDE_EXCEPTIONS) <= docs
    assert all(reason for reason in _INCLUDE_EXCEPTIONS.values())
    assert _unindexed_docs("", {"adaptive.rules.md"}) == set()


def test_prose_checks_stay_limited_to_authoritative_docs() -> None:
    authoritative = {path.name for path in _authoritative_docs()}

    assert not authoritative & {
        "arch-audit.md",
        "tech-audit.md",
        "coherence-audit.md",
    }
    assert "adaptive.rules.md" not in authoritative
