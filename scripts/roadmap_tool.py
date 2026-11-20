#!/usr/bin/env python3
"""
Roadmap state tool: schedule controls, readiness, claims and board sync.

The roadmap stays the place people read the schedule. ``check`` runs the
structural controls that used to live in
``quickscale_core/tests/test_roadmap_consistency.py``. ``ready [--json]``
reports each track's written queue head, whether it can start, its open
dependencies, RUNNING/IDLE evidence and overlaps from exact Files/Ownership
paths. ``claim`` and ``release`` own ``<git-dir>/track-active``; a claim less
than 12 hours old blocks a second claim. ``sync [--check]`` writes the Track
board queues, the diagram, the Next ready work line and the Track states rows;
``--check`` fails when the claim-independent parts are stale.

Exit codes: 0 clean, 1 stale or invalid roadmap, 2 unreadable input or usage.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from _roadmap_state import (
    TRACKS,
    Claim,
    Entry,
    Roadmap,
    RoadmapError,
    board_queues,
    check_sync,
    open_dependencies,
    parse,
    sync_text,
    unplaced_tickets,
    validate,
)

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ROADMAP = ROOT / "docs/technical/roadmap.md"
CLAIM_HOURS = 12
FIELD_RE = re.compile(
    r"\*\*(Files|Ownership)\*\*(.*?)(?=\*\*[A-Za-z][^*\n]*\*\*|\n\s*\n|$)",
    re.DOTALL,
)


class ClaimError(RoadmapError):
    """A track claim is refused or invalid."""


class GitError(RoadmapError):
    """A git read needed for readiness or claims failed."""


@dataclass(frozen=True)
class Worktree:
    path: Path
    git_dir: Path
    branch: str | None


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


def base_branch(worktrees: list[Worktree]) -> str:
    """Return the first worktree's branch, refusing a detached checkout."""
    if not worktrees:
        raise GitError("no git worktrees found")
    if not worktrees[0].branch:
        raise GitError("the first git worktree has no branch; cannot determine the base branch")
    return worktrees[0].branch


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


def current_claims(worktrees: list[Worktree], now: datetime | None = None) -> dict[str, Claim]:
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
    tickets = [item.strip() for item in ticket.split("+") if item.strip()]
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
    path = worktree.git_dir / "track-active"
    lock_path = worktree.git_dir / "track-active.lock"
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            content = path.read_text(encoding="utf-8").strip() if path.exists() else ""
            modified = path.stat().st_mtime if path.exists() else None
            age = (
                max(
                    0.0,
                    (moment - datetime.fromtimestamp(modified, tz=UTC)).total_seconds(),
                )
                if modified is not None
                else None
            )
            existing = content.split()[0] if content.split() else ""
            if content and age is not None and age < CLAIM_HOURS * 3600:
                raise ClaimError(
                    f"Track {track} is claimed by {existing} ({_age(age)} old) in {path}"
                )
            with path.open("w", encoding="utf-8") as handle:
                handle.write(f"{ticket} {moment.astimezone().isoformat(timespec='seconds')}\n")
                handle.flush()
                os.fsync(handle.fileno())
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    return Claim(ticket, worktree.path.name, path, 0.0, True)


def release_track(track: str, worktrees: list[Worktree]) -> bool:
    worktree = worktree_for_track(track, worktrees)
    if worktree is None:
        raise ClaimError(f"no worktree named for Track {track}")
    path = worktree.git_dir / "track-active"
    lock_path = worktree.git_dir / "track-active.lock"
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            if not path.exists():
                return False
            path.unlink()
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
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
    ahead = _run_git(worktree.path, "rev-list", "--count", f"{base}..HEAD").strip()
    if ahead and ahead != "0":
        return True, f"{ahead} commit(s) not on {base} in {worktree.path}"
    if claim is not None:
        return False, (f"stale claim {claim.ticket} ({_age(claim.age_seconds)}) in {worktree.path}")
    return False, f"idle in {worktree.path}"


def _running_marker(track: str, worktrees: list[Worktree], base: str, now: datetime) -> str | None:
    worktree = worktree_for_track(track, worktrees)
    if worktree is None:
        return None
    claim = read_claim(worktree, now)
    if claim is not None and claim.fresh:
        return None
    dirty = _run_git(worktree.path, "status", "--porcelain")
    if dirty.strip():
        return f"in progress in `{worktree.path.name}` (dirty tree)"
    ahead = _run_git(worktree.path, "rev-list", "--count", f"{base}..HEAD").strip()
    if ahead and ahead != "0":
        return f"in progress in `{worktree.path.name}` ({ahead} commits ahead)"
    return None


def _field_text(ticket: Entry) -> str:
    return "\n".join(match.group(2) for match in FIELD_RE.finditer(ticket.body))


def files_for(ticket: Entry, tracked: set[str]) -> set[str]:
    """Exact, git-tracked Files/Ownership paths; wildcards prove nothing."""
    paths: set[str] = set()
    for token in re.findall(r"`([^`]+)`", _field_text(ticket)):
        token = token.strip()
        if token and token in tracked:
            paths.add(token)
    return paths


def ready_report(
    roadmap: Roadmap,
    *,
    tracked: set[str],
    worktrees: list[Worktree],
    now: datetime | None = None,
) -> dict[str, object]:
    moment = now or datetime.now(UTC)
    base = base_branch(worktrees)
    queues = board_queues(roadmap)
    tracks = []
    for track in TRACKS:
        head = None
        for phase in queues[track]:
            if phase:
                head = phase[0]
                break
        deps = open_dependencies(head, roadmap) if head is not None else []
        running, evidence = _running_evidence(track, worktrees, base, moment)
        marker = roadmap.state_cells[track][2]
        if not running and marker.startswith("in progress"):
            running, evidence = True, f"roadmap records: {marker}"
        tracks.append(
            {
                "track": track,
                "head": head,
                "can_start": head is not None and not deps and not running,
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
            if args.check:
                status, diff = check_sync(text)
                if status:
                    print(diff)
                    print(
                        "ERROR: roadmap board is stale; run `python scripts/roadmap_tool.py sync`",
                        file=sys.stderr,
                    )
                else:
                    print("roadmap board: ok")
                return status
            roadmap = parse(text)
            worktrees = list_worktrees(ROOT)
            base = base_branch(worktrees)
            claims = current_claims(worktrees)
            moment = datetime.now(UTC)
            running = {}
            for track in TRACKS:
                if track in claims:
                    continue
                marker = _running_marker(track, worktrees, base, moment)
                if marker is None:
                    existing = roadmap.state_cells[track][2]
                    if existing.startswith("in progress"):
                        marker = existing
                if marker is not None:
                    running[track] = marker
            updated = sync_text(text, claims=claims, running=running)
            unplaced = unplaced_tickets(roadmap)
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
