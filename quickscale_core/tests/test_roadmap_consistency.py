"""Check schedule structure, not acceptance evidence or prose.

Closed work is recorded once, by its roadmap checkbox: the CHANGELOG is the
release history and its own entry rules forbid ticket IDs, so there is no
second ticket ledger to cross-check. The structural checks below still reject
a closed ticket that remains in the open schedule and an open ticket that is
missing from the schedule.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
TICKET = r"(?:SA|QST)\d+[a-z]?"
COLUMNS = [
    "Ticket",
    "Delivery",
    "Track",
    "Depends on",
    "Release requirement",
]


def _unique(values: list[str], label: str) -> set[str]:
    duplicates = [value for value, count in Counter(values).items() if count > 1]
    assert not duplicates, f"duplicate {label}: {duplicates}"
    return set(values)


def _tables(text: str) -> list[list[list[str]]]:
    tables: list[list[list[str]]] = []
    current: list[list[str]] = []
    for line in [*text.splitlines(), ""]:
        if line.strip().startswith("|"):
            current.append(
                [cell.strip() for cell in line.strip().strip("|").split("|")]
            )
        elif current:
            tables.append(current)
            current = []
    return tables


def _roadmap_tickets(text: str) -> set[str]:
    entries = re.findall(
        rf"^[ \t]*- \[([^\]]*)\] \*\*({TICKET})\b([^\n]*)$", text, re.MULTILINE
    )
    assert entries, "no ticket entries"
    assert all(state in {" ", "x"} for state, _, _ in entries), (
        "unsupported ticket state"
    )
    assert all(re.fullmatch(r" — .+\*\*", title) for _, _, title in entries), (
        "invalid ticket header"
    )
    _unique([ticket for _, ticket, _ in entries], "roadmap ticket")
    tickets = {ticket for state, ticket, _ in entries if state == " "}
    assert tickets, "no open ticket entries"
    tables = [table for table in _tables(text) if table[0] == COLUMNS]
    assert len(tables) == 1, "expected one canonical schedule"
    table = tables[0]
    assert (
        len(table) >= 3
        and len(table[1]) == len(COLUMNS)
        and all(re.fullmatch(r":?-{3,}:?", cell) for cell in table[1])
    ), "invalid schedule separator"
    rows = table[2:]
    assert all(len(row) == len(COLUMNS) for row in rows), "invalid row width"
    scheduled = _unique([row[0] for row in rows], "scheduled ticket")
    assert all(re.fullmatch(TICKET, ticket) for ticket in scheduled), (
        "invalid scheduled ID"
    )
    assert scheduled == tickets, "schedule coverage mismatch"
    requirements: dict[str, str] = {}
    dependencies: dict[str, set[str]] = {}
    for ticket, delivery, track, dependency_text, requirement in rows:
        assert delivery and requirement, (
            f"missing delivery or release requirement: {ticket}"
        )
        assert requirement in {"Required", "Optional", "Inventory only"}, (
            f"invalid release requirement: {ticket}"
        )
        assert track in {"1", "2", "3", "4", "5"}, f"invalid track: {ticket}"
        assert dependency_text == "—" or re.fullmatch(
            rf"{TICKET}(?:,\s*{TICKET})*", dependency_text
        ), f"invalid dependencies: {ticket}"
        deps = set(re.findall(TICKET, dependency_text))
        assert deps <= tickets, f"unknown dependency: {ticket}"
        assert ticket not in deps, f"self dependency: {ticket}"
        requirements[ticket] = requirement
        dependencies[ticket] = deps
    visited: set[str] = set()
    visiting: set[str] = set()

    def visit(ticket: str) -> None:
        assert ticket not in visiting, f"dependency cycle: {ticket}"
        if ticket in visited:
            return
        visiting.add(ticket)
        for dependency in dependencies[ticket]:
            visit(dependency)
        visiting.remove(ticket)
        visited.add(ticket)

    for ticket in tickets:
        visit(ticket)
        assert requirements[ticket] != "Required" or all(
            requirements[dependency] == "Required"
            for dependency in dependencies[ticket]
        ), f"required task has non-required prerequisite: {ticket}"
    return tickets


def test_roadmap_schedule() -> None:
    _roadmap_tickets((ROOT / "docs/technical/roadmap.md").read_text())


def test_docs_index_links_to_roadmap() -> None:
    text = (ROOT / "docs/index.md").read_text()
    assert re.search(r"\[[^\]]+\]\(technical/roadmap\.md\)", text)


@pytest.fixture
def roadmap() -> str:
    """Synthetic tickets keep controls independent of the live backlog."""
    return """# Roadmap
| Ticket | Delivery | Track | Depends on | Release requirement |
| --- | --- | --- | --- | --- |
| SA900 | First delivery | 1 | — | Required |
| SA901 | Second delivery | 2 | SA900 | Required |
| SA902 | Later delivery | 3 | SA901 | Optional |

- [x] **SA899 — Earlier delivery**
- [ ] **SA900 — First delivery**
- [ ] **SA901 — Second delivery**
- [ ] **SA902 — Later delivery**
"""


def test_synthetic_valid_roadmap(roadmap: str) -> None:
    _roadmap_tickets(roadmap)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("[ ] **SA900", "[y] **SA900", "unsupported ticket state"),
        ("- [ ] **SA900", "  - [X] **SA900", "unsupported ticket state"),
        ("[ ] **SA901", "[ ] **SA900", "duplicate roadmap"),
        ("| SA901 |", "| SA900 |", "duplicate scheduled"),
        ("| SA902 |", "| SA903 |", "schedule coverage"),
        ("| 1 |", "| 6 |", "invalid track"),
        ("| SA900 | Required", "| unknown | Required", "invalid dependencies"),
        ("| SA900 | Required", "| SA999 | Required", "unknown dependency"),
        ("| SA900 | Required", "| SA901 | Required", "self dependency"),
        ("| — | Required", "| SA901 | Required", "dependency cycle"),
        ("| 3 | SA901", "| 3 | extra | SA901", "row width"),
        ("| Required |", "| Maybe |", "invalid release requirement"),
        ("| Required |", "| Deferred |", "invalid release requirement"),
        ("| — | Required", "| — | Optional", "non-required prerequisite"),
        (
            "**SA900 — First delivery**",
            "**SA900 — First delivery** `Track 1`",
            "header",
        ),
    ],
)
def test_rejects_invalid_roadmap(roadmap: str, old: str, new: str, error: str) -> None:
    assert old in roadmap
    with pytest.raises(AssertionError, match=error):
        _roadmap_tickets(roadmap.replace(old, new, 1))


def test_rejects_duplicate_schedule(roadmap: str) -> None:
    table = roadmap[roadmap.index("| Ticket") : roadmap.index("- [x]")]
    with pytest.raises(AssertionError, match="one canonical schedule"):
        _roadmap_tickets(roadmap + table)


def test_rejects_closed_ticket_in_open_schedule(roadmap: str) -> None:
    closed_roadmap = roadmap.replace("SA902", "SA263").replace(
        "- [ ] **SA263", "- [x] **SA263"
    )
    with pytest.raises(AssertionError, match="schedule coverage mismatch"):
        _roadmap_tickets(closed_roadmap)


def test_accepts_checked_ticket_outside_open_schedule(roadmap: str) -> None:
    """Closing a ticket edits only its checkbox and removes its schedule row."""
    closed_roadmap = roadmap.replace("- [ ] **SA902", "- [x] **SA902").replace(
        "| SA902 | Later delivery | 3 | SA901 | Optional |\n",
        "",
    )
    _roadmap_tickets(closed_roadmap)
