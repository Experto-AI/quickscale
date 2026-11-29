"""
Audit-index checks for the roadmap tool.

The entry module ``roadmap_tool.py`` owns the CLI, git probes and readiness.
This private sibling keeps the fenced-index loader, historical-label extractor
and bidirectional citation check under the governance module size threshold.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml
from _roadmap_state import Roadmap, RoadmapError, Upstream, open_entry_bodies, parse

ROOT = Path(__file__).resolve().parents[1]
AUDIT_FILES = {
    "arch": "docs/others/arch-audit.md",
    "tech": "docs/others/tech-audit.md",
    "coherence": "docs/others/coherence-audit.md",
}
AUDIT_SCOPE_HEADING = "## Deferred and monitored"
DECISIONS_HEADING = "## Decisions locked"
DEFERRED_HEADER = "| Watch item | Track on promotion | Trigger and disposition |"
DECISIONS_HEADER = "| Topic | Source | Choice |"
AUDIT_SECTION_RE = re.compile(r"^#{2,3} .*\bAudit\b")
AUDIT_SLUG_RE = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)+$")
HISTORICAL_SLUG_RE = re.compile(r"^- \d{4}-\d{2}-\d{2} — `([a-z][a-z0-9]*(?:-[a-z0-9]+)+)`")
AUDIT_FIELD_RE = re.compile(r"\*\*Audit\*\*(.*?)(?=\*\*[A-Za-z][^*\n]*\*\*|\Z)", re.DOTALL)
AUDIT_WHY_RE = re.compile(r"why →(.*)")
AUDIT_BACKTICK_RE = re.compile(r"`([^`\n]+)`")


def _audit_index(path: Path) -> dict[str, Any]:
    """Load the one fenced machine-readable index that an audit file carries."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeError as error:
        raise RoadmapError(f"{path}: unreadable audit index: {error}") from error
    blocks = re.findall(r"```yaml\n(.*?)\n```", text, re.DOTALL)
    if len(blocks) != 1:
        raise RoadmapError(f"{path}: expected one fenced yaml audit index, found {len(blocks)}")
    try:
        data = yaml.safe_load(blocks[0])
    except yaml.YAMLError as error:
        raise RoadmapError(f"{path}: unreadable audit index: {error}") from error
    if not isinstance(data, dict):
        raise RoadmapError(f"{path}: audit index is not a mapping")
    return data


def audit_indexes(root: Path = ROOT) -> dict[str, dict[str, Any]]:
    """Load every audit's fenced index; the coherence JSON is read as YAML."""
    return {name: _audit_index(root / relative) for name, relative in AUDIT_FILES.items()}


def _audit_list(name: str, index: dict[str, Any], key: str) -> list[Any]:
    """Return a list-shaped index collection, refusing a malformed shape."""
    if key not in index:
        return []
    value = index[key]
    if not isinstance(value, list):
        raise RoadmapError(f"{name} audit index {key} is not a list")
    return value


def _audit_slugs(indexes: dict[str, dict[str, Any]]) -> tuple[set[str], list[str]]:
    """Return every index slug and the open item or gap-linked slugs."""
    item_ids: set[str] = set()
    open_slugs: list[str] = []
    for name, index in indexes.items():
        for item in _audit_list(name, index, "items"):
            if not isinstance(item, dict) or not isinstance(item.get("id"), str):
                raise RoadmapError(f"{name} audit index has an item without a string id")
            item_ids.add(item["id"])
            if item.get("status") == "open":
                open_slugs.append(item["id"])
    known = set(item_ids)
    for name, index in indexes.items():
        if "continuation" in index:
            continuation = index["continuation"]
            if not isinstance(continuation, dict):
                raise RoadmapError(f"{name} audit index continuation is not a mapping")
            for unit in _audit_list(name, continuation, "units"):
                if not isinstance(unit, dict) or not isinstance(unit.get("id"), str):
                    raise RoadmapError(f"{name} audit continuation unit has no string id")
                known.add(unit["id"])
        for gap in _audit_list(name, index, "gaps"):
            if not isinstance(gap, dict):
                raise RoadmapError(f"{name} audit index has a gap that is not a mapping")
            linked = gap.get("linked_item")
            if not isinstance(linked, str):
                if gap.get("state") == "open":
                    raise RoadmapError(
                        f"{name} gap {gap.get('id')} is open but names no linked audit slug"
                    )
                continue
            if linked not in item_ids:
                raise RoadmapError(
                    f"{name} gap {gap.get('id')} links to unknown audit slug: {linked}"
                )
            known.add(linked)
            if gap.get("state") == "open":
                open_slugs.append(linked)
    return known, open_slugs


def _historical_slugs(root: Path = ROOT) -> set[str]:
    """Return historical finding labels from the audits' dated changelog bullets."""
    slugs: set[str] = set()
    for relative in AUDIT_FILES.values():
        try:
            text = (root / relative).read_text(encoding="utf-8")
        except UnicodeError as error:
            raise RoadmapError(f"{root / relative}: unreadable audit prose: {error}") from error
        for line in text.splitlines():
            match = HISTORICAL_SLUG_RE.match(line)
            if match:
                slugs.add(match.group(1))
    return slugs


def _section(text: str, heading: str) -> str:
    """Return a level-two section, or an empty string."""
    lines = text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.strip() == heading),
        None,
    )
    if start is None:
        return ""
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("## "):
            end = index
            break
    return "\n".join(lines[start:end])


def _cells(row: str) -> list[str]:
    """Split a Markdown table row, keeping escaped pipes inside a cell."""
    text = row.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|"):
        text = text[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", text)]


def _table(section: str, header: str, label: str) -> str:
    """Return the first table in a section, refusing a missing or malformed header."""
    rows: list[str] = []
    for line in section.splitlines():
        if line.strip().startswith("|"):
            rows.append(line.strip())
        elif rows:
            break
    if not rows:
        return ""
    if rows[0] != header:
        raise RoadmapError(f"{label} table header is missing or changed")
    if len(rows) < 2:
        raise RoadmapError(f"{label} table has no delimiter row")
    cells = _cells(rows[1])
    expected = len(_cells(header))
    if len(cells) != expected or not all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
        raise RoadmapError(f"{label} table delimiter is missing or malformed")
    return "\n".join(rows)


def _deferred_table(text: str) -> str:
    """Return the Deferred and monitored table, refusing a malformed table."""
    return _table(_section(text, AUDIT_SCOPE_HEADING), DEFERRED_HEADER, "Deferred and monitored")


def _decisions_table(text: str) -> str:
    """Return the Decisions locked table, refusing a malformed table."""
    return _table(_section(text, DECISIONS_HEADING), DECISIONS_HEADER, "Decisions locked")


def _decision_sources(text: str) -> str:
    """Return only the Source cells of the Decisions locked table."""
    rows = _decisions_table(text).splitlines()
    if not rows:
        return ""
    sources: list[str] = []
    for row in rows[2:]:
        cells = _cells(row)
        if len(cells) != 3:
            raise RoadmapError("Decisions locked table row width is invalid")
        sources.append(cells[1])
    return "\n".join(sources)


def _audit_sections(text: str) -> str:
    """Lines inside a heading that names an audit, such as the integration table."""
    chunks: list[str] = []
    current = False
    for line in text.splitlines():
        if re.match(r"^#{2,3} ", line):
            current = bool(AUDIT_SECTION_RE.match(line))
            continue
        if current:
            chunks.append(line)
    return "\n".join(chunks)


def _audit_scope(roadmap: Roadmap, text: str) -> str:
    """Open task bodies plus the Deferred and monitored table."""
    bodies = [entry.body for entry in roadmap.entries.values() if entry.ticket in roadmap.open_ids]
    return "\n".join([*bodies, _deferred_table(text)])


def _audit_citations(roadmap: Roadmap, text: str) -> str:
    """Audit fields and why-lines of open tasks, the Deferred table and audit sections."""
    chunks: list[str] = []
    for entry in roadmap.entries.values():
        if entry.ticket not in roadmap.open_ids:
            continue
        chunks.extend(match.group(1) for match in AUDIT_FIELD_RE.finditer(entry.body))
        chunks.extend(match.group(1) for match in AUDIT_WHY_RE.finditer(entry.body))
    chunks.extend([_deferred_table(text), _audit_sections(text)])
    return "\n".join(chunks)


def _upstream_scope(text: str) -> str:
    """Open task bodies and the Deferred table of an upstream roadmap."""
    return "\n".join([*open_entry_bodies(text), _deferred_table(text)])


def check_audits(
    text: str,
    indexes: dict[str, dict[str, Any]] | None = None,
    root: Path = ROOT,
    *,
    upstream: Upstream | None = None,
    upstream_texts: Iterable[str] = (),
) -> None:
    """
    Cross-check open audit slugs and roadmap citations against the indexes.

    Every open item or gap-linked slug must have a backticked citation in an
    open task body or the Deferred and monitored table. Every backticked slug in
    an open task's ``**Audit**``/``why →`` field, the Decision and Deferred
    tables, or an audit section must exist in one of the three machine-readable
    indexes or be a historical finding label in the audits. With upstream
    roadmaps, an open slug may instead be cited in an upstream open task body or
    Deferred table; citations are validated only in this roadmap.
    """
    texts = tuple(upstream_texts)
    roadmap = parse(text, upstream) if upstream is not None else parse(text)
    loaded = indexes if indexes is not None else audit_indexes(root)
    known, open_slugs = _audit_slugs(loaded)
    known |= _historical_slugs(root)
    scope = "\n".join([_audit_scope(roadmap, text), *map(_upstream_scope, texts)])
    problems: list[str] = []
    for slug in dict.fromkeys(open_slugs):
        if f"`{slug}`" not in scope:
            problems.append(
                "open audit slug has no backticked citation in a task body or the "
                "Deferred table: " + slug
            )
    for token in AUDIT_BACKTICK_RE.findall(_audit_citations(roadmap, text)):
        token = token.strip()
        if AUDIT_SLUG_RE.fullmatch(token) and token not in known:
            problems.append("roadmap cites an audit slug that no index contains: " + token)
    for token in AUDIT_BACKTICK_RE.findall(_decision_sources(text)):
        token = token.strip()
        if token not in known:
            problems.append("decision source cites an audit slug that no index contains: " + token)
    if problems:
        raise RoadmapError("\n".join(dict.fromkeys(problems)))
