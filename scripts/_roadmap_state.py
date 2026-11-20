"""
Roadmap schedule model, structural controls and board rendering.

The entry module ``roadmap_tool.py`` owns git probes, claims and readiness.
This private sibling keeps the parser, the migrated consistency controls and
the pure board renderer under the governance quality thresholds.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import unified_diff
from pathlib import Path

TICKET = r"(?:SA|QST)\d+[a-z]?"
TRACKS = ("1", "2", "3", "4")
COLUMNS = ["Ticket", "Delivery", "Track", "Depends on", "Release requirement"]
BOARD_COLUMNS = ["Track", "Before migration", "Before publication", "After release"]
STATE_COLUMNS = [
    "Track",
    "Next ticket / slice",
    "Can start",
    "Ready for handoff",
    "Can finish",
    "Can merge",
    "Blocked by",
]
PHASES = tuple(BOARD_COLUMNS[1:])


class RoadmapError(Exception):
    """Base error for roadmap state the tool cannot use."""


class SyncError(RoadmapError):
    """The board, diagram or track-state table cannot be rendered."""


@dataclass(frozen=True)
class Row:
    ticket: str
    delivery: str
    track: str
    depends_on: tuple[str, ...]
    requirement: str


@dataclass(frozen=True)
class Entry:
    ticket: str
    state: str
    title: str
    body: str


@dataclass(frozen=True)
class Claim:
    ticket: str
    worktree: str
    path: Path
    age_seconds: float
    fresh: bool


@dataclass(frozen=True)
class Roadmap:
    lines: tuple[str, ...]
    rows: dict[str, Row]
    entries: dict[str, Entry]
    open_ids: tuple[str, ...]
    board: dict[str, tuple[str, ...]]
    board_lines: dict[str, int]
    state_cells: dict[str, tuple[str, ...]]
    state_lines: dict[str, int]
    diagram_lines: dict[str, int]
    next_line: int


def _unique(values: list[str], label: str) -> set[str]:
    duplicates = sorted({value for value in values if values.count(value) > 1})
    assert not duplicates, f"duplicate {label}: {duplicates}"
    return set(values)


def _tables(lines: tuple[str, ...]) -> list[tuple[int, list[list[str]]]]:
    tables: list[tuple[int, list[list[str]]]] = []
    start: int | None = None
    current: list[list[str]] = []
    for index, line in enumerate([*lines, ""]):
        if line.strip().startswith("|"):
            if start is None:
                start = index
            current.append([cell.strip() for cell in line.strip().strip("|").split("|")])
        elif current:
            tables.append((start if start is not None else 0, current))
            start = None
            current = []
    return tables


def _entry_list(lines: tuple[str, ...]) -> list[Entry]:
    headings: list[tuple[int, str, str, str]] = []
    for index, line in enumerate(lines):
        match = re.match(rf"^[ \t]*- \[([^\]]*)\] \*\*({TICKET})\b(.*)$", line)
        if match:
            headings.append((index, match.group(1), match.group(2), match.group(3)))
    entries: list[Entry] = []
    for position, (index, state, ticket, title) in enumerate(headings):
        end = headings[position + 1][0] if position + 1 < len(headings) else len(lines)
        for candidate in range(index + 1, end):
            stripped = lines[candidate].strip()
            if not stripped or stripped.startswith("#"):
                end = candidate
                break
        body = "\n".join(lines[index + 1 : end])
        entries.append(Entry(ticket, state, title, body))
    return entries


def _validate_entries(
    lines: tuple[str, ...],
) -> tuple[dict[str, Entry], set[str]]:
    entry_list = _entry_list(lines)
    assert entry_list, "no ticket entries"
    assert all(entry.state in {" ", "x"} for entry in entry_list), "unsupported ticket state"
    assert all(re.fullmatch(r" — .+\*\*", entry.title) for entry in entry_list), (
        "invalid ticket header"
    )
    _unique([entry.ticket for entry in entry_list], "roadmap ticket")
    entries = {entry.ticket: entry for entry in entry_list}
    tickets = {entry.ticket for entry in entry_list if entry.state == " "}
    assert tickets, "no open ticket entries"
    return entries, tickets


def _validate_schedule_table(lines: tuple[str, ...], tickets: set[str]) -> list[list[str]]:
    tables = [table for table in _tables(lines) if table[1][0] == COLUMNS]
    assert len(tables) == 1, "expected one canonical schedule"
    table = tables[0][1]
    assert (
        len(table) >= 3
        and len(table[1]) == len(COLUMNS)
        and all(re.fullmatch(r":?-{3,}:?", cell) for cell in table[1])
    ), "invalid schedule separator"
    schedule_rows = table[2:]
    assert all(len(row) == len(COLUMNS) for row in schedule_rows), "invalid row width"
    scheduled = _unique([row[0] for row in schedule_rows], "scheduled ticket")
    assert all(re.fullmatch(TICKET, ticket) for ticket in scheduled), "invalid scheduled ID"
    assert scheduled == tickets, "schedule coverage mismatch"
    return schedule_rows


def _validate_rows(
    schedule_rows: list[list[str]], tickets: set[str]
) -> tuple[dict[str, Row], dict[str, str], dict[str, set[str]]]:
    rows: dict[str, Row] = {}
    requirements: dict[str, str] = {}
    dependencies: dict[str, set[str]] = {}
    for ticket, delivery, track, dependency_text, requirement in schedule_rows:
        assert delivery and requirement, f"missing delivery or release requirement: {ticket}"
        assert requirement in {"Required", "Optional", "Inventory only"}, (
            f"invalid release requirement: {ticket}"
        )
        assert track in TRACKS, f"invalid track: {ticket}"
        assert dependency_text == "—" or re.fullmatch(
            rf"{TICKET}(?:,\s*{TICKET})*", dependency_text
        ), f"invalid dependencies: {ticket}"
        deps = tuple(re.findall(TICKET, dependency_text))
        assert set(deps) <= tickets, f"unknown dependency: {ticket}"
        assert ticket not in deps, f"self dependency: {ticket}"
        rows[ticket] = Row(ticket, delivery, track, deps, requirement)
        requirements[ticket] = requirement
        dependencies[ticket] = set(deps)
    return rows, requirements, dependencies


def _validate_dependencies(
    tickets: set[str],
    requirements: dict[str, str],
    dependencies: dict[str, set[str]],
) -> None:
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
            requirements[dependency] == "Required" for dependency in dependencies[ticket]
        ), f"required task has non-required prerequisite: {ticket}"


def validate(text: str) -> tuple[dict[str, Row], dict[str, Entry], tuple[str, ...]]:
    """Run the structural controls and return the schedule and ticket map."""
    lines = tuple(text.splitlines())
    entries, tickets = _validate_entries(lines)
    schedule_rows = _validate_schedule_table(lines, tickets)
    rows, requirements, dependencies = _validate_rows(schedule_rows, tickets)
    _validate_dependencies(tickets, requirements, dependencies)
    open_ids = tuple(row[0] for row in schedule_rows if row[0] in tickets)
    return rows, entries, open_ids


def _table_rows(
    lines: tuple[str, ...], columns: list[str], label: str
) -> tuple[list[list[str]], int]:
    matches = [table for table in _tables(lines) if table[1][0] == columns]
    if len(matches) != 1:
        raise SyncError(f"expected one {label} table")
    start, rows = matches[0]
    return rows, start


def _board(
    lines: tuple[str, ...],
) -> tuple[dict[str, tuple[str, ...]], dict[str, int]]:
    table, start = _table_rows(lines, BOARD_COLUMNS, "Track board")
    board: dict[str, tuple[str, ...]] = {}
    line_index: dict[str, int] = {}
    for offset, cells in enumerate(table[2:], start=2):
        if len(cells) != len(BOARD_COLUMNS):
            raise SyncError(f"invalid Track board row width: {cells}")
        track = cells[0]
        if track not in TRACKS:
            raise SyncError(f"invalid Track board track: {track}")
        if track in board:
            raise SyncError(f"duplicate Track board row: {track}")
        board[track] = tuple(cells[1:])
        line_index[track] = start + offset
    missing = [track for track in TRACKS if track not in board]
    if missing:
        raise SyncError(f"Track board is missing Track {', '.join(missing)}")
    return board, line_index


def _states(lines: tuple[str, ...]) -> tuple[dict[str, tuple[str, ...]], dict[str, int]]:
    table, start = _table_rows(lines, STATE_COLUMNS, "Track states")
    cells_by_track: dict[str, tuple[str, ...]] = {}
    line_index: dict[str, int] = {}
    for offset, cells in enumerate(table[2:], start=2):
        if len(cells) != len(STATE_COLUMNS):
            raise SyncError(f"invalid Track states row width: {cells}")
        track = cells[0]
        if track not in TRACKS:
            raise SyncError(f"invalid Track states track: {track}")
        if track in cells_by_track:
            raise SyncError(f"duplicate Track states row: {track}")
        cells_by_track[track] = tuple(cells)
        line_index[track] = start + offset
    missing = [track for track in TRACKS if track not in cells_by_track]
    if missing:
        raise SyncError(f"Track states table is missing Track {', '.join(missing)}")
    return cells_by_track, line_index


def _diagram(lines: tuple[str, ...]) -> tuple[dict[str, int], int]:
    next_indexes = [
        index for index, line in enumerate(lines) if line.strip().startswith("Next ready work:")
    ]
    if len(next_indexes) != 1:
        raise SyncError("expected one Next ready work line")
    next_line = next_indexes[0]
    fence_start = next(
        (index for index in range(next_line - 1, -1, -1) if lines[index].strip().startswith("```")),
        None,
    )
    fence_end = next(
        (
            index
            for index in range(next_line + 1, len(lines))
            if lines[index].strip().startswith("```")
        ),
        None,
    )
    if fence_start is None or fence_end is None:
        raise SyncError("Next ready work is not inside a fenced diagram block")
    track_lines: dict[str, int] = {}
    for index in range(fence_start + 1, fence_end):
        match = re.match(r"^Track ([1-4]):", lines[index])
        if match:
            track_lines[match.group(1)] = index
    missing = [track for track in TRACKS if track not in track_lines]
    if missing:
        raise SyncError(f"diagram is missing Track {', '.join(missing)}")
    return track_lines, next_line


def parse(text: str) -> Roadmap:
    rows, entries, open_ids = validate(text)
    lines = tuple(text.splitlines())
    board, board_lines = _board(lines)
    state_cells, state_lines = _states(lines)
    diagram_lines, next_line = _diagram(lines)
    return Roadmap(
        lines=lines,
        rows=rows,
        entries=entries,
        open_ids=open_ids,
        board=board,
        board_lines=board_lines,
        state_cells=state_cells,
        state_lines=state_lines,
        diagram_lines=diagram_lines,
        next_line=next_line,
    )


def _tokens(cell: str) -> list[str]:
    stripped = cell.strip()
    if not stripped or stripped == "—":
        return []
    return [token.strip() for token in stripped.split("→") if token.strip()]


def _ids(token: str) -> list[str]:
    return [ticket.strip() for ticket in token.split("+") if ticket.strip()]


def _row_line(cells: list[str] | tuple[str, ...]) -> str:
    return "| " + " | ".join(cells) + " |"


def _render_queue_cell(tokens: list[str]) -> str:
    return " → ".join(tokens) if tokens else "—"


def _abbreviate(tokens: list[str]) -> str:
    if not tokens:
        return "—"
    if len(tokens) <= 2:
        return " → ".join(tokens)
    return f"{tokens[0]} → {tokens[1]} … {tokens[-1]}"


def _diagram_line(track: str, phases: list[list[str]]) -> str:
    return f"Track {track}: " + " ► ".join(_abbreviate(phase) for phase in phases)


def _phase_from_body(entry: Entry) -> int | None:
    body = entry.body.lstrip()
    for phase_index, phase in enumerate(PHASES):
        prefix = f"{phase}."
        if body.startswith(prefix) and (len(body) == len(prefix) or body[len(prefix)].isspace()):
            return phase_index
    return None


def _board_queues(
    roadmap: Roadmap,
) -> tuple[dict[str, list[list[str]]], dict[str, set[str]]]:
    queues: dict[str, list[list[str]]] = {track: [[], [], []] for track in TRACKS}
    covered: dict[str, set[str]] = {track: set() for track in TRACKS}
    for track in TRACKS:
        for phase_index, cell in enumerate(roadmap.board[track]):
            for token in _tokens(cell):
                remaining = []
                for ticket in _ids(token):
                    row = roadmap.rows.get(ticket)
                    if row is None or row.track != track or ticket not in roadmap.open_ids:
                        continue
                    if ticket not in covered[track]:
                        remaining.append(ticket)
                if not remaining:
                    continue
                normalized = "+".join(remaining)
                queues[track][phase_index].append(normalized)
                covered[track].update(remaining)
    return queues, covered


def _synced_queues(
    roadmap: Roadmap,
) -> tuple[dict[str, list[list[str]]], list[str]]:
    queues, covered = _board_queues(roadmap)
    unplaced: list[str] = []
    for ticket, row in roadmap.rows.items():
        if row.track not in TRACKS or ticket in covered[row.track]:
            continue
        phase_index = _phase_from_body(roadmap.entries[ticket])
        if phase_index is None:
            unplaced.append(ticket)
            continue
        queues[row.track][phase_index].append(ticket)
        covered[row.track].add(ticket)
    return queues, unplaced


def board_queues(roadmap: Roadmap) -> dict[str, list[list[str]]]:
    """Queues exactly as written on the board; an explicit A+B token stays combined."""
    return _board_queues(roadmap)[0]


def unplaced_tickets(roadmap: Roadmap) -> list[str]:
    """Open scheduled tasks whose body names no delivery phase."""
    return _synced_queues(roadmap)[1]


def recorded_progress(cell: str) -> bool:
    """Return True for an explicit marker, not a generated claim marker."""
    return cell.startswith("in progress;")


def _head(queues: dict[str, list[list[str]]], track: str) -> str | None:
    for phase in queues[track]:
        if phase:
            return phase[0]
    return None


def recorded_marker(roadmap: Roadmap, track: str) -> str | None:
    """Return the explicit marker while its recorded delivery still owns the head."""
    cell = roadmap.state_cells[track][2]
    if not recorded_progress(cell):
        return None
    recorded_cell = roadmap.state_cells[track][1]
    recorded_ids = _ids(recorded_cell)
    if not recorded_ids or not any(ticket in roadmap.open_ids for ticket in recorded_ids):
        return None
    head = _head(board_queues(roadmap), track)
    if head is None or not set(_ids(head)) <= set(recorded_ids):
        raise RoadmapError(
            f"Track {track} records {recorded_cell} in progress but the written "
            f"queue head is {head or '—'}; reconcile the board"
        )
    return cell


def open_dependencies(token: str, roadmap: Roadmap) -> list[str]:
    members = _ids(token)
    deps: list[str] = []
    for ticket in members:
        row = roadmap.rows.get(ticket)
        if row is None:
            continue
        for dependency in row.depends_on:
            if (
                dependency in roadmap.open_ids
                and dependency not in members
                and dependency not in deps
            ):
                deps.append(dependency)
    return deps


def _state_values(
    track: str,
    roadmap: Roadmap,
    queues: dict[str, list[list[str]]],
    claims: dict[str, Claim],
    running: dict[str, str],
) -> tuple[str, str, str]:
    head = _head(queues, track) or "—"
    recorded = recorded_marker(roadmap, track)
    if recorded is not None and head != "—":
        head = roadmap.state_cells[track][1]
    deps = open_dependencies(head, roadmap) if head != "—" else []
    explicit = running.get(track)
    claim = claims.get(track)
    if explicit is not None and recorded_progress(explicit):
        can_start = explicit
    elif claim is not None:
        can_start = f"in progress in `{claim.worktree}`"
        if claim.ticket != head:
            can_start += f" ({claim.ticket})"
    elif explicit is not None:
        can_start = explicit
    elif head == "—":
        can_start = "no queued work"
    elif deps:
        can_start = f"no: {', '.join(deps)}"
    else:
        can_start = "yes: no open dependency"
    blocked = ", ".join(deps) if deps else "—"
    return head, can_start, blocked


def sync_text(text: str, *, claims: dict[str, Claim], running: dict[str, str]) -> str:
    roadmap = parse(text)
    queues, unplaced = _synced_queues(roadmap)
    if unplaced:
        raise SyncError(
            "unplaced ticket(s) with no delivery phase: "
            + ", ".join(unplaced)
            + "; add each to its track's queue row"
        )
    lines = list(roadmap.lines)
    for track in TRACKS:
        cells = [track, *roadmap.board[track]]
        for phase_index in range(len(PHASES)):
            cells[phase_index + 1] = _render_queue_cell(queues[track][phase_index])
        lines[roadmap.board_lines[track]] = _row_line(cells)
    for track in TRACKS:
        lines[roadmap.diagram_lines[track]] = _diagram_line(track, queues[track])
    ready = []
    for track in TRACKS:
        head = _head(queues, track)
        if head is None or open_dependencies(head, roadmap):
            continue
        if track in claims or track in running:
            continue
        ready.append(f"{head} (Track {track})")
    lines[roadmap.next_line] = "Next ready work: " + (", ".join(ready) if ready else "none ready")
    for track in TRACKS:
        cells = list(roadmap.state_cells[track])
        head, can_start, blocked = _state_values(track, roadmap, queues, claims, running)
        cells[1] = head
        cells[2] = can_start
        cells[6] = blocked
        lines[roadmap.state_lines[track]] = _row_line(cells)
    ending = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + ending


def check_sync(text: str) -> tuple[int, str]:
    """Return (status, diff). Status 1 when the claim-independent board is stale."""
    roadmap = parse(text)
    running: dict[str, str] = {}
    for track in TRACKS:
        marker = recorded_marker(roadmap, track)
        if marker is not None:
            running[track] = marker
        elif roadmap.state_cells[track][2].startswith("in progress in "):
            running[track] = roadmap.state_cells[track][2]
    try:
        expected = sync_text(text, claims={}, running=running)
    except SyncError as error:
        return 1, str(error)
    if expected == text:
        return 0, ""
    diff = "\n".join(
        unified_diff(
            expected.splitlines(),
            text.splitlines(),
            fromfile="expected",
            tofile="roadmap",
            lineterm="",
        )
    )
    return 1, diff
