"""Update journal for the module-set transaction.

``quickscale update`` records the module set it is about to pull in
``.quickscale/update-journal.yml`` before the first subtree pull.  The journal
is recovery intent only — it names the pre-update commit and each module's
target commit, never applied state.  ``.quickscale/state.yml`` stays the sole
applied-state owner.  It also records content digests of the tracking
files the transaction itself writes, so a resume can prove that a changed path
is the transaction's recorded output rather than operator work.

A completed update clears the journal after its single set commit.  If the
process dies mid-set, the next update restores the transaction's tracking
files to the journal's pre-pull baseline, keeps every module already at its
recorded target, pulls the remaining modules, and finalizes the set with a
single state write and commit, so an interrupted run resumes without
re-pulling an already merged split commit.  A commit or an unrecorded change to
a path the resume would restore refuses the resume instead of overwriting it.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping
from uuid import uuid4

import yaml


UPDATE_JOURNAL_RELATIVE_PATH = Path(".quickscale") / "update-journal.yml"
UPDATE_JOURNAL_TEMP_RELATIVE_PATH = UPDATE_JOURNAL_RELATIVE_PATH.with_suffix(".tmp")

_JOURNAL_VERSION = "2"
_LEGACY_JOURNAL_VERSIONS = frozenset({"1"})
_TOP_LEVEL_KEYS = frozenset(
    {"version", "id", "pre_update_head", "started_at", "modules", "outputs"}
)
_MODULE_KEYS = frozenset({"name", "version", "branch", "commit_sha"})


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
    when its current digest matches the pre-update baseline or one of these
    recorded outputs.
    """

    transaction_id: str
    pre_update_head: str
    targets: tuple[_ModuleUpdateTarget, ...]
    started_at: str
    outputs: dict[str, tuple[str, ...]] = field(default_factory=dict)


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
        "outputs": {
            relative: list(digests)
            for relative, digests in sorted(journal.outputs.items())
        },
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
    operator work as if it were the transaction's own.

    Returns the updated journal, or ``None`` when no journal is pending.
    """
    journal = _load_update_journal(project_path)
    if journal is None:
        return None

    merged = dict(journal.outputs)
    for relative, digest in sorted(outputs.items()):
        known = merged.get(relative, ())
        if digest not in known:
            merged[relative] = (*known, digest)
    if merged == journal.outputs:
        return journal

    updated = replace(journal, outputs=merged)
    _save_update_journal(project_path, updated)
    return updated


def _journal_version_supported(version: object) -> bool:
    """Return whether *version* names a supported journal format."""
    return isinstance(version, str) and (
        version == _JOURNAL_VERSION or version in _LEGACY_JOURNAL_VERSIONS
    )


def _read_update_journal_text(path: Path) -> str | None:
    """Read the journal text, returning ``None`` when the path is absent.

    Raises:
        _UpdateJournalError: When the journal cannot be inspected or read, or
            is not a regular file.
    """
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return None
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

    # Open non-blocking so a path swapped after the lstat cannot hang the
    # reader, then validate the opened descriptor.
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as error:
        # The lstat already observed a present record, so a failed open
        # (including a swapped symlink or a vanished path) is a refusal.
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
    return text


def _parse_update_journal_document(text: str, path: Path) -> dict[str, object]:
    """Parse the journal's YAML document and validate its top-level schema."""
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
    unknown_keys = set(data) - _TOP_LEVEL_KEYS
    if unknown_keys:
        raise _UpdateJournalError(
            f"The update journal {path} carries unknown keys: "
            f"{', '.join(sorted(map(str, unknown_keys)))}. Fix or remove it before "
            "updating modules."
        )
    version = data.get("version")
    if not _journal_version_supported(version):
        raise _UpdateJournalError(
            f"The update journal {path} has an unsupported version "
            f"{version!r}; expected {_JOURNAL_VERSION!r}."
        )
    return data


def _require_journal_field(
    data: Mapping[str, object],
    key: str,
    path: Path,
    missing: str,
) -> str:
    """Return one required non-blank string field or raise the refusal."""
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise _UpdateJournalError(f"The update journal {path} {missing}")
    return value


def _parse_journal_modules(
    raw_modules: object,
    path: Path,
) -> tuple[_ModuleUpdateTarget, ...]:
    """Validate the journal's module targets and return them."""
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


def _parse_journal_outputs(
    raw_outputs: object,
    path: Path,
) -> dict[str, tuple[str, ...]]:
    """Validate the journal's recorded output digests and return them."""
    if not isinstance(raw_outputs, dict):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid outputs section."
        )
    outputs: dict[str, tuple[str, ...]] = {}
    for relative, raw_digests in raw_outputs.items():
        if not isinstance(relative, str) or not relative.strip():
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


def _load_update_journal(project_path: Path) -> _UpdateJournal | None:
    """Load and validate the journal, returning ``None`` when absent.

    Raises:
        _UpdateJournalError: When the journal exists but cannot be read,
            is not a regular file, or does not match the closed schema.
    """
    path = _update_journal_path(project_path)
    text = _read_update_journal_text(path)
    if text is None:
        return None
    data = _parse_update_journal_document(text, path)

    transaction_id = _require_journal_field(
        data,
        "id",
        path,
        "does not record a transaction id.",
    )
    pre_update_head = _require_journal_field(
        data,
        "pre_update_head",
        path,
        "does not record a pre-update commit.",
    )
    started_at = data.get("started_at", "")
    if not isinstance(started_at, str):
        raise _UpdateJournalError(
            f"The update journal {path} records an invalid start time."
        )

    targets = _parse_journal_modules(data.get("modules"), path)
    outputs = _parse_journal_outputs(data.get("outputs", {}), path)
    return _UpdateJournal(
        transaction_id=transaction_id,
        pre_update_head=pre_update_head,
        targets=targets,
        started_at=started_at,
        outputs=outputs,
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
