"""
Ticket-ID placement checks for the roadmap tool.

The entry module ``roadmap_tool.py`` owns the CLI, git probes and readiness.
This private sibling keeps the tree scan under the governance module size
threshold, mirroring ``_roadmap_audits.py``.

The rule lives in the roadmap's Rules: ticket IDs stay allowed only in the
roadmap, the audits, ``docs/planning/``, commit messages and branch names.
Everywhere else code, test data and shipped prose use behavior names. The
detector covers the schedule prefixes in either case, standalone or
embedded in a longer name at an underscore, hyphen or lowercase-letter
boundary (the audit-finding style examples in the detector tests show the
shapes); the boundary keeps ordinary words such as ``visa42`` out. Audit
finding labels are not schedule tickets; module rule 29 already governs
them inside modules.

Allowance is exact and scoped:

* paths the rule itself allows (any ``roadmap.md``, ``docs/planning/`` and
  the three audits), plus released history sections of the changelog;
* an exact ``(path, value)`` keep in the machine-readable inventory
  section of ``docs/planning/ticket-id-exceptions.md``, which the checker
  loads at runtime — a declared contract-step
  spelling outside its listed locations fails, including under an
  unlisted ``-v<n>`` suffix, and one kept value never covers a second
  ticket joined to it by a hyphen.

Tracked paths are name-checked whatever their suffix; contents are
scanned in files that decode as UTF-8 text, lockfiles and binary assets
aside, and symlinks are never followed. Known limit: a base64 or SRI
digest written into scanned prose can contain a capitalised ticket-like
fragment and fails closed; digests belong in the excluded lockfiles. The
detector holds no keeps of its own; the self-tests' explicit detection
examples are inventoried like every other keep.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from _roadmap_audits import AUDIT_FILES
from _roadmap_state import RoadmapError

ROOT = Path(__file__).resolve().parents[1]

# A ticket id at a word boundary in either case, or capitalised after a
# lowercase letter inside a longer name. The slug tail keeps a full
# contract-step id as one token.
TICKET_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:[Ss][Aa]|[Qq][Ss][Tt])\d+[A-Za-z0-9]*(?:-[A-Za-z0-9]+)*"
    r"|(?<=[a-z])(?:S[Aa]|Q[Ss][Tt])\d+[A-Za-z0-9]*(?:-[A-Za-z0-9]+)*"
)

ALLOWED_PREFIXES = ("docs/planning/",)
RELEASED_CHANGELOG_RE = re.compile(r"^- v\d+\.\d+\.\d+ — released")
LOCKFILE_NAMES = {"poetry.lock", "package-lock.json", "pnpm-lock.yaml"}
BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".webp",
    ".avif",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".otf",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".whl",
    ".mp4",
    ".mov",
    ".so",
    ".dylib",
    ".pyc",
    ".lock",
}

# Exact (path, value) keeps. Values are lowercased tokens as they appear
# at that path; the full inventory is mirrored in
# docs/planning/ticket-id-exceptions.md and parity-checked by test.
INVENTORY_PATH = "docs/planning/ticket-id-exceptions.md"
INVENTORY_HEADING = "## Enumerated step-identity keeps"
BACKTICK_RE = re.compile(r"`([^`]+)`")


def load_exceptions(root: Path) -> dict[str, frozenset[str]]:
    """
    Derive the enforced (path, value) keeps from the documented inventory.

    The inventory     section of ``docs/planning/ticket-id-exceptions.md``
    carries one bullet per path: ``Keep `value`, ... in `path`.`` Values
    are lowercased ticket tokens; the path is the bullet's last token.
    Removing a value from the document withdraws the keep.
    """
    path = root / INVENTORY_PATH
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        raise RoadmapError(f"{path}: unreadable ticket-id inventory: {error}") from error
    if INVENTORY_HEADING not in lines:
        raise RoadmapError(f"{path}: ticket-id inventory heading is missing")
    section = lines[lines.index(INVENTORY_HEADING) + 1 :]
    bullets: list[str] = []
    for line in section:
        if line.startswith("## "):
            break
        if line.startswith("- "):
            bullets.append(line[2:])
        elif bullets and line.strip():
            bullets[-1] += " " + line.strip()
    exceptions: dict[str, frozenset[str]] = {}
    for bullet in bullets:
        tokens = [token.strip() for token in BACKTICK_RE.findall(bullet)]
        if len(tokens) < 2 or "." not in tokens[-1]:
            raise RoadmapError(f"{path}: malformed inventory bullet: {bullet[:80]!r}")
        values = frozenset(token.lower() for token in tokens[:-1])
        if tokens[-1] in exceptions:
            raise RoadmapError(f"{path}: duplicate inventory path: {tokens[-1]}")
        exceptions[tokens[-1]] = values
    if not exceptions:
        raise RoadmapError(f"{path}: ticket-id inventory is empty")
    return exceptions


def _path_allowed(relative: str) -> bool:
    """Return whether the rule itself allows ticket ids at this path."""
    if relative in AUDIT_FILES.values() or Path(relative).name == "roadmap.md":
        return True
    return relative.startswith(ALLOWED_PREFIXES)


def _scannable(relative: str) -> bool:
    """Return whether a tracked path joins the text scan."""
    if Path(relative).name in LOCKFILE_NAMES:
        return False
    return Path(relative).suffix not in BINARY_SUFFIXES


def _excepted(
    relative: str,
    token: str,
    keeps: dict[str, frozenset[str]],
) -> bool:
    """Return whether an exact (path, value) keep covers this token."""
    return token in keeps.get(relative, frozenset())


def ticket_id_problems(
    root: Path,
    tracked: Iterable[str],
    exceptions: dict[str, frozenset[str]] | None = None,
) -> list[str]:
    """Return ticket-ID placement violations across the tracked tree."""
    keeps = load_exceptions(root) if exceptions is None else exceptions
    problems: list[str] = []
    for relative in sorted(tracked):
        if _path_allowed(relative):
            continue
        for match in TICKET_RE.finditer(relative):
            token = match.group(0).lower()
            if not _excepted(relative, token, keeps):
                problems.append(f"{relative}: ticket id in path: {match.group(0)!r}")
        if not _scannable(relative) or (root / relative).is_symlink():
            continue
        try:
            lines = (root / relative).read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError:
            continue
        except OSError as error:
            raise RoadmapError(f"{relative}: unreadable ticket-id scan: {error}") from error
        released = False
        for lineno, line in enumerate(lines, start=1):
            if relative == "CHANGELOG.md":
                if RELEASED_CHANGELOG_RE.match(line):
                    released = True
                if released:
                    continue
            for match in TICKET_RE.finditer(line):
                token = match.group(0).lower()
                if not _excepted(relative, token, keeps):
                    problems.append(f"{relative}:{lineno}: carries ticket id {match.group(0)!r}")
    return list(dict.fromkeys(problems))


def check_ids(
    tracked: Iterable[str],
    root: Path = ROOT,
    exceptions: dict[str, frozenset[str]] | None = None,
) -> None:
    """Refuse ticket ids outside the allowed paths and scoped keeps."""
    problems = ticket_id_problems(root, tracked, exceptions)
    if problems:
        raise RoadmapError("\n".join(problems))
