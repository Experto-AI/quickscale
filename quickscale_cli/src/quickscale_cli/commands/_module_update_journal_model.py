"""Schema and identity of the module-update journal.

Implementation detail of :mod:`quickscale_cli.commands._module_update_journal`.
The closed-schema constants, record types and path helpers live in their
own leaf module, so the journal hub and its staging sibling can both
import them without a cycle.
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

UPDATE_JOURNAL_RELATIVE_PATH = Path(".quickscale") / "update-journal.yml"
UPDATE_JOURNAL_TEMP_RELATIVE_PATH = UPDATE_JOURNAL_RELATIVE_PATH.with_suffix(".tmp")
UPDATE_STAGING_RELATIVE_PATH = Path(".quickscale") / "update-staging"
_UNSTAGE_ARGV = ("git", "rm", "-r", "--cached", "--ignore-unmatch", "-f", "-q", "--")

_JOURNAL_VERSION = "4"
_LEGACY_JOURNAL_VERSIONS = frozenset({"1", "2", "3"})
_TOP_LEVEL_KEYS = frozenset(
    {
        "version",
        "id",
        "pre_update_head",
        "started_at",
        "modules",
        "outputs",
        "phase",
        "intents",
        "state_intent",
        "publications",
        "publications_recorded",
    }
)
_MODULE_KEYS = frozenset({"name", "version", "branch", "commit_sha"})

PHASE_PREPARED = "prepared"
PHASE_MUTATING = "mutating"
PHASE_FINISHING = "finishing"
PHASE_COMMITTED = "committed"
_JOURNAL_PHASES = frozenset(
    {PHASE_PREPARED, PHASE_MUTATING, PHASE_FINISHING, PHASE_COMMITTED}
)
_TRANSACTION_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
_DIGEST_PATTERN = re.compile(r"(?:blob256|tree256):[0-9a-f]{64}\Z")


class _UpdateJournalError(RuntimeError):
    """The update journal is malformed or could not be written."""


@dataclass(frozen=True)
class _ModuleUpdateTarget:
    """One module's verified target in a journaled update set."""

    name: str
    version: str
    branch: str
    commit_sha: str


@dataclass(frozen=True)
class _UpdateJournal:
    """The recorded intent of one interrupted update transaction.

    ``outputs`` maps a project-relative tracking path to every content digest
    the transaction wrote there.  A resume accepts a changed tracking path only
    when its current digest matches the pre-update baseline, one of these
    recorded outputs, or its recorded intended image.  ``intents`` maps a
    project-relative path to the image the transaction planned to publish
    before it published; ``phase`` names the transaction's durable progress.
    ``publications`` maps a path to the digests a publish callback recorded
    after its rename landed, kept separate from outputs ownership history
    (which also carries superseded intents).  ``publications_recorded`` is
    false for journals written before that separation, whose outputs order
    cannot prove whether a publication landed.  Legacy journals carry no
    phase or intents and gain no new authority.
    """

    transaction_id: str
    pre_update_head: str
    targets: tuple[_ModuleUpdateTarget, ...]
    started_at: str
    outputs: dict[str, tuple[str, ...]] = field(default_factory=dict)
    phase: str = PHASE_PREPARED
    intents: dict[str, str] = field(default_factory=dict)
    state_intent: str | None = None
    publications: dict[str, tuple[str, ...]] = field(default_factory=dict)
    publications_recorded: bool = False


def _digest_bytes(data: bytes) -> str:
    """Return the journal's stable ``blob256:`` image token for *data*."""
    return "blob256:" + hashlib.sha256(data).hexdigest()


def _update_journal_path(project_path: Path) -> Path:
    """Return the journal path inside *project_path*."""
    return Path(project_path) / UPDATE_JOURNAL_RELATIVE_PATH


def _update_journal_present(project_path: Path) -> bool:
    """Return whether a journal is present, including a dangling link.

    Inspects the path with ``lstat`` so an uninspectable journal raises a
    path-specific refusal instead of being mistaken for absence.  The update
    preflight uses this instead of ``Path.exists`` so a present but invalid
    journal still reaches the loader's refusal.
    """
    path = _update_journal_path(project_path)
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the update journal {path}: {error}. "
            "Fix or remove it before updating modules."
        ) from error
    return True


def _clear_update_journal(project_path: Path) -> None:
    """Remove the journal after its transaction completed or rolled back.

    Raises:
        _UpdateJournalError: When the journal file cannot be removed.
    """
    path = _update_journal_path(project_path)
    try:
        path.unlink(missing_ok=True)
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to clear the update journal {path}: {error}"
        ) from error
