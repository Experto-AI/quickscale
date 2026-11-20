#!/usr/bin/env python3
"""
Roadmap state tool: schedule controls, readiness, claims and board sync.

The roadmap stays the place people read the schedule. This tool derives the
machine-checkable view that used to live in
``quickscale_core/tests/test_roadmap_consistency.py``:

``check``
    Validate ticket entries, the one canonical schedule, schedule coverage and
    acyclic dependencies. No board state is required.
``ready [--json]``
    Per track: the queue head from the Track board queues, whether it can
    start, its open dependencies, RUNNING/IDLE evidence, and overlaps between
    open tasks by the backticked paths on their Files/Ownership line.
``claim <track> <id>`` / ``release <track>``
    Own ``<git-dir>/track-active`` in the ``track-?N`` worktree. A claim less
    than 12 hours old blocks a second claim.
``sync [--check]``
    Write every open scheduled task into its track's queue row, then rewrite
    the diagram, the Next ready work line and the Track states rows. With
    ``--check`` it fails when the claim-independent parts are stale.

Exit codes: 0 clean, 1 stale or invalid roadmap, 2 unreadable input or usage.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from difflib import unified_diff
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROADMAP = ROOT / "docs/technical/roadmap.md"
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
CLAIM_HOURS = 12
FIELD_RE = re.compile(
    r"\*\*(Files|Ownership)\*\*(.*?)(?=\*\*[A-Za-z][^*\n]*\*\*|\n\s*\n|$)",
    re.DOTALL,
)


class RoadmapError(Exception):
    """Base error for roadmap state the tool cannot use."""


class ClaimError(RoadmapError):
    """A track claim is refused or invalid."""


class SyncError(RoadmapError):
    """The board, diagram or track-state table cannot be rendered."""


class GitError(RoadmapError):
    """A git read needed for readiness or claims failed."""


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
class Worktree:
    path: Path
    git_dir: Path
    branch: str | None


@dataclass(frozen=True)
class Claim:
    ticket: str
    worktree: str
    path: Path
    age_seconds: float
    fresh: bool


@dataclass(frozen=True)
class Roadmap:
    text: str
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


def validate(text: str) -> tuple[dict[str, Row], dict[str, Entry], tuple[str, ...]]:
    """Run the structural controls and return the schedule and ticket map."""
    lines = tuple(text.splitlines())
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


def _diagram(
    lines: tuple[str, ...],
) -> tuple[dict[str, int], int]:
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
        text=text,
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
        if body.startswith(f"{phase}.") or body.startswith(f"{phase} "):
            return phase_index
    return None


def _render_queues(
    roadmap: Roadmap,
) -> tuple[dict[str, list[list[str]]], list[str]]:
    queues: dict[str, list[list[str]]] = {track: [[], [], []] for track in TRACKS}
    covered: dict[str, set[str]] = {track: set() for track in TRACKS}
    for track in TRACKS:
        for phase_index, cell in enumerate(roadmap.board[track]):
            for token in _tokens(cell):
                remaining = [
                    ticket
                    for ticket in _ids(token)
                    if ticket in roadmap.open_ids and ticket not in covered[track]
                ]
                if not remaining:
                    continue
                normalized = "+".join(remaining)
                queues[track][phase_index].append(normalized)
                covered[track].update(remaining)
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


def _head(queues: dict[str, list[list[str]]], track: str) -> str | None:
    for phase in queues[track]:
        if phase:
            return phase[0]
    return None


def _open_dependencies(token: str, roadmap: Roadmap) -> list[str]:
    deps: list[str] = []
    for ticket in _ids(token):
        row = roadmap.rows.get(ticket)
        if row is None:
            continue
        for dependency in row.depends_on:
            if dependency in roadmap.open_ids and dependency not in deps:
                deps.append(dependency)
    return deps


def _state_values(
    track: str,
    roadmap: Roadmap,
    queues: dict[str, list[list[str]]],
    claims: dict[str, Claim],
) -> tuple[str, str, str]:
    head = _head(queues, track) or "—"
    deps = _open_dependencies(head, roadmap) if head != "—" else []
    claim = claims.get(track)
    if claim is not None:
        can_start = f"in progress in `{claim.worktree}`"
        if claim.ticket != head:
            can_start += f" ({claim.ticket})"
    elif head == "—":
        can_start = "no queued work"
    elif deps:
        can_start = f"no: {', '.join(deps)}"
    else:
        can_start = "yes: no open dependency"
    blocked = ", ".join(deps) if deps else "—"
    return head, can_start, blocked


def sync_text(text: str, *, claims: dict[str, Claim]) -> str:
    roadmap = parse(text)
    queues, _ = _render_queues(roadmap)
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
        if head is None or _open_dependencies(head, roadmap):
            continue
        ready.append(f"{head} (Track {track})")
    lines[roadmap.next_line] = "Next ready work: " + (", ".join(ready) if ready else "none ready")
    for track in TRACKS:
        cells = list(roadmap.state_cells[track])
        head, can_start, blocked = _state_values(track, roadmap, queues, claims)
        cells[1] = head
        cells[2] = can_start
        cells[6] = blocked
        lines[roadmap.state_lines[track]] = _row_line(cells)
    ending = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + ending


def _normalize_claim_cells(text: str, expected_text: str, claims: dict[str, Claim]) -> str:
    actual = parse(text)
    expected = parse(expected_text)
    lines = list(actual.lines)
    for track in claims:
        if track not in actual.state_cells:
            continue
        cells = list(actual.state_cells[track])
        cells[2] = expected.state_cells[track][2]
        lines[actual.state_lines[track]] = _row_line(cells)
    ending = "\n" if text.endswith("\n") else ""
    return "\n".join(lines) + ending


def check_sync(text: str, *, claims: dict[str, Claim]) -> tuple[int, str]:
    """Return (status, diff). Status 1 when the board is stale."""
    expected = sync_text(text, claims={})
    actual = text if not claims else _normalize_claim_cells(text, expected, claims)
    if actual == expected:
        return 0, ""
    diff = "\n".join(
        unified_diff(
            expected.splitlines(),
            actual.splitlines(),
            fromfile="expected",
            tofile="roadmap",
            lineterm="",
        )
    )
    return 1, diff


def _run_git(cwd: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError) as error:
        raise GitError(f"git {' '.join(args)} failed in {cwd}: {error}") from error


def list_worktrees(root: Path = ROOT) -> list[Worktree]:
    output = _run_git(root, "worktree", "list", "--porcelain")
    worktrees: list[Worktree] = []
    for block in output.strip().split("\n\n"):
        fields: dict[str, str] = {}
        for line in block.splitlines():
            key, _, value = line.partition(" ")
            fields[key] = value
        if "worktree" not in fields:
            continue
        path = Path(fields["worktree"])
        branch = fields.get("branch", "")
        if branch.startswith("refs/heads/"):
            branch = branch[len("refs/heads/") :]
        git_dir = Path(_run_git(path, "rev-parse", "--git-dir").strip())
        if not git_dir.is_absolute():
            git_dir = (path / git_dir).resolve()
        worktrees.append(Worktree(path, git_dir, branch or None))
    return worktrees


def tracked_files(root: Path = ROOT) -> set[str]:
    return {path for path in _run_git(root, "ls-files", "-z").split("\0") if path}


def worktree_for_track(track: str, worktrees: list[Worktree]) -> Worktree | None:
    pattern = re.compile(rf"(?:^|[-_.])track-?{re.escape(track)}$", re.IGNORECASE)
    matches = [worktree for worktree in worktrees if pattern.search(worktree.path.name)]
    if len(matches) > 1:
        raise ClaimError(
            "multiple worktrees match Track "
            f"{track}: {', '.join(str(match.path) for match in matches)}"
        )
    return matches[0] if matches else None


def read_claim(worktree: Worktree, now: datetime) -> Claim | None:
    path = worktree.git_dir / "track-active"
    if not path.exists():
        return None
    content = path.read_text(encoding="utf-8").strip()
    fields = content.split()
    ticket = fields[0] if fields else ""
    modified = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    age = max(0.0, (now - modified).total_seconds())
    return Claim(
        ticket=ticket,
        worktree=worktree.path.name,
        path=path,
        age_seconds=age,
        fresh=age < CLAIM_HOURS * 3600,
    )


def current_claims(
    worktrees: list[Worktree],
    now: datetime | None = None,
) -> dict[str, Claim]:
    moment = now or datetime.now(UTC)
    claims: dict[str, Claim] = {}
    for track in TRACKS:
        worktree = worktree_for_track(track, worktrees)
        if worktree is None:
            continue
        claim = read_claim(worktree, moment)
        if claim is not None and claim.fresh:
            claims[track] = claim
    return claims


def claim_track(
    track: str,
    ticket: str,
    roadmap: Roadmap,
    worktrees: list[Worktree],
    now: datetime | None = None,
) -> Claim:
    moment = now or datetime.now(UTC)
    tickets = _ids(ticket)
    if not tickets:
        raise ClaimError("empty ticket")
    for item in tickets:
        row = roadmap.rows.get(item)
        if row is None or item not in roadmap.open_ids:
            raise ClaimError(f"unknown or closed ticket: {item}")
        if row.track != track:
            raise ClaimError(f"{item} is on Track {row.track}, not Track {track}")
    worktree = worktree_for_track(track, worktrees)
    if worktree is None:
        raise ClaimError(f"no worktree named for Track {track}")
    existing = read_claim(worktree, moment)
    if existing is not None and existing.fresh:
        raise ClaimError(
            f"Track {track} is claimed by {existing.ticket} "
            f"({_age(existing.age_seconds)} old) in {existing.path}"
        )
    path = worktree.git_dir / "track-active"
    path.write_text(
        f"{ticket} {moment.astimezone().isoformat(timespec='seconds')}\n",
        encoding="utf-8",
    )
    return Claim(ticket, worktree.path.name, path, 0.0, True)


def release_track(track: str, worktrees: list[Worktree]) -> bool:
    worktree = worktree_for_track(track, worktrees)
    if worktree is None:
        raise ClaimError(f"no worktree named for Track {track}")
    path = worktree.git_dir / "track-active"
    if not path.exists():
        return False
    path.unlink()
    return True


def _age(seconds: float) -> str:
    hours, remainder = divmod(int(max(0.0, seconds)), 3600)
    minutes = remainder // 60
    return f"{hours}h{minutes:02d}m"


def _running_evidence(
    track: str, worktrees: list[Worktree], base: str, now: datetime
) -> tuple[bool, str]:
    worktree = worktree_for_track(track, worktrees)
    if worktree is None:
        return False, "no track worktree"
    claim = read_claim(worktree, now)
    if claim is not None and claim.fresh:
        return True, (f"fresh claim {claim.ticket} ({_age(claim.age_seconds)}) in {worktree.path}")
    dirty = _run_git(worktree.path, "status", "--porcelain")
    if dirty.strip():
        return True, (f"dirty tree ({len(dirty.splitlines())} path(s)) in {worktree.path}")
    if base != "HEAD":
        ahead = _run_git(worktree.path, "rev-list", "--count", f"{base}..HEAD").strip()
        if ahead and ahead != "0":
            return True, f"{ahead} commit(s) not on {base} in {worktree.path}"
    if claim is not None:
        return False, (f"stale claim {claim.ticket} ({_age(claim.age_seconds)}) in {worktree.path}")
    return False, f"idle in {worktree.path}"


def _field_text(ticket: Entry) -> str:
    return "\n".join(match.group(2) for match in FIELD_RE.finditer(ticket.body))


def files_for(ticket: Entry, tracked: set[str]) -> set[str]:
    """Resolve the backticked Files/Ownership paths that git tracks."""
    paths: set[str] = set()
    for token in re.findall(r"`([^`]+)`", _field_text(ticket)):
        token = token.strip()
        if not token:
            continue
        if token in tracked:
            paths.add(token)
        elif token.endswith("/"):
            paths.update(path for path in tracked if path.startswith(token))
        elif "*" in token or "?" in token:
            paths.update(path for path in tracked if PurePosixPath(path).match(token))
        else:
            paths.update(path for path in tracked if path.startswith(token + "/"))
    return paths


def ready_report(
    roadmap: Roadmap,
    *,
    tracked: set[str],
    worktrees: list[Worktree],
    now: datetime | None = None,
) -> dict[str, object]:
    moment = now or datetime.now(UTC)
    base = worktrees[0].branch if worktrees and worktrees[0].branch else "HEAD"
    queues, _ = _render_queues(roadmap)
    tracks = []
    for track in TRACKS:
        head = _head(queues, track)
        deps = _open_dependencies(head, roadmap) if head is not None else []
        running, evidence = _running_evidence(track, worktrees, base, moment)
        tracks.append(
            {
                "track": track,
                "head": head,
                "can_start": head is not None and not deps,
                "blocked_by": deps,
                "status": "RUNNING" if running else "IDLE",
                "evidence": evidence,
            }
        )
    tasks = {}
    unproven = []
    for ticket in roadmap.open_ids:
        paths = files_for(roadmap.entries[ticket], tracked)
        tasks[ticket] = {
            "files": "proven" if paths else "unproven",
            "paths": sorted(paths),
        }
        if not paths:
            unproven.append(ticket)
    overlaps = []
    open_ids = list(roadmap.open_ids)
    for index, first in enumerate(open_ids):
        for second in open_ids[index + 1 :]:
            shared = set(tasks[first]["paths"]) & set(tasks[second]["paths"])
            if shared:
                overlaps.append({"a": first, "b": second, "paths": sorted(shared)})
    return {
        "base_branch": base,
        "tracks": tracks,
        "tasks": tasks,
        "unproven": unproven,
        "overlaps": overlaps,
    }


def format_ready(report: dict[str, object]) -> str:
    lines = [f"Base branch: {report['base_branch']}"]
    for track in report["tracks"]:
        blocked = ", ".join(track["blocked_by"]) or "—"
        can_start = "yes" if track["can_start"] else "no"
        lines.append(
            f"Track {track['track']}: head {track['head'] or '—'} | "
            f"can start: {can_start} | blocked by: {blocked} | "
            f"{track['status']} — {track['evidence']}"
        )
    for ticket in report["unproven"]:
        lines.append(f"{ticket} files: unproven")
    if report["overlaps"]:
        lines.append("Overlaps:")
        for overlap in report["overlaps"]:
            lines.append(f"  {overlap['a']} + {overlap['b']}: {', '.join(overlap['paths'])}")
    else:
        lines.append("No overlaps.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="roadmap_tool.py",
        description="Validate the roadmap and derive or write its live state.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("check", help="validate the schedule structure")
    ready_parser = subparsers.add_parser("ready", help="report track readiness")
    ready_parser.add_argument("--json", action="store_true", help="emit JSON")
    claim_parser = subparsers.add_parser("claim", help="write a track claim")
    claim_parser.add_argument("track", choices=TRACKS)
    claim_parser.add_argument("ticket")
    release_parser = subparsers.add_parser("release", help="remove a track claim")
    release_parser.add_argument("track", choices=TRACKS)
    sync_parser = subparsers.add_parser("sync", help="write the board into the roadmap")
    sync_parser.add_argument("--check", action="store_true", help="fail when the board is stale")
    args = parser.parse_args(argv)
    try:
        text = DEFAULT_ROADMAP.read_text(encoding="utf-8")
        if args.command == "check":
            validate(text)
            print("roadmap schedule: ok")
            return 0
        if args.command == "ready":
            report = ready_report(
                parse(text),
                tracked=tracked_files(ROOT),
                worktrees=list_worktrees(ROOT),
            )
            print(
                json.dumps(report, indent=2, sort_keys=True) if args.json else format_ready(report)
            )
            return 0
        if args.command == "claim":
            claim = claim_track(args.track, args.ticket, parse(text), list_worktrees(ROOT))
            print(f"claimed Track {args.track}: {claim.ticket} in {claim.path}")
            return 0
        if args.command == "release":
            if release_track(args.track, list_worktrees(ROOT)):
                print(f"released Track {args.track}")
            else:
                print(f"Track {args.track} has no claim")
            return 0
        if args.command == "sync":
            roadmap = parse(text)
            claims = current_claims(list_worktrees(ROOT))
            if args.check:
                status, diff = check_sync(text, claims=claims)
                if status:
                    print(diff)
                    print(
                        "ERROR: roadmap board is stale; run `python scripts/roadmap_tool.py sync`",
                        file=sys.stderr,
                    )
                else:
                    print("roadmap board: ok")
                return status
            updated = sync_text(text, claims=claims)
            _, unplaced = _render_queues(roadmap)
            if unplaced:
                print(f"unplaced (no delivery phase): {', '.join(unplaced)}")
            if updated == text:
                print("roadmap board: ok")
            else:
                DEFAULT_ROADMAP.write_text(updated, encoding="utf-8")
                print(f"updated {DEFAULT_ROADMAP}")
            return 0
    except GitError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    except (RoadmapError, AssertionError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
