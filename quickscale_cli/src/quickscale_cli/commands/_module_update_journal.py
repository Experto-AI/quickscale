"""Update journal for the module-set transaction.

The journal records the module set, the pre-update commit, each target, the
transaction's phase, the intended and published images of every tracked
replacement and the state writer's exact published bytes before its rename.  It
is recovery intent only; ``.quickscale/state.yml`` stays the sole applied-state
owner.  A completed update clears the journal after its set commit, a resumed
complete proof clears a lost receipt, and a ``committed`` record whose proof
fails refuses recovery and keeps the record.  A commit or an unrecorded change
to a path the resume would restore refuses the resume instead of overwriting it.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import subprocess
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping
from uuid import uuid4

import yaml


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


def _journal_payload(journal: _UpdateJournal) -> dict[str, object]:
    """Return the closed-schema YAML payload for *journal*."""
    return {
        "version": _JOURNAL_VERSION,
        "id": journal.transaction_id,
        "pre_update_head": journal.pre_update_head,
        "started_at": journal.started_at,
        "modules": [
            {
                "name": target.name,
                "version": target.version,
                "branch": target.branch,
                "commit_sha": target.commit_sha,
            }
            for target in journal.targets
        ],
        "phase": journal.phase,
        "outputs": {
            relative: list(digests)
            for relative, digests in sorted(journal.outputs.items())
        },
        "intents": dict(sorted(journal.intents.items())),
        "state_intent": journal.state_intent,
        "publications": {
            relative: list(digests)
            for relative, digests in sorted(journal.publications.items())
        },
        "publications_recorded": journal.publications_recorded,
    }


def _save_update_journal(project_path: Path, journal: _UpdateJournal) -> None:
    """Atomically replace the journal file with *journal*.

    Raises:
        _UpdateJournalError: When the journal cannot be written.
    """
    path = _update_journal_path(project_path)
    temp_path = Path(project_path) / UPDATE_JOURNAL_TEMP_RELATIVE_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.write_text(
            yaml.safe_dump(
                _journal_payload(journal), default_flow_style=False, sort_keys=False
            )
        )
        temp_path.replace(path)
    except OSError as error:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        raise _UpdateJournalError(
            f"Failed to write the update journal {path}: {error}"
        ) from error


def _write_update_journal(
    project_path: Path,
    *,
    pre_update_head: str,
    targets: tuple[_ModuleUpdateTarget, ...],
    started_at: str | None = None,
    transaction_id: str | None = None,
) -> _UpdateJournal:
    """Write the transaction journal before the first module pull.

    Raises:
        _UpdateJournalError: When the journal cannot be written or records no
            module target.
    """
    if not targets:
        raise _UpdateJournalError(
            "Cannot write an update journal without a module target."
        )
    recorded = _UpdateJournal(
        transaction_id=transaction_id or uuid4().hex,
        pre_update_head=pre_update_head,
        targets=targets,
        started_at=started_at or datetime.now(timezone.utc).isoformat(),
        publications_recorded=True,
    )
    _save_update_journal(project_path, recorded)
    return recorded


def _append_update_journal_outputs(
    project_path: Path, outputs: Mapping[str, str]
) -> _UpdateJournal | None:
    """Record content digests of files the interrupted transaction wrote.

    A resume restores the transaction's tracking paths from the pre-update
    baseline; a path whose current digest matches neither that baseline nor one
    of these recorded outputs is refused, so the restore cannot discard
    operator work as if it were the transaction's own.  Re-recording a
    known digest makes it the path's most recent recorded output, so the
    last entry always names the latest recording event for that path.

    Returns the updated journal, or ``None`` when no journal is pending.
    """
    journal = _load_update_journal(project_path)
    if journal is None:
        return None

    merged = dict(journal.outputs)
    for relative, digest in sorted(outputs.items()):
        known = merged.get(relative, ())
        merged[relative] = (*[item for item in known if item != digest], digest)
    if merged == journal.outputs:
        return journal

    updated = replace(journal, outputs=merged)
    _save_update_journal(project_path, updated)
    return updated


def _record_update_journal_publication(
    project_path: Path, relative: str, digest: str
) -> _UpdateJournal | None:
    """Record one post-rename publication receipt atomically with its output.

    A publish callback runs this only after its rename landed, so the
    receipt stays distinct from outputs ownership history (which also
    carries superseded intents that never landed).  Both entries land in
    one journal save, so a kill cannot leave one without the other.

    Returns the updated journal, or ``None`` when no journal is pending.
    """
    journal = _load_update_journal(project_path)
    if journal is None:
        return None
    if not _is_project_relative_path(relative):
        raise _UpdateJournalError(
            f"The update journal cannot record a publication for {relative!r}: "
            "the path is not project-relative."
        )
    if not isinstance(digest, str) or not _DIGEST_PATTERN.fullmatch(digest):
        raise _UpdateJournalError(
            f"The update journal cannot record the published image for "
            f"{relative!r}: {digest!r} is not a blob256 or tree256 token."
        )
    outputs = dict(journal.outputs)
    known_outputs = outputs.get(relative, ())
    outputs[relative] = (*[item for item in known_outputs if item != digest], digest)
    publications = dict(journal.publications)
    known_publications = publications.get(relative, ())
    if digest not in known_publications:
        publications[relative] = (*known_publications, digest)
    updated = replace(journal, outputs=outputs, publications=publications)
    _save_update_journal(project_path, updated)
    return updated


def _record_update_journal_intents(
    project_path: Path, intents: Mapping[str, str]
) -> _UpdateJournal | None:
    """Record the exact images the transaction plans to publish.

    The intent is written under the held update lock before the replacement
    publishes, so a crash after the publication but before the output receipt
    leaves a live image the resume can prove is the transaction's own.

    Returns the updated journal, or ``None`` when no journal is pending.
    """
    journal = _load_update_journal(project_path)
    if journal is None:
        return None
    merged = dict(journal.intents)
    outputs = dict(journal.outputs)
    for relative, digest in sorted(intents.items()):
        if not _is_project_relative_path(relative):
            raise _UpdateJournalError(
                f"The update journal cannot record an intent for {relative!r}: "
                "the path is not project-relative."
            )
        if not isinstance(digest, str) or not _DIGEST_PATTERN.fullmatch(digest):
            raise _UpdateJournalError(
                f"The update journal cannot record the intended image for "
                f"{relative!r}: {digest!r} is not a blob256 or tree256 token."
            )
        previous = merged.get(relative)
        if previous is not None and previous != digest:
            # The replaced intent may still be the live image (a restore can
            # record the baseline before its swap).  Keep it provable, as the
            # path's most recent recorded output.
            known = outputs.get(relative, ())
            outputs[relative] = (
                *[item for item in known if item != previous],
                previous,
            )
        merged[relative] = digest
    if merged == journal.intents and outputs == journal.outputs:
        return journal
    updated = replace(journal, intents=merged, outputs=outputs)
    _save_update_journal(project_path, updated)
    return updated


def _set_update_journal_phase(project_path: Path, phase: str) -> _UpdateJournal | None:
    """Record the transaction's durable phase, returning the updated journal."""
    if phase not in _JOURNAL_PHASES:
        raise _UpdateJournalError(
            f"Cannot record unknown update-journal phase {phase!r}."
        )
    journal = _load_update_journal(project_path)
    if journal is None:
        return None
    if journal.phase == phase:
        return journal
    updated = replace(journal, phase=phase)
    _save_update_journal(project_path, updated)
    return updated


def _journal_staging_root(project_path: Path, journal: _UpdateJournal) -> Path:
    """Return the transaction-owned staging root for *journal*."""
    return Path(project_path) / UPDATE_STAGING_RELATIVE_PATH / journal.transaction_id


def _journal_staging_relative_prefix(journal: _UpdateJournal) -> str:
    """Return the transaction-owned staging prefix as a POSIX relative path."""
    transaction_id = getattr(journal, "transaction_id", "")
    if not transaction_id:
        return UPDATE_STAGING_RELATIVE_PATH.as_posix()
    return (UPDATE_STAGING_RELATIVE_PATH / transaction_id).as_posix()


def _journal_state_stage_prefix(journal: _UpdateJournal) -> str:
    """Return the transaction-owned state-writer stage prefix."""
    transaction_id = getattr(journal, "transaction_id", "")
    return f".quickscale/.state.yml.{transaction_id}." if transaction_id else ""


def _journal_state_stage_entries(
    project_path: Path, journal: _UpdateJournal
) -> list[Path]:
    """Return this transaction's leftover state-writer stages."""
    state_dir = Path(project_path) / ".quickscale"
    prefix = f"state.yml.{journal.transaction_id}."
    try:
        entries = sorted(state_dir.iterdir(), key=lambda entry: entry.name)
    except FileNotFoundError:
        return []
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the state staging directory {state_dir}: {error}. "
            "Reconcile the module set manually."
        ) from error
    return [
        entry
        for entry in entries
        if entry.name.startswith(f".{prefix}") and entry.name.endswith(".tmp")
    ]


def _unstage_journal_path(project_path: Path, relative: str) -> None:
    """Remove a transaction path's index entries without touching its bytes.

    The removal is forced so a modified worktree copy cannot keep the entry,
    and the index is re-read so cleanup refuses rather than leaving an entry
    for a later rollback commit.  A non-Git project has no index to clean.
    """
    removed = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        [*_UNSTAGE_ARGV, relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if removed.returncode != 0:
        if "not a git repository" in removed.stderr:
            return
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"Failed to unstage the transaction path {relative}: "  # noqa: S608
            f"{removed.stderr.strip() or 'git rm failed'}. Reconcile the module "
            "set manually."
        )
    remaining = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "-z", "--", relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if remaining.returncode != 0 or remaining.stdout.strip():
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"The transaction path {relative} still has index entries after "  # noqa: S608
            "cleanup. Reconcile the module set manually."
        )


def _discard_journal_state_stages(project_path: Path, journal: _UpdateJournal) -> None:
    """Remove only this transaction's leftover state-writer stages."""
    _unstage_journal_path(
        project_path,
        f".quickscale/.state.yml.{journal.transaction_id}.*.tmp",
    )
    for entry in _journal_state_stage_entries(project_path, journal):
        try:
            mode = os.lstat(entry).st_mode
        except FileNotFoundError:
            continue
        except OSError as error:
            raise _UpdateJournalError(
                f"Failed to inspect the state stage {entry}: {error}. "
                "Reconcile the module set manually."
            ) from error
        if not stat.S_ISREG(mode):
            raise _UpdateJournalError(
                f"The state stage {entry} is not a regular file. "
                "Reconcile the module set manually."
            )
        _unstage_journal_path(project_path, entry.relative_to(project_path).as_posix())
        try:
            entry.unlink(missing_ok=True)
        except OSError as error:
            raise _UpdateJournalError(
                f"Failed to remove the state stage {entry}: {error}. "
                "Fix the filesystem state and retry."
            ) from error


def _assert_journal_staging_owned(project_path: Path, journal: _UpdateJournal) -> None:
    """Refuse a staging area that names another transaction or a special entry."""
    parent = Path(project_path) / UPDATE_STAGING_RELATIVE_PATH
    try:
        entries = sorted(parent.iterdir(), key=lambda entry: entry.name)
    except FileNotFoundError:
        entries = []
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the update staging area {parent}: {error}. "  # noqa: S608
            "Reconcile the module set manually."
        ) from error
    foreign = [entry.name for entry in entries if entry.name != journal.transaction_id]
    if foreign:
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            "The update staging area holds entries from another transaction or "  # noqa: S608
            f"operator work: {', '.join(foreign)}. Resuming would treat them as "
            "its own, so reconcile the module set manually."
        )
    staging_relative = UPDATE_STAGING_RELATIVE_PATH.as_posix()
    listing = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "-z", "--", staging_relative],  # noqa: S607
        cwd=project_path,
        capture_output=True,
        text=True,
        check=False,
    )
    if listing.returncode == 0:
        allowed_prefix = f"{staging_relative}/{journal.transaction_id}"
        foreign_index = [
            path
            for path in listing.stdout.split("\0")
            if path
            and path != allowed_prefix
            and not path.startswith(allowed_prefix + "/")
        ]
        if foreign_index:
            raise _UpdateJournalError(
                "The update staging area holds index entries from another "  # noqa: S608
                f"transaction or operator work: {', '.join(foreign_index[:5])}. "
                "Resuming would commit them, so reconcile the module set manually."
            )
    elif "not a git repository" not in listing.stderr:
        raise _UpdateJournalError(
            "The update staging area's index entries could not be inspected. "
            "Reconcile the module set manually."
        )
    root = parent / journal.transaction_id
    try:
        mode = os.lstat(root).st_mode
    except FileNotFoundError:
        return
    except OSError as error:
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"Failed to inspect the update staging root {root}: {error}. "  # noqa: S608
            "Reconcile the module set manually."
        ) from error
    if not stat.S_ISDIR(mode):
        raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
            f"The update staging root {root} is not a directory. "  # noqa: S608
            "Reconcile the module set manually."
        )


def _discard_journal_staging_root(project_path: Path, journal: _UpdateJournal) -> None:
    """Remove only this transaction's staging root, after proving its name."""
    _assert_journal_staging_owned(project_path, journal)
    parent = Path(project_path) / UPDATE_STAGING_RELATIVE_PATH
    root = parent / journal.transaction_id
    _unstage_journal_path(project_path, _journal_staging_relative_prefix(journal))
    if root.exists():
        try:
            shutil.rmtree(root)
        except OSError as error:
            raise _UpdateJournalError(  # noqa: S608 - operator diagnostic text, not SQL
                f"Failed to remove the update staging root {root}: {error}. "
                "Fix the filesystem state and retry."
            ) from error
    if parent.exists():
        try:
            parent.rmdir()
        except FileNotFoundError:
            pass
        except OSError:
            # A concurrent writer or a non-empty parent is handled by the next
            # resume's ownership check; do not hide a foreign entry by force.
            pass


def _clear_update_journal_when_proven(
    project_path: Path,
    journal: _UpdateJournal,
    *,
    just_committed: bool = False,
    no_op: bool = False,
    complete: bool = False,
) -> bool:
    """Clear only through a just-finished set or the resumed complete proof.

    ``just_committed`` is passed immediately after this process's set commit
    moved ``HEAD``; ``no_op`` after a successful finalize that staged nothing;
    ``complete`` when the resumed proof shows every target, state and tree
    already matches.  ``prepared``, ``mutating`` and ``finishing`` phases never
    clear without one of those signals, and an unknown phase is refused by the
    loader before this gate runs.
    """
    if not (just_committed or no_op or complete):
        return False
    _discard_journal_state_stages(project_path, journal)
    _discard_journal_staging_root(project_path, journal)
    _clear_update_journal(project_path)
    return True


def _journal_version_supported(version: object) -> bool:
    """Return whether *version* names a supported journal format."""
    return isinstance(version, str) and (
        version == _JOURNAL_VERSION or version in _LEGACY_JOURNAL_VERSIONS
    )


def _is_project_relative_path(value: object) -> bool:
    """Return whether *value* is a normalized, project-relative POSIX path."""
    if not isinstance(value, str) or not value or value.strip() != value:
        return False
    if "\\" in value:
        return False
    path = Path(value)
    return not path.is_absolute() and bool(path.parts) and ".." not in path.parts


def _read_journal_mapping(path: Path) -> dict[object, object]:
    """Read the journal path and validate its mapping and version."""
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        raise
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to inspect the update journal {path}: {error}. "
            "Fix or remove it before updating modules."
        ) from error
    if not stat.S_ISREG(mode):
        raise _UpdateJournalError(
            f"The update journal {path} is not a regular file. "
            "Fix or remove it before updating modules."
        )
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as error:
        raise _UpdateJournalError(
            f"Failed to read the update journal {path}: {error}. "
            "Fix or remove it before updating modules."
        ) from error
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise _UpdateJournalError(
                f"The update journal {path} changed to a non-regular file. "
                "Fix or remove it before updating modules."
            )
        with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
            descriptor = -1
            text = handle.read()
    except _UpdateJournalError:
        raise
    except (OSError, UnicodeError) as error:
        raise _UpdateJournalError(
            f"Failed to read the update journal {path}: {error}. "
            "Fix or remove it before updating modules."
        ) from error
    finally:
        if descriptor != -1:
            os.close(descriptor)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise _UpdateJournalError(
            f"Failed to read the update journal {path}: {error}. "
            "Fix or remove it before updating modules."
        ) from error
    if not isinstance(data, dict):
        raise _UpdateJournalError(
            f"The update journal {path} is not a YAML mapping. "
            "Fix or remove it before updating modules."
        )
    version = data.get("version")
    if not _journal_version_supported(version):
        raise _UpdateJournalError(
            f"The update journal {path} has an unsupported version "
            f"{version!r}; expected {_JOURNAL_VERSION!r}."
        )
    allowed_keys = (
        _TOP_LEVEL_KEYS - {"publications", "publications_recorded"}
        if version == "3"
        else _TOP_LEVEL_KEYS
    )
    unknown_keys = set(data) - allowed_keys
    if unknown_keys:
        raise _UpdateJournalError(
            f"The update journal {path} carries unknown keys: "
            f"{', '.join(sorted(map(str, unknown_keys)))}. Fix or remove it before "
            "updating modules."
        )
    return data


def _journal_phase(data: dict[object, object], path: Path) -> str:
    """Return the journal's validated phase, defaulting for legacy formats."""
    version = data.get("version")
    if version in {_JOURNAL_VERSION, "3"}:
        phase = data.get("phase")
        if not isinstance(phase, str) or phase not in _JOURNAL_PHASES:
            raise _UpdateJournalError(
                f"The update journal {path} records an unknown phase {phase!r}."
            )
        return phase
    if (
        "phase" in data
        or "intents" in data
        or "publications" in data
        or "publications_recorded" in data
    ):
        raise _UpdateJournalError(
            f"The update journal {path} records phase, intent or publication "
            f"keys under legacy version {version!r}; fix or remove the journal."
        )
    return PHASE_PREPARED


def _journal_identity(data: dict[object, object], path: Path) -> tuple[str, str, str]:
    """Return the transaction id, pre-update commit and start time."""
    transaction_id = data.get("id")
    if not isinstance(transaction_id, str) or not _TRANSACTION_ID_PATTERN.fullmatch(
        transaction_id
    ):
        raise _UpdateJournalError(
            f"The update journal {path} does not record a transaction id."
        )
    pre_update_head = data.get("pre_update_head")
    if not isinstance(pre_update_head, str) or not pre_update_head.strip():
        raise _UpdateJournalError(
            f"The update journal {path} does not record a pre-update commit."
        )
    started_at = data.get("started_at", "")
    if not isinstance(started_at, str):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid start time."
        )
    return transaction_id, pre_update_head, started_at


def _journal_targets(
    data: dict[object, object], path: Path
) -> tuple[_ModuleUpdateTarget, ...]:
    """Return the journal's validated module targets."""
    raw_modules = data.get("modules")
    if not isinstance(raw_modules, list) or not raw_modules:
        raise _UpdateJournalError(
            f"The update journal {path} does not record any module targets."
        )
    targets: list[_ModuleUpdateTarget] = []
    seen: set[str] = set()
    for raw_module in raw_modules:
        if not isinstance(raw_module, dict):
            raise _UpdateJournalError(
                f"The update journal {path} records a malformed module target."
            )
        unknown_module_keys = set(raw_module) - _MODULE_KEYS
        if unknown_module_keys:
            raise _UpdateJournalError(
                f"The update journal {path} records unknown module keys: "
                f"{', '.join(sorted(map(str, unknown_module_keys)))}."
            )
        values: dict[str, str] = {}
        for key in _MODULE_KEYS:
            value = raw_module.get(key)
            if not isinstance(value, str) or not value.strip():
                raise _UpdateJournalError(
                    f"The update journal {path} records an incomplete module "
                    f"target: {key!r} is missing."
                )
            values[key] = value
        if values["name"] in seen:
            raise _UpdateJournalError(
                f"The update journal {path} records module "
                f"{values['name']!r} more than once."
            )
        seen.add(values["name"])
        targets.append(
            _ModuleUpdateTarget(
                name=values["name"],
                version=values["version"],
                branch=values["branch"],
                commit_sha=values["commit_sha"],
            )
        )
    return tuple(targets)


def _journal_outputs(
    data: dict[object, object], path: Path
) -> dict[str, tuple[str, ...]]:
    """Return the journal's validated recorded outputs."""
    raw_outputs = data.get("outputs", {})
    if not isinstance(raw_outputs, dict):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid outputs section."
        )
    outputs: dict[str, tuple[str, ...]] = {}
    for relative, raw_digests in raw_outputs.items():
        if not _is_project_relative_path(relative):
            raise _UpdateJournalError(
                f"The update journal {path} records an invalid output path."
            )
        if not isinstance(raw_digests, list) or not raw_digests:
            raise _UpdateJournalError(
                f"The update journal {path} records no digest for {relative!r}."
            )
        digests: list[str] = []
        for digest in raw_digests:
            if not isinstance(digest, str) or not digest.strip():
                raise _UpdateJournalError(
                    f"The update journal {path} records an invalid output "
                    f"digest for {relative!r}."
                )
            digests.append(digest)
        outputs[relative] = tuple(digests)
    return outputs


def _journal_intents(data: dict[object, object], path: Path) -> dict[str, str]:
    """Return the journal's validated intended images."""
    raw_intents = data.get("intents", {})
    if not isinstance(raw_intents, dict):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid intents section."
        )
    intents: dict[str, str] = {}
    for relative, digest in raw_intents.items():
        if not _is_project_relative_path(relative):
            raise _UpdateJournalError(
                f"The update journal {path} records an invalid intent path."
            )
        if not isinstance(digest, str) or not _DIGEST_PATTERN.fullmatch(digest):
            raise _UpdateJournalError(
                f"The update journal {path} records an invalid intended image "
                f"for {relative!r}."
            )
        intents[relative] = digest
    return intents


def _journal_publications(
    data: dict[object, object], path: Path
) -> tuple[dict[str, tuple[str, ...]], bool]:
    """Return validated publication receipts and whether they were recorded."""
    if data.get("version") != _JOURNAL_VERSION:
        return {}, False
    recorded_flag = data.get("publications_recorded", True)
    if not isinstance(recorded_flag, bool):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid publications_recorded flag."
        )
    raw_publications = data.get("publications", {})
    if not isinstance(raw_publications, dict):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid publications section."
        )
    publications: dict[str, tuple[str, ...]] = {}
    for relative, raw_digests in raw_publications.items():
        if not _is_project_relative_path(relative):
            raise _UpdateJournalError(
                f"The update journal {path} records an invalid publication path."
            )
        if not isinstance(raw_digests, list) or not raw_digests:
            raise _UpdateJournalError(
                f"The update journal {path} records no publication digest "
                f"for {relative!r}."
            )
        digests: list[str] = []
        for digest in raw_digests:
            if not isinstance(digest, str) or not _DIGEST_PATTERN.fullmatch(digest):
                raise _UpdateJournalError(
                    f"The update journal {path} records an invalid published "
                    f"image for {relative!r}."
                )
            digests.append(digest)
        publications[relative] = tuple(digests)
    return publications, recorded_flag


def _load_update_journal(project_path: Path) -> _UpdateJournal | None:
    """Load and validate the journal, returning ``None`` when absent.

    Raises:
        _UpdateJournalError: When the journal exists but cannot be read,
            is not a regular file, or does not match the closed schema.
    """
    path = _update_journal_path(project_path)
    try:
        data = _read_journal_mapping(path)
    except FileNotFoundError:
        return None
    transaction_id, pre_update_head, started_at = _journal_identity(data, path)
    state_intent = data.get("state_intent")
    if data.get("version") in {_JOURNAL_VERSION, "3"}:
        if state_intent is not None and (
            not isinstance(state_intent, str)
            or not _DIGEST_PATTERN.fullmatch(state_intent)
        ):
            raise _UpdateJournalError(
                f"The update journal {path} records an invalid state intent."
            )
    elif "state_intent" in data:
        raise _UpdateJournalError(
            f"The update journal {path} records a state intent under legacy "
            f"version {data.get('version')!r}; fix or remove the journal."
        )
    publications, publications_recorded = _journal_publications(data, path)
    return _UpdateJournal(
        transaction_id=transaction_id,
        pre_update_head=pre_update_head,
        targets=_journal_targets(data, path),
        started_at=started_at,
        outputs=_journal_outputs(data, path),
        phase=_journal_phase(data, path),
        intents=_journal_intents(data, path),
        state_intent=state_intent if isinstance(state_intent, str) else None,
        publications=publications,
        publications_recorded=publications_recorded,
    )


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
