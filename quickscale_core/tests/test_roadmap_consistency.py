"""Check schedule structure, not acceptance evidence or prose."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
TICKET = r"SA\d+[a-z]?"
RETAINED_CLOSED_TICKETS = {
    "SA390",
    "SA392",
    "SA393",
    "SA394",
    "SA398",
    "SA399",
    "SA401",
    "SA402",
    "SA403",
    "SA404",
    "SA405",
    "SA406",
    "SA407",
    "SA408",
    "SA412",
    "SA413",
    "SA414",
    "SA418",
    "SA419",
    "SA338",
    "SA331",
    "SA332",
    "SA333",
    "SA334",
    "SA335",
    "SA277",
    "SA152",
    "SA160",
    "SA177",
    "SA180",
    "SA181",
    "SA182",
    "SA183",
    "SA184",
    "SA185",
    "SA186",
    "SA187",
    "SA188",
    "SA189",
    "SA190",
    "SA191a",
    "SA191b",
    "SA191d",
    "SA191e",
    "SA192",
    "SA193",
    "SA194",
    "SA195",
    "SA196",
    "SA197",
    "SA198",
    "SA199",
    "SA200",
    "SA201",
    "SA202",
    "SA203",
    "SA204",
    "SA205",
    "SA206",
    "SA207",
    "SA208",
    "SA209",
    "SA210",
    "SA211",
    "SA212",
    "SA221",
    "SA222",
    "SA213",
    "SA214",
    "SA215",
    "SA216",
    "SA217",
    "SA218",
    "SA219",
    "SA220",
    "SA224",
    "SA225",
    "SA226",
    "SA227",
    "SA223",
    "SA228",
    "SA229",
    "SA230",
    "SA231",
    "SA232",
    "SA233",
    "SA234",
    "SA235",
    "SA236",
    "SA237",
    "SA238",
    "SA239",
    "SA240",
    "SA241",
    "SA242",
    "SA243",
    "SA244",
    "SA245",
    "SA246",
    "SA247",
    "SA248",
    "SA249",
    "SA250",
    "SA251",
    "SA252",
    "SA253",
    "SA254",
    "SA255",
    "SA256",
    "SA257",
    "SA258",
    "SA260",
    "SA262",
    "SA261",
    "SA263",
    "SA264",
    "SA265",
    "SA266",
    "SA267",
    "SA268",
    "SA269",
    "SA270",
    "SA271",
    "SA272",
    "SA273",
    "SA274",
    "SA275",
    "SA276",
    "SA278",
    "SA279",
    "SA280",
    "SA281",
    "SA282",
    "SA283",
    "SA284",
    "SA285",
    "SA286",
    "SA287",
    "SA288",
    "SA289",
    "SA290",
    "SA291",
    "SA292",
    "SA293",
    "SA294",
    "SA295",
    "SA296",
    "SA297",
    "SA298",
    "SA299",
    "SA300",
    "SA301",
    "SA302",
    "SA303",
    "SA305",
    "SA306",
    "SA307",
    "SA308",
    "SA309",
    "SA310",
    "SA311",
    "SA312",
    "SA313",
    "SA314",
    "SA315",
    "SA316",
    "SA317",
    "SA318",
    "SA320",
    "SA321",
    "SA323",
    "SA324",
    "SA319",
    "SA322",
    "SA325",
    "SA326",
    "SA327",
    "SA328",
    "SA329",
    "SA330",
    "SA336",
    "SA337",
    "SA340",
    "SA341",
    "SA342",
    "SA342",
    "SA343",
    "SA344",
    "SA345",
    "SA346",
    "SA347",
    "SA348",
    "SA349",
    "SA350",
    "SA351",
    "SA352",
    "SA353",
    "SA354",
    "SA355",
    "SA356",
    "SA357",
    "SA358",
    "SA359",
    "SA360",
    "SA361",
    "SA362",
    "SA363",
    "SA364",
    "SA365",
    "SA367",
    "SA369",
    "SA370",
    "SA371",
    "SA372",
    "SA373",
    "SA374",
    "SA375",
    "SA376",
    "SA377",
    "SA378",
    "SA379",
    "SA380",
    "SA381",
    "SA382",
    "SA383",
    "SA384",
    "SA385",
    "SA386",
    "SA387",
    "SA388",
    "SA389",
    "SA391",
}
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
    checked = {ticket for state, ticket, _ in entries if state == "x"}
    assert checked <= RETAINED_CLOSED_TICKETS, f"unsupported checked tickets: {checked}"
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
        assert track in {"1", "2", "3"}, f"invalid track: {ticket}"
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
        ("| 1 |", "| 4 |", "invalid track"),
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
    table = roadmap[roadmap.index("| Ticket") : roadmap.index("- [ ]")]
    with pytest.raises(AssertionError, match="one canonical schedule"):
        _roadmap_tickets(roadmap + table)


def test_rejects_unregistered_checked_ticket(roadmap: str) -> None:
    with pytest.raises(AssertionError, match="unsupported checked tickets"):
        _roadmap_tickets(roadmap.replace("- [ ] **SA902", "- [x] **SA902"))


def test_rejects_closed_ticket_in_open_schedule(roadmap: str) -> None:
    closed_roadmap = roadmap.replace("SA902", "SA263").replace(
        "- [ ] **SA263", "- [x] **SA263"
    )
    with pytest.raises(AssertionError, match="schedule coverage mismatch"):
        _roadmap_tickets(closed_roadmap)


@pytest.mark.parametrize("closed_ticket", sorted(RETAINED_CLOSED_TICKETS))
def test_accepts_checked_ticket_outside_open_schedule(
    roadmap: str, closed_ticket: str
) -> None:
    closed_roadmap = (
        roadmap.replace("SA902", closed_ticket)
        .replace(
            f"| {closed_ticket} | Later delivery | 3 | SA901 | Optional |\n",
            "",
        )
        .replace(f"- [ ] **{closed_ticket}", f"- [x] **{closed_ticket}")
    )
    _roadmap_tickets(closed_roadmap)
