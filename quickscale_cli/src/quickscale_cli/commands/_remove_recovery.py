"""Durable recovery record for ``quickscale remove``.

Removal is a project mutation that replaces the module tree, the desired and
applied state, dependency metadata, managed wiring and the lockfile.  An
interruption at any point used to leave those writes half applied because the
rollback snapshots lived in a ``TemporaryDirectory`` and only ordinary
exceptions reached them.

This module owns one durable record under ``.quickscale/remove-recovery/``:

- the store holds verified preimages of every path the removal may mutate, and
  the module tree itself is moved into the store instead of deleted, so its
  removal is one atomic rename;
- a closed-schema ``record.yml`` names the module, the recovery phase, the
  preimages and every content digest the transaction wrote;
- a later invocation either continues the recorded removal (when every live
  path is still a preimage, a recorded output or the recorded absence) or
  refuses for manual reconciliation; ambiguous bytes are never restored;
- compensation restores the recorded preimages, verifies each digest, and only
  then records ``rolled_back``.

The store is owner-only and carries its own ``.gitignore``.  Because a preimage
can contain local secrets (``.env``), the root ``.dockerignore`` must exclude
the store before any preimage is staged.

The record is recovery intent, never applied state: ``.quickscale/state.yml``
stays the sole applied-state owner.
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
import shutil
import stat
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Callable, Iterable, Mapping, Sequence

import yaml

RECOVERY_DIRECTORY = Path(".quickscale") / "remove-recovery"
RECORD_RELATIVE_PATH = RECOVERY_DIRECTORY / "record.yml"
RECORD_TEMP_RELATIVE_PATH = RECOVERY_DIRECTORY / "record.yml.tmp"
IGNORE_RELATIVE_PATH = RECOVERY_DIRECTORY / ".gitignore"
PREIMAGE_DIRECTORY = RECOVERY_DIRECTORY / "preimages"
PUBLICATION_DIRECTORY = RECOVERY_DIRECTORY / "publication"
DOCKERIGNORE_RULE = ".quickscale/remove-recovery/"

PHASES = (
    "prepared",
    "mutating",
    "finishing",
    "committed",
    "rolling_back",
    "rolled_back",
)
PUBLICATION_STATES = ("staging", "swapped", "published", "cleanup")

_RECORD_VERSION = "1"
_DIGEST_PREFIX = "sha256:"
_ABSENT = "absent"
_MODULE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
_PACKAGE_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-f]{64}$")

_TOP_LEVEL_KEYS = frozenset(
    {
        "version",
        "id",
        "module",
        "phase",
        "started_at",
        "project_package",
        "publication",
        "publication_path",
        "staged_directory",
        "discarded_directory",
        "preimages",
        "outputs",
    }
)
_PREIMAGE_KEYS = frozenset({"label", "path", "kind", "existed", "is_dir", "digest"})


class _StrictLoader(yaml.SafeLoader):
    """A YAML loader that refuses duplicate mapping keys."""


def _strict_mapping(
    loader: _StrictLoader,
    node: yaml.nodes.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    mapping: dict[object, object] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            hash(key)
        except TypeError as error:
            raise yaml.constructor.ConstructorError(
                None,
                None,
                f"unhashable mapping key {key!r}",
                key_node.start_mark,
            ) from error
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                None,
                None,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _strict_mapping
)


def _load_yaml(text: str) -> object:
    """Load *text* with duplicate mapping keys refused."""
    return yaml.load(text, Loader=_StrictLoader)  # noqa: S506 - SafeLoader subclass


class RemovalRecoveryError(RuntimeError):
    """The removal recovery record cannot be read, written or reconciled."""


class RemovalCleanupError(RemovalRecoveryError):
    """The recorded removal finished but its recovery store could not be cleared."""


@dataclass(frozen=True)
class RemovalPreimage:
    """One path the removal may mutate, with its pre-mutation identity."""

    label: str
    path: str
    kind: str
    existed: bool
    is_dir: bool
    digest: str


@dataclass(frozen=True)
class RemovalRecord:
    """The closed-schema intent of one removal transaction."""

    transaction_id: str
    module: str
    phase: str
    started_at: str
    project_package: str
    preimages: tuple[RemovalPreimage, ...]
    outputs: Mapping[str, tuple[str, ...]]
    publication: str | None = None
    publication_path: str | None = None
    staged_directory: str | None = None
    discarded_directory: str | None = None


@dataclass(frozen=True)
class ResumeOutcome:
    """What a fresh invocation found and what it should do next.

    ``record`` is the record to continue when the removal still has live work.
    ``completed`` is true when the recorded removal already reached
    ``finishing``/``committed`` and only the store cleanup and success report
    remain; the caller must not start a second removal.
    """

    record: RemovalRecord | None
    completed: bool
    start_fresh: bool = True
    cleanup_error: str | None = None


def recovery_directory(project_path: Path) -> Path:
    """Return the project's removal recovery store path."""
    return Path(project_path) / RECOVERY_DIRECTORY


def record_path(project_path: Path) -> Path:
    """Return the project's removal recovery record path."""
    return Path(project_path) / RECORD_RELATIVE_PATH


def is_recovery_store(path: Path) -> bool:
    """Return whether *path* is a removal recovery store directory."""
    return (
        path.name == RECOVERY_DIRECTORY.name and path.is_dir() and not path.is_symlink()
    )


def digest_bytes(payload: bytes) -> str:
    """Return the content token for *payload*."""
    return f"{_DIGEST_PREFIX}{hashlib.sha256(payload).hexdigest()}"


def _digest_file(path: Path) -> str:
    """Return the content token for one regular file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"{_DIGEST_PREFIX}{digest.hexdigest()}"


def _tree_digest(path: Path) -> str:
    """Return a stable content token for a directory tree.

    Entry path, entry type and bytes participate, so a rename, an added empty
    directory or a symlink change is visible.  Special filesystem entries are
    refused rather than read.
    """
    digest = hashlib.sha256()
    entries: list[tuple[str, Path]] = []
    for directory, dirnames, filenames in os.walk(
        path, followlinks=False, onerror=_raise_walk_error
    ):
        base = Path(directory)
        for name in dirnames + filenames:
            entries.append((str((base / name).relative_to(path)), base / name))
    for relative, entry in sorted(entries, key=lambda item: item[0]):
        info = os.lstat(entry)
        if stat.S_ISLNK(info.st_mode):
            digest.update(b"l\0" + relative.encode() + b"\0")
            digest.update(os.readlink(entry).encode())
            continue
        if stat.S_ISDIR(info.st_mode):
            digest.update(b"d\0" + relative.encode() + b"\0")
            continue
        if stat.S_ISREG(info.st_mode):
            digest.update(b"f\0" + relative.encode() + b"\0")
            digest.update(_digest_file(entry).encode())
            continue
        raise RemovalRecoveryError(
            f"Cannot record the removal preimage {entry}: the entry is not a "
            "regular file, directory or symbolic link."
        )
    return f"{_DIGEST_PREFIX}{digest.hexdigest()}"


def _raise_walk_error(error: OSError) -> None:
    raise error


def digest_path(path: Path) -> str:
    """Return the content token for *path*, or ``"absent"`` when it is gone."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return _ABSENT
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to inspect {path}: {error}") from error
    if stat.S_ISLNK(info.st_mode):
        return digest_bytes(b"l\0" + os.readlink(path).encode())
    if stat.S_ISDIR(info.st_mode):
        try:
            return _tree_digest(path)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to read the removal preimage {path}: {error}"
            ) from error
    if stat.S_ISREG(info.st_mode):
        try:
            return _digest_file(path)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to read the removal preimage {path}: {error}"
            ) from error
    raise RemovalRecoveryError(
        f"Cannot record {path}: the entry is not a regular file, directory or "
        "symbolic link."
    )


def _safe_relative(raw: object) -> str:
    """Validate one project-relative POSIX path from the record."""
    if not isinstance(raw, str) or not raw.strip():
        raise RemovalRecoveryError("The removal record carries an empty path.")
    candidate = Path(raw)
    if candidate.is_absolute() or any(part in {".", ".."} for part in candidate.parts):
        raise RemovalRecoveryError(
            f"The removal record carries an unsafe path: {raw!r}."
        )
    return candidate.as_posix()


def _record_payload(record: RemovalRecord) -> dict[str, object]:
    """Return the closed-schema YAML payload for *record*."""
    return {
        "version": _RECORD_VERSION,
        "id": record.transaction_id,
        "module": record.module,
        "phase": record.phase,
        "started_at": record.started_at,
        "project_package": record.project_package,
        "publication": record.publication,
        "publication_path": record.publication_path,
        "staged_directory": record.staged_directory,
        "discarded_directory": record.discarded_directory,
        "preimages": [
            {
                "label": preimage.label,
                "path": preimage.path,
                "kind": preimage.kind,
                "existed": preimage.existed,
                "is_dir": preimage.is_dir,
                "digest": preimage.digest,
            }
            for preimage in record.preimages
        ],
        "outputs": {
            path: list(digests) for path, digests in sorted(record.outputs.items())
        },
    }


def _write_record(project_path: Path, record: RemovalRecord) -> None:
    """Atomically publish *record* with owner-only permissions."""
    path = record_path(project_path)
    temp_path = Path(project_path) / RECORD_TEMP_RELATIVE_PATH
    text = yaml.safe_dump(
        _record_payload(record), default_flow_style=False, sort_keys=False
    )
    descriptor: int | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path.unlink(missing_ok=True)
        descriptor = os.open(
            temp_path,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW,
            0o600,
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            descriptor = -1
            handle.write(text)
        os.replace(temp_path, path)
    except BaseException as error:
        if descriptor is not None and descriptor != -1:
            os.close(descriptor)
        temp_path.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise RemovalRecoveryError(
                f"Failed to write the removal recovery record {path}: {error}"
            ) from error
        raise


def _read_record_text(path: Path) -> str:
    """Read the record through an owner-only non-blocking descriptor."""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to read the removal recovery record {path}: {error}. "
            "Fix or remove it before another project operation."
        ) from error
    try:
        with os.fdopen(descriptor, "r", encoding="utf-8") as handle:
            descriptor = -1
            return handle.read()
    except (OSError, UnicodeError) as error:
        raise RemovalRecoveryError(
            f"Failed to read the removal recovery record {path}: {error}. "
            "Fix or remove it before another project operation."
        ) from error
    finally:
        if descriptor != -1:
            os.close(descriptor)


def load_record(project_path: Path) -> RemovalRecord | None:
    """Load and validate the removal record, returning ``None`` when absent.

    A store directory is not itself a record: before the record is published no
    live byte has changed, so a store without a record is abandoned staging.
    A record that exists must be a regular file carrying the closed schema.

    Raises:
        RemovalRecoveryError: When the store or record exists in an unusable
            form, or the record does not match the supported schema.
    """
    store = recovery_directory(project_path)
    try:
        store_info = os.lstat(store)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}. "
            "Fix or remove it before another project operation."
        ) from error
    if not stat.S_ISDIR(store_info.st_mode) or stat.S_ISLNK(store_info.st_mode):
        raise RemovalRecoveryError(
            f"The removal recovery store {store} is not a regular directory. "
            "Fix or remove it before another project operation."
        )

    path = record_path(project_path)
    try:
        record_info = os.lstat(path)
    except FileNotFoundError:
        return None
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery record {path}: {error}. "
            "Fix or remove it before another project operation."
        ) from error
    if not stat.S_ISREG(record_info.st_mode) or stat.S_ISLNK(record_info.st_mode):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} is not a regular file. "
            "Fix or remove it before another project operation."
        )

    try:
        data = _load_yaml(_read_record_text(path))
    except yaml.YAMLError as error:
        raise RemovalRecoveryError(
            f"Failed to read the removal recovery record {path}: {error}. "
            "Fix or remove it before another project operation."
        ) from error
    if not isinstance(data, dict):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} is not a YAML mapping."
        )
    unknown = set(data) - _TOP_LEVEL_KEYS
    if unknown:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} carries unknown keys: "
            f"{', '.join(sorted(map(str, unknown)))}."
        )
    if data.get("version") != _RECORD_VERSION:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} has an unsupported version "
            f"{data.get('version')!r}; expected {_RECORD_VERSION!r}."
        )
    transaction_id = data.get("id")
    if not isinstance(transaction_id, str) or not re.fullmatch(
        r"[0-9a-f]{32}", transaction_id
    ):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not carry a transaction id."
        )
    module = data.get("module")
    if not isinstance(module, str) or not _MODULE_PATTERN.fullmatch(module):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not carry a module name."
        )
    phase = data.get("phase")
    if not isinstance(phase, str) or phase not in PHASES:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} has an unsupported phase {phase!r}."
        )
    started_at = data.get("started_at")
    if not isinstance(started_at, str) or not started_at.strip():
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not carry a start time."
        )
    project_package = data.get("project_package")
    if not isinstance(project_package, str) or not _PACKAGE_PATTERN.fullmatch(
        project_package
    ):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not carry a project package."
        )
    publication = data.get("publication")

    publication_path = data.get("publication_path")
    if publication_path is not None:
        publication_path = _safe_relative(publication_path)
    staged_directory = data.get("staged_directory")
    discarded_directory = data.get("discarded_directory")
    for raw_field, name in (
        (staged_directory, "staged_directory"),
        (discarded_directory, "discarded_directory"),
    ):
        if raw_field is not None:
            relative = _safe_relative(raw_field)
            prefix = RECOVERY_DIRECTORY.as_posix()
            if not (relative == prefix or relative.startswith(prefix + "/")):
                raise RemovalRecoveryError(
                    f"The removal recovery record {path} records a {name} "
                    "outside the recovery store."
                )
    if (publication_path is None) != (staged_directory is None) or (
        staged_directory is None
    ) != (discarded_directory is None):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} records an incomplete "
            "publication state."
        )
    if publication_path is not None:
        staged_directory = _safe_relative(staged_directory)
        discarded_directory = _safe_relative(discarded_directory)

    raw_preimages = data.get("preimages")
    if not isinstance(raw_preimages, list) or not raw_preimages:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not record any preimages."
        )
    preimages: list[RemovalPreimage] = []
    labels: set[str] = set()
    paths: set[str] = set()
    for raw_preimage in raw_preimages:
        if not isinstance(raw_preimage, dict):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records a malformed preimage."
            )
        unknown_preimage = set(raw_preimage) - _PREIMAGE_KEYS
        if unknown_preimage:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records unknown preimage "
                f"keys: {', '.join(sorted(map(str, unknown_preimage)))}."
            )
        label = raw_preimage.get("label")
        if not isinstance(label, str) or not re.fullmatch(r"[a-z0-9-]+", label):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an invalid preimage label."
            )
        if label in labels:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records the preimage "
                f"{label!r} more than once."
            )
        labels.add(label)
        relative = _safe_relative(raw_preimage.get("path"))
        if relative in paths:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records the path "
                f"{relative!r} more than once."
            )
        paths.add(relative)
        kind = raw_preimage.get("kind")
        if not isinstance(kind, str) or kind not in {"copy", "move"}:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an unsupported "
                f"preimage kind {kind!r}."
            )
        existed = raw_preimage.get("existed")
        is_dir = raw_preimage.get("is_dir")
        if not isinstance(existed, bool) or not isinstance(is_dir, bool):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an incomplete "
                f"preimage {label!r}."
            )
        digest = raw_preimage.get("digest")
        if digest != _ABSENT and not (
            isinstance(digest, str) and _DIGEST_PATTERN.fullmatch(digest)
        ):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an invalid digest "
                f"for {label!r}."
            )
        if existed != (digest != _ABSENT):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} disagrees about whether "
                f"{relative!r} existed."
            )
        if kind == "move" and (
            not relative.startswith("modules/") or (existed and not is_dir)
        ):
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an invalid move "
                f"preimage {relative!r}."
            )
        preimages.append(
            RemovalPreimage(
                label=label,
                path=relative,
                kind=kind,
                existed=existed,
                is_dir=is_dir,
                digest=digest,
            )
        )

    raw_outputs = data.get("outputs")
    if not isinstance(raw_outputs, dict):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} records an invalid outputs section."
        )
    outputs: dict[str, tuple[str, ...]] = {}
    for raw_path, raw_digests in raw_outputs.items():
        relative = _safe_relative(raw_path)
        if relative not in paths:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records an output for "
                f"{relative!r}, which is not a recorded preimage."
            )
        if not isinstance(raw_digests, list) or not raw_digests:
            raise RemovalRecoveryError(
                f"The removal recovery record {path} records no digest for "
                f"{relative!r}."
            )
        digests: list[str] = []
        for raw_digest in raw_digests:
            if raw_digest != _ABSENT and not (
                isinstance(raw_digest, str) and _DIGEST_PATTERN.fullmatch(raw_digest)
            ):
                raise RemovalRecoveryError(
                    f"The removal recovery record {path} records an invalid "
                    f"output digest for {relative!r}."
                )
            digests.append(raw_digest)
        outputs[relative] = tuple(digests)

    if publication_path is not None and publication_path not in paths:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} records a publication for "
            f"{publication_path!r}, which is not a recorded preimage."
        )
    if publication is not None and (
        not isinstance(publication, str) or publication not in PUBLICATION_STATES
    ):
        raise RemovalRecoveryError(
            f"The removal recovery record {path} has an unsupported publication "
            f"state {publication!r}."
        )
    return RemovalRecord(
        transaction_id=transaction_id,
        module=module,
        phase=phase,
        started_at=started_at,
        project_package=project_package,
        preimages=tuple(preimages),
        outputs=outputs,
        publication=publication,
        publication_path=publication_path,
        staged_directory=staged_directory,
        discarded_directory=discarded_directory,
    )


def _ensure_dockerignore_rule(project_path: Path) -> None:
    """Refuse before staging when a Docker build could capture the store."""
    path = Path(project_path) / ".dockerignore"
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise RemovalRecoveryError(
            "Removal stages local preimages under .quickscale/remove-recovery/, "
            "and the project has no .dockerignore to keep that store out of a "
            f"Docker build. Add the line {DOCKERIGNORE_RULE!r} to "
            f"{path} and retry."
        ) from error
    except (OSError, UnicodeError) as error:
        raise RemovalRecoveryError(
            f"Failed to read {path}: {error}. Add the line "
            f"{DOCKERIGNORE_RULE!r} and retry."
        ) from error
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    entries = set(lines)
    if DOCKERIGNORE_RULE not in entries:
        raise RemovalRecoveryError(
            "Removal stages local preimages under .quickscale/remove-recovery/, "
            "and .dockerignore does not exclude that store. Add the line "
            f"{DOCKERIGNORE_RULE!r} to {path} and retry."
        )
    rule_index = max(
        index for index, line in enumerate(lines) if line == DOCKERIGNORE_RULE
    )
    for line in lines[rule_index + 1 :]:
        if not line.startswith("!"):
            continue
        pattern = line[1:].strip().lstrip("/").rstrip("/")
        first_segment = pattern.split("/", 1)[0]
        if (
            "/" not in pattern
            or any(character in first_segment for character in "*?[")
            or first_segment in {".quickscale", "remove-recovery"}
            or "remove-recovery" in pattern
            or ".quickscale" in pattern
        ):
            raise RemovalRecoveryError(
                "Removal stages local preimages under "
                ".quickscale/remove-recovery/, and .dockerignore re-includes "
                f"that store after the exclusion with {line!r}. Remove the "
                "exception before removing modules."
            )


def _remove_owned_entry(path: Path) -> None:
    """Remove a live path without following a symbolic link."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to inspect {path}: {error}") from error
    try:
        if stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode):
            shutil.rmtree(path)
        else:
            path.unlink()
    except OSError as error:
        raise RemovalRecoveryError(f"Failed to remove {path}: {error}") from error


def _abandoned_store_entries(store: Path) -> list[str]:
    """Return the entries of an unpublished store that are not its own layout."""
    allowed = {".gitignore", "preimages", "publication", "record.yml.tmp"}
    try:
        return sorted(
            entry.name for entry in store.iterdir() if entry.name not in allowed
        )
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error


def clean_state_stage_debris(project_path: Path) -> None:
    """Remove an interrupted state publication's live sibling stage."""
    state_dir = Path(project_path) / ".quickscale"
    if not state_dir.is_dir():
        return
    try:
        entries = list(state_dir.glob(".state.yml.*.tmp"))
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the state staging directory {state_dir}: {error}"
        ) from error
    for entry in entries:
        try:
            info = os.lstat(entry)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to inspect the state stage {entry}: {error}"
            ) from error
        if not stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RemovalRecoveryError(
                f"The state stage {entry} is not a regular file; reconcile it "
                "before another project operation."
            )
        try:
            entry.unlink()
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to remove the state stage {entry}: {error}"
            ) from error


def _prepare_store(project_path: Path) -> Path:
    """Create the owner-only store, reclaiming an unpublished leftover."""
    store = recovery_directory(project_path)
    try:
        info = os.lstat(store)
    except FileNotFoundError:
        info = None
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error
    if info is not None:
        if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
            raise RemovalRecoveryError(
                f"The removal recovery store {store} is not a regular directory."
            )
        if os.path.lexists(record_path(project_path)):
            raise RemovalRecoveryError(
                "A removal recovery record already exists; retry the removal "
                "to continue it, or remove .quickscale/remove-recovery after "
                "manual reconciliation."
            )
        unexpected = _abandoned_store_entries(store)
        if unexpected:
            raise RemovalRecoveryError(
                f"The abandoned removal recovery store {store} carries entries "
                f"this command cannot prove it owns: "
                f"{', '.join(unexpected)}. Remove the store after verifying "
                "its contents."
            )
        _remove_owned_entry(store)
    try:
        store.mkdir(mode=0o700, parents=True)
        os.chmod(store, 0o700)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to create the removal recovery store {store}: {error}"
        ) from error
    ignore = Path(project_path) / IGNORE_RELATIVE_PATH
    try:
        descriptor = os.open(
            ignore, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
        )
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write("*\n")
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to write the removal store ignore file {ignore}: {error}"
        ) from error
    return store


def _is_real_directory(path: Path) -> bool:
    """Return whether *path* itself is a directory (never a symlink)."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode)
    except OSError:
        return False


def _staged_path(project_path: Path, preimage: RemovalPreimage) -> Path:
    """Return the store path holding *preimage*'s recorded copy."""
    return Path(project_path) / PREIMAGE_DIRECTORY / preimage.label


def _copy_preimage(source: Path, destination: Path) -> None:
    """Copy a file, directory or symbolic link without following the link."""
    info = os.lstat(source)
    if stat.S_ISLNK(info.st_mode):
        os.symlink(os.readlink(source), destination)
    elif stat.S_ISDIR(info.st_mode):
        shutil.copytree(source, destination, symlinks=True)
    else:
        shutil.copy2(source, destination)


def _stage_preimages(project_path: Path, record: RemovalRecord) -> None:
    """Copy every ``copy`` preimage into the store and verify its digest."""
    for preimage in record.preimages:
        if not preimage.existed or preimage.kind != "copy":
            continue
        source = Path(project_path) / preimage.path
        staged = _staged_path(project_path, preimage)
        staged.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(staged):
            if digest_path(staged) == preimage.digest:
                continue
            _remove_owned_entry(staged)
        try:
            _copy_preimage(source, staged)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to stage the removal preimage {source}: {error}"
            ) from error
        if digest_path(staged) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged removal preimage {staged} does not match the "
                f"recorded digest for {preimage.path}."
            )


_PRECOMPUTE_HEAVY_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "__pycache__",
        "node_modules",
        "htmlcov",
        ".pytest_cache",
        "static",
        "media",
        "dist",
        "build",
        "frontend",
    }
)
_PRECOMPUTE_STATE_SKIPS = frozenset(
    {
        "remove-recovery",
        "backups",
        "apply-recovery.yml",
        "update-journal.yml",
        "update-journal.yml.tmp",
    }
)


def relocate_internal_symlinks(copy_root: Path, project_root: Path) -> None:
    """Point every internal symlink at the copy's own referent.

    A project can link ``.env`` to a project-local ``.env.local`` with an
    absolute or parent-relative target.  Leaving that link in the copy would
    let the renderer write through it into the live checkout; resolving the
    live link and pointing the copy at the copied referent keeps every write
    inside the copy.
    """
    resolved_root = Path(project_root).resolve()
    for entry in sorted(copy_root.rglob("*")):
        if not entry.is_symlink():
            continue
        relative_entry = entry.relative_to(copy_root)
        live_entry = resolved_root / relative_entry
        try:
            resolved_live = live_entry.resolve()
            relative = resolved_live.relative_to(resolved_root)
        except OSError, ValueError:
            continue
        copy_target = copy_root / relative
        # An omitted referent (build output, the recovery store) becomes a
        # dangling link inside the copy: a writer fails there instead of
        # reaching the live checkout, and untouched links do not block removal.
        entry.unlink()
        os.symlink(os.path.relpath(copy_target, entry.parent), entry)


def _project_relative_referent(link: Path, root: Path) -> str | None:
    """Return a symlink's referent as a root-relative path, when inside it."""
    try:
        resolved = link.resolve(strict=True)
    except OSError:
        return None
    try:
        return resolved.relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None


def _precompute_ignore(project_path: Path) -> Callable[[str, list[str]], set[str]]:
    """Ignore build output and store debris, but keep applied state and wheels."""
    state_root = (Path(project_path) / ".quickscale").resolve()

    def ignore(directory: str, names: list[str]) -> set[str]:
        base = Path(directory)
        ignored = {name for name in names if name in _PRECOMPUTE_HEAVY_NAMES}
        try:
            is_state_root = base.resolve() == state_root
        except OSError:
            is_state_root = False
        if is_state_root:
            ignored.update(
                name
                for name in names
                if name in _PRECOMPUTE_STATE_SKIPS or name.endswith(".lock")
            )
        return ignored

    return ignore


def set_publication(
    project_path: Path,
    record: RemovalRecord,
    publication: str | None,
) -> RemovalRecord:
    """Record one publication sub-state without changing the phase."""
    if publication is not None and publication not in PUBLICATION_STATES:
        raise RemovalRecoveryError(
            f"Unsupported removal publication state: {publication!r}"
        )
    return _save(project_path, replace(record, publication=publication))


def set_publication_paths(
    project_path: Path,
    record: RemovalRecord,
    *,
    publication_path: str | None,
    staged_directory: str | None,
    discarded_directory: str | None,
) -> RemovalRecord:
    """Record the live path and the store paths of an in-flight directory swap."""
    return _save(
        project_path,
        replace(
            record,
            publication_path=publication_path,
            staged_directory=staged_directory,
            discarded_directory=discarded_directory,
        ),
    )


def publish_file(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    source: Path,
) -> RemovalRecord:
    """Record and atomically publish one file or symbolic link."""
    token = digest_path(source)
    record = record_output(project_path, record, relative, token)
    live = Path(project_path) / relative
    live.parent.mkdir(parents=True, exist_ok=True)
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    temp = publication_root / f"{secrets.token_hex(8)}-file"
    try:
        _copy_preimage(source, temp)
        os.replace(temp, live)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    if digest_path(live) != token:
        raise RemovalRecoveryError(
            f"The published file {live} does not match the recorded digest."
        )
    return record


def publish_absent(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
) -> RemovalRecord:
    """Record the intended absence and remove the live path atomically.

    A directory is renamed into the store before removal, so a hard kill never
    leaves a half-deleted managed directory at the live path.
    """
    record = record_output(project_path, record, relative, _ABSENT)
    live = Path(project_path) / relative
    if not os.path.lexists(live):
        return record
    if _is_real_directory(live):
        publication_root = Path(project_path) / PUBLICATION_DIRECTORY
        publication_root.mkdir(parents=True, exist_ok=True)
        discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
        try:
            os.replace(live, discarded)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to remove the managed directory {live}: {error}"
            ) from error
        try:
            _remove_owned_entry(discarded)
        except RemovalRecoveryError:
            # The store cleanup retries it; the live path is already absent.
            pass
        return record
    _remove_owned_entry(live)
    return record


def _swap_directory(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    staged: Path,
    discarded: Path,
    final_digest: str,
) -> RemovalRecord:
    """Record and complete a directory swap from a verified staged tree."""
    record = record_output(project_path, record, relative, final_digest)
    record = set_publication_paths(
        project_path,
        record,
        publication_path=relative,
        staged_directory=staged.relative_to(project_path).as_posix(),
        discarded_directory=discarded.relative_to(project_path).as_posix(),
    )
    record = set_publication(project_path, record, "staging")
    live = Path(project_path) / relative
    try:
        live.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(live):
            os.replace(live, discarded)
        record = set_publication(project_path, record, "swapped")
        os.replace(staged, live)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to publish the managed directory {live}: {error}"
        ) from error
    record = set_publication(project_path, record, "published")
    if os.path.lexists(discarded):
        try:
            _remove_owned_entry(discarded)
        except RemovalRecoveryError:
            pass
    return _finish_publication(project_path, record)


def publish_directory(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    source: Path,
) -> RemovalRecord:
    """Publish a staged directory through a recorded, resumable swap."""
    final_digest = digest_path(source)
    if final_digest == _ABSENT:
        raise RemovalRecoveryError(
            f"The staged managed directory for {relative!r} is missing."
        )
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    staged = publication_root / f"{token}-staged"
    discarded = publication_root / f"{token}-discarded"
    try:
        shutil.copytree(source, staged, symlinks=True)
    except (OSError, shutil.Error) as error:
        raise RemovalRecoveryError(
            f"Failed to stage the managed directory {relative!r}: {error}"
        ) from error
    if digest_path(staged) != final_digest:
        raise RemovalRecoveryError(
            f"The staged managed directory {staged} does not match its digest."
        )
    return _swap_directory(
        project_path, record, relative, staged, discarded, final_digest
    )


def _finish_publication(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Clear a completed directory swap from the record."""
    record = replace(
        record,
        publication_path=None,
        staged_directory=None,
        discarded_directory=None,
    )
    return _save(project_path, replace(record, publication=None))


def complete_pending_publication(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Finish or discard a directory swap recorded before an interruption."""
    if (
        record.publication_path is None
        and record.staged_directory is None
        and record.discarded_directory is None
    ):
        return record
    if (
        record.publication_path is None
        or record.staged_directory is None
        or record.discarded_directory is None
    ):
        raise RemovalRecoveryError(
            "The removal record carries an incomplete publication state."
        )
    live = Path(project_path) / record.publication_path
    staged = Path(project_path) / record.staged_directory
    discarded = Path(project_path) / record.discarded_directory
    outputs = record.outputs.get(record.publication_path, ())
    expected_absent = outputs == (_ABSENT,)
    live_exists = os.path.lexists(live)
    staged_exists = os.path.lexists(staged)
    discarded_exists = os.path.lexists(discarded)
    if staged_exists:
        live.parent.mkdir(parents=True, exist_ok=True)
        if live_exists:
            if discarded_exists:
                raise RemovalRecoveryError(
                    "The interrupted managed-directory swap has both its live "
                    "path and a discarded tree; reconcile them manually."
                )
            live_digest = digest_path(live)
            allowed = set(outputs) | {
                preimage.digest
                for preimage in record.preimages
                if preimage.path == record.publication_path
            }
            if live_digest not in allowed:
                raise RemovalRecoveryError(
                    f"The interrupted managed-directory swap found unrecorded "
                    f"bytes at {record.publication_path!r}; no tree was moved."
                )
            os.replace(live, discarded)
        os.replace(staged, live)
        live_exists = True
    if not live_exists and not expected_absent:
        raise RemovalRecoveryError(
            f"The interrupted managed-directory publication for "
            f"{record.publication_path!r} lost both its live and staged trees."
        )
    if discarded_exists:
        _remove_owned_entry(discarded)
    if outputs and digest_path(live) not in outputs:
        raise RemovalRecoveryError(
            f"The published managed directory {record.publication_path!r} does "
            "not match its recorded digest."
        )
    return _finish_publication(project_path, record)


def add_preimage(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    *,
    label_prefix: str = "linked",
) -> RemovalRecord:
    """Record and stage one additional path discovered at publication time.

    A target can be an internal symlink whose referent is not in the static
    target list; publishing the referent needs its own preimage so compensation
    and the classifier can prove its bytes.
    """
    relative = _safe_relative(relative)
    if any(preimage.path == relative for preimage in record.preimages):
        return record
    live = Path(project_path) / relative
    token = digest_path(live)
    label = f"{label_prefix}-{secrets.token_hex(4)}"
    while any(preimage.label == label for preimage in record.preimages):
        label = f"{label_prefix}-{secrets.token_hex(4)}"
    preimage = RemovalPreimage(
        label=label,
        path=relative,
        kind="copy",
        existed=token != _ABSENT,
        is_dir=_is_real_directory(live),
        digest=token,
    )
    if preimage.existed:
        staged = Path(project_path) / PREIMAGE_DIRECTORY / preimage.label
        staged.parent.mkdir(parents=True, exist_ok=True)
        if os.path.lexists(staged):
            _remove_owned_entry(staged)
        try:
            _copy_preimage(live, staged)
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to stage the linked preimage {live}: {error}"
            ) from error
        if digest_path(staged) != token:
            raise RemovalRecoveryError(
                f"The staged linked preimage {staged} does not match its digest."
            )
    return _save(
        project_path,
        replace(record, preimages=(*record.preimages, preimage)),
    )


def _validate_target_symlinks(
    project_path: Path,
    targets: Sequence[tuple[str, str, str]],
) -> None:
    """Refuse a target symlink whose referent is outside the project."""
    root = Path(project_path).resolve()
    for _label, relative, _kind in targets:
        live = Path(project_path) / relative
        if not live.is_symlink():
            continue
        try:
            referent = live.resolve()
        except OSError as error:
            raise RemovalRecoveryError(
                f"Failed to resolve the removal target {live}: {error}"
            ) from error
        try:
            referent.relative_to(root)
        except ValueError as error:
            raise RemovalRecoveryError(
                f"The removal target {relative!r} is a symlink to {referent}, "
                "which is outside the project. Point it inside the project or "
                "replace it with a regular file before removal."
            ) from error


def precompute_and_publish(
    project_path: Path,
    record: RemovalRecord,
    targets: Sequence[tuple[str, str, str]],
    *,
    apply: Callable[[Path], None],
) -> RemovalRecord:
    """Render/rewrite on an isolated copy, then record and publish the result.

    The copy carries applied state, the package and the embedded modules but
    not VCS data, build output or the recovery store.  Every target digest is
    recorded before any live replacement, so a fresh invocation can recognize
    the transaction's own output at each publication boundary.
    """
    _validate_target_symlinks(project_path, targets)
    with TemporaryDirectory(prefix="quickscale-remove-precompute-") as temp_dir:
        copy = Path(temp_dir) / "project"
        try:
            shutil.copytree(
                project_path,
                copy,
                ignore=_precompute_ignore(project_path),
                symlinks=True,
            )
        except (OSError, shutil.Error) as error:
            raise RemovalRecoveryError(
                f"Failed to prepare the removal precomputation copy: {error}"
            ) from error
        relocate_internal_symlinks(copy, project_path)
        apply(copy)
        planned = [
            (relative, digest_path(copy / relative))
            for _label, relative, _kind in targets
        ]
        for relative, token in planned:
            record = record_output(project_path, record, relative, token)
        for relative, token in planned:
            source = copy / relative
            live = Path(project_path) / relative
            if source.is_symlink() and live.is_symlink():
                live_referent = _project_relative_referent(live, project_path)
                copy_referent_relative = _project_relative_referent(source, copy)
                if (
                    live_referent is not None
                    and live_referent == copy_referent_relative
                ):
                    # The renderer writes through the copied link; publish a
                    # changed referent, but keep the live link text intact.
                    copy_referent = copy / live_referent
                    live_referent_path = Path(project_path) / live_referent
                    if digest_path(copy_referent) != digest_path(live_referent_path):
                        record = add_preimage(project_path, record, live_referent)
                        record = record_output(
                            project_path,
                            record,
                            live_referent,
                            digest_path(copy_referent),
                        )
                        token = digest_path(copy_referent)
                        if token == _ABSENT:
                            record = publish_absent(project_path, record, live_referent)
                        elif _is_real_directory(copy_referent):
                            record = publish_directory(
                                project_path,
                                record,
                                live_referent,
                                copy_referent,
                            )
                        else:
                            record = publish_file(
                                project_path,
                                record,
                                live_referent,
                                copy_referent,
                            )
                    record = record_output(
                        project_path,
                        record,
                        relative,
                        digest_path(live),
                    )
                    continue
            if token == _ABSENT:
                record = publish_absent(project_path, record, relative)
            elif _is_real_directory(source):
                record = publish_directory(project_path, record, relative, source)
            else:
                record = publish_file(project_path, record, relative, source)
    return record


def discard_prepared(project_path: Path) -> None:
    """Remove an interrupted staging store that made no live write."""
    record = load_record(project_path)
    if record is not None and record.phase != "prepared":
        raise RemovalRecoveryError(
            "The interrupted removal advanced past staging; reconcile "
            ".quickscale/remove-recovery before another project operation."
        )
    _clear_store(project_path)


def _save(project_path: Path, record: RemovalRecord) -> RemovalRecord:
    """Publish *record* and return it."""
    _write_record(project_path, record)
    return record


def set_phase(
    project_path: Path,
    record: RemovalRecord,
    phase: str,
    *,
    publication: str | None = None,
) -> RemovalRecord:
    """Record one recovery phase (and optional publication sub-state)."""
    if phase not in PHASES:
        raise RemovalRecoveryError(f"Unsupported removal phase: {phase!r}")
    if publication is not None and publication not in PUBLICATION_STATES:
        raise RemovalRecoveryError(
            f"Unsupported removal publication state: {publication!r}"
        )
    return _save(project_path, replace(record, phase=phase, publication=publication))


def record_output(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
    digest: str,
) -> RemovalRecord:
    """Record one content digest this transaction wrote for *relative*."""
    if digest != _ABSENT and not _DIGEST_PATTERN.fullmatch(digest):
        raise RemovalRecoveryError(f"Unsupported output digest: {digest!r}")
    if not any(preimage.path == relative for preimage in record.preimages):
        raise RemovalRecoveryError(
            f"The removal record does not carry a preimage for {relative!r}."
        )
    known = record.outputs.get(relative, ())
    if digest in known:
        return record
    outputs = dict(record.outputs)
    outputs[relative] = (*known, digest)
    return _save(project_path, replace(record, outputs=outputs))


def record_output_paths(
    project_path: Path,
    record: RemovalRecord,
    relatives: Iterable[str],
) -> RemovalRecord:
    """Record each live path's current digest (or recorded absence)."""
    updated = record
    for relative in relatives:
        updated = record_output(
            project_path,
            updated,
            relative,
            digest_path(Path(project_path) / relative),
        )
    return updated


def _preimage_for(record: RemovalRecord, relative: str) -> RemovalPreimage:
    """Return the recorded preimage for *relative*."""
    for preimage in record.preimages:
        if preimage.path == relative:
            return preimage
    raise RemovalRecoveryError(
        f"The removal record does not carry a preimage for {relative!r}."
    )


def move_module_tree(
    project_path: Path,
    record: RemovalRecord,
    relative: str,
) -> RemovalRecord:
    """Move the module tree into the store as one atomic rename.

    The live path becomes absent without a recursive delete, so a hard kill
    either keeps the tree in place or leaves it fully staged.  The publication
    sub-states are recorded around the rename.
    """
    preimage = _preimage_for(record, relative)
    if preimage.kind != "move" or (preimage.existed and not preimage.is_dir):
        raise RemovalRecoveryError(
            f"The removal record does not name {relative!r} as a moved tree."
        )
    live = Path(project_path) / relative
    staged = _staged_path(project_path, preimage)
    current = digest_path(live)
    if not preimage.existed:
        if current == _ABSENT:
            return record_output(project_path, record, relative, _ABSENT)
        raise RemovalRecoveryError(
            f"The module tree {relative!r} was absent before the removal but "
            "now holds bytes; reconcile the project manually."
        )
    if current == _ABSENT:
        if not os.path.lexists(staged):
            raise RemovalRecoveryError(
                f"The module tree {relative!r} is absent and its preimage is "
                "missing; reconcile the project manually."
            )
        if digest_path(staged) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged module tree for {relative!r} does not match its "
                "recorded digest; reconcile the project manually."
            )
        record = record_output(project_path, record, relative, _ABSENT)
        return set_phase(project_path, record, "mutating", publication="published")
    if current != preimage.digest:
        raise RemovalRecoveryError(
            f"The module tree {relative!r} changed after its preimage was "
            "recorded; reconcile the project manually."
        )
    record = set_phase(project_path, record, "mutating", publication="staging")
    try:
        staged.parent.mkdir(parents=True, exist_ok=True)
        os.replace(live, staged)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to move the module tree {live} into the removal store: {error}"
        ) from error
    record = set_phase(project_path, record, "mutating", publication="swapped")
    record = record_output(project_path, record, relative, _ABSENT)
    if digest_path(live) != _ABSENT:
        raise RemovalRecoveryError(
            f"The module tree {relative!r} is still present after its move."
        )
    return set_phase(project_path, record, "mutating", publication="published")


def _allowed_outputs(record: RemovalRecord, relative: str) -> set[str]:
    """Return the digests a live path may carry without becoming ambiguous."""
    return set(record.outputs.get(relative, ()))


def _absence_is_restorable(
    project_path: Path,
    record: RemovalRecord,
    preimage: RemovalPreimage,
    current: str,
) -> bool:
    """Return whether an absent live path is a recorded or restorable state."""
    if current != _ABSENT:
        return False
    if _ABSENT in _allowed_outputs(record, preimage.path):
        return True
    if preimage.kind == "move" and os.path.lexists(
        _staged_path(project_path, preimage)
    ):
        # The module tree's own removal is the recorded move; its absence is
        # intended and the staged tree proves the preimage is intact.
        return True
    if (
        record.publication_path == preimage.path
        and record.staged_directory is not None
        and os.path.lexists(Path(project_path) / record.staged_directory)
    ):
        return True
    return False


def ambiguous_paths(project_path: Path, record: RemovalRecord) -> list[str]:
    """Return preimage paths whose live bytes are neither preimage nor output."""
    ambiguous: list[str] = []
    for preimage in record.preimages:
        live = Path(project_path) / preimage.path
        current = digest_path(live)
        allowed = {preimage.digest, *_allowed_outputs(record, preimage.path)}
        if current in allowed or _absence_is_restorable(
            project_path, record, preimage, current
        ):
            continue
        ambiguous.append(preimage.path)
    return ambiguous


def _verify_preimages_unchanged(project_path: Path, record: RemovalRecord) -> None:
    """Refuse a ``prepared`` retry whose live preimages changed since staging."""
    changed = [
        preimage.path
        for preimage in record.preimages
        if digest_path(Path(project_path) / preimage.path) != preimage.digest
    ]
    if changed:
        raise RemovalRecoveryError(
            "The interrupted removal recorded preimages that no longer match "
            f"the project: {', '.join(changed)}. Reconcile the project "
            "manually; no file was restored."
        )


def _restore_copy(
    project_path: Path,
    preimage: RemovalPreimage,
    record: RemovalRecord,
) -> RemovalRecord:
    """Restore one ``copy`` preimage from the store and verify its digest."""
    staged = _staged_path(project_path, preimage)
    if not os.path.lexists(staged) or digest_path(staged) != preimage.digest:
        raise RemovalRecoveryError(
            f"The stored preimage for {preimage.path!r} is missing or does not "
            "match its recorded digest; no file was restored."
        )
    live = Path(project_path) / preimage.path
    if digest_path(live) == preimage.digest:
        return record
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    token = secrets.token_hex(8)
    if _is_real_directory(staged):
        restored = publication_root / f"{token}-staged"
        discarded = publication_root / f"{token}-discarded"
        try:
            shutil.copytree(staged, restored, symlinks=True)
        except (OSError, shutil.Error) as error:
            raise RemovalRecoveryError(
                f"Failed to stage the restoration of {preimage.path!r}: {error}"
            ) from error
        if digest_path(restored) != preimage.digest:
            raise RemovalRecoveryError(
                f"The staged restoration of {preimage.path!r} does not match "
                "its recorded digest."
            )
        return _swap_directory(
            project_path,
            record,
            preimage.path,
            restored,
            discarded,
            preimage.digest,
        )
    restored_file = publication_root / f"{token}-file"
    try:
        _copy_preimage(staged, restored_file)
        os.replace(restored_file, live)
    except BaseException as error:
        restored_file.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise RemovalRecoveryError(
                f"Failed to restore the removal preimage {live}: {error}"
            ) from error
        raise
    if digest_path(live) != preimage.digest:
        raise RemovalRecoveryError(
            f"The restored path {live} does not match its recorded digest."
        )
    return record_output(project_path, record, preimage.path, preimage.digest)


def _restore_move(
    project_path: Path,
    preimage: RemovalPreimage,
    *,
    strict: bool,
    record: RemovalRecord,
) -> RemovalRecord:
    """Move one staged module tree back to its live path."""
    live = Path(project_path) / preimage.path
    staged = _staged_path(project_path, preimage)
    live_digest = digest_path(live)
    if live_digest == preimage.digest:
        if os.path.lexists(staged):
            if digest_path(staged) != preimage.digest:
                raise RemovalRecoveryError(
                    f"The staged module tree for {preimage.path!r} does not "
                    "match its recorded digest."
                )
            _remove_owned_entry(staged)
        return record
    if not os.path.lexists(staged) or digest_path(staged) != preimage.digest:
        raise RemovalRecoveryError(
            f"The staged module tree for {preimage.path!r} is missing or does "
            "not match its recorded digest; no file was restored."
        )
    if live_digest != _ABSENT:
        if strict and live_digest not in _allowed_outputs(record, preimage.path):
            raise RemovalRecoveryError(
                f"The path {preimage.path!r} holds bytes the removal did not "
                "record; no file was restored."
            )
    publication_root = Path(project_path) / PUBLICATION_DIRECTORY
    publication_root.mkdir(parents=True, exist_ok=True)
    discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
    return _swap_directory(
        project_path,
        record,
        preimage.path,
        staged,
        discarded,
        preimage.digest,
    )


def _remove_for_rollback(
    project_path: Path,
    record: RemovalRecord,
    preimage: RemovalPreimage,
) -> RemovalRecord:
    """Remove a path that did not exist before the removal, resumably."""
    record = record_output(project_path, record, preimage.path, _ABSENT)
    live = Path(project_path) / preimage.path
    if not os.path.lexists(live):
        return record
    if _is_real_directory(live):
        publication_root = Path(project_path) / PUBLICATION_DIRECTORY
        publication_root.mkdir(parents=True, exist_ok=True)
        discarded = publication_root / f"{secrets.token_hex(8)}-discarded"
        os.replace(live, discarded)
        try:
            _remove_owned_entry(discarded)
        except RemovalRecoveryError:
            pass
        return record
    _remove_owned_entry(live)
    return record


def finish_rolled_back(
    project_path: Path,
    record: RemovalRecord,
) -> RemovalRecord:
    """Verify a completed rollback and clear its store without restoring again."""
    if record.phase != "rolled_back":
        raise RemovalRecoveryError(
            f"Cannot finish a rollback in the {record.phase!r} phase."
        )
    for preimage in record.preimages:
        if digest_path(Path(project_path) / preimage.path) != preimage.digest:
            raise RemovalRecoveryError(
                f"The path {preimage.path!r} does not match the rollback record; "
                "reconcile the project manually."
            )
    _clear_store(project_path)
    return record


def compensate(
    project_path: Path,
    record: RemovalRecord,
    *,
    strict: bool,
) -> RemovalRecord:
    """Restore every recorded preimage, verify it, and record ``rolled_back``.

    ``strict`` is used when the failure happened in an earlier process: a live
    path must then still carry its preimage, a digest the transaction recorded,
    or its recorded absence.  A failure caught in this process is compensated
    without that check because every write since the preimages were staged was
    made by this invocation under the project lock.
    """
    latest = load_record(project_path)
    if latest is not None and latest.transaction_id == record.transaction_id:
        record = latest
    if record.phase == "rolled_back":
        return finish_rolled_back(project_path, record)
    if record.phase != "rolling_back":
        record = set_phase(project_path, record, "rolling_back")
    if strict:
        changed = ambiguous_paths(project_path, record)
        if changed:
            raise RemovalRecoveryError(
                "The interrupted removal left paths the record cannot prove "
                f"it wrote: {', '.join(changed)}. Reconcile them manually; no "
                "file was restored."
            )
    if record.publication_path is not None:
        record = complete_pending_publication(project_path, record)
    for preimage in reversed(record.preimages):
        if not preimage.existed:
            live = Path(project_path) / preimage.path
            current = digest_path(live)
            if current == _ABSENT:
                continue
            if strict and current not in _allowed_outputs(record, preimage.path):
                raise RemovalRecoveryError(
                    f"The path {preimage.path!r} did not exist before the "
                    "removal but now holds unrecorded bytes; no file was "
                    "removed."
                )
            record = _remove_for_rollback(project_path, record, preimage)
            continue
        if preimage.kind == "move":
            record = _restore_move(project_path, preimage, strict=strict, record=record)
        else:
            record = _restore_copy(project_path, preimage, record)
    for preimage in record.preimages:
        current = digest_path(Path(project_path) / preimage.path)
        if current != preimage.digest:
            raise RemovalRecoveryError(
                f"The restored path {preimage.path!r} does not match the "
                "preimage recorded before the removal."
            )
    return set_phase(project_path, record, "rolled_back", publication="cleanup")


def _clear_store(project_path: Path) -> None:
    """Remove the recovery store after a committed or rolled-back removal."""
    store = recovery_directory(project_path)
    if not os.path.lexists(store):
        return
    try:
        info = os.lstat(store)
    except OSError as error:
        raise RemovalRecoveryError(
            f"Failed to inspect the removal recovery store {store}: {error}"
        ) from error
    if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode):
        raise RemovalRecoveryError(
            f"The removal recovery store {store} is not a regular directory; "
            "remove it after verifying its contents."
        )
    record = store / "record.yml"
    try:
        for child in list(store.iterdir()):
            if child.name == "record.yml":
                continue
            _remove_owned_entry(child)
        record.unlink(missing_ok=True)
        store.rmdir()
    except (OSError, RemovalRecoveryError) as error:
        raise RemovalCleanupError(
            f"Failed to clear the removal recovery store {store}: {error}"
        ) from error


def reclaim_orphaned_store(project_path: Path) -> bool:
    """Reclaim a store whose record was already removed by a committed cleanup.

    A store without a record made no live mutation (the record is published
    before the first write) or is the last debris of a committed removal whose
    receipt was removed before the remaining store entries.  The store is
    owner-only, so the next removal can safely retry its cleanup.
    """
    if load_record(project_path) is not None:
        return False
    store = recovery_directory(project_path)
    if not os.path.lexists(store):
        return False
    _clear_store(project_path)
    return True


def clear_committed(project_path: Path, record: RemovalRecord) -> RemovalRecord:
    """Record ``committed`` and remove the store, keeping the record durable.

    If the store cannot be cleared the record stays ``committed`` so the next
    invocation retries the cleanup instead of starting a second rollback.
    """
    record = set_phase(project_path, record, "committed", publication="cleanup")
    _clear_store(project_path)
    return record


def clear_rolled_back(project_path: Path, record: RemovalRecord) -> RemovalRecord:
    """Remove the store after a verified rollback."""
    _clear_store(project_path)
    return record


def begin(
    project_path: Path,
    *,
    module: str,
    project_package: str,
    targets: Sequence[tuple[str, str, str]],
) -> RemovalRecord:
    """Create the record and stage every preimage before the first live write.

    *targets* is a sequence of ``(label, project-relative path, kind)`` where
    ``kind`` is ``"copy"`` or ``"move"``.  The record is published first; a
    crash before the record exists leaves no live mutation and the store is
    reclaimed by the next attempt.
    """
    if not _MODULE_PATTERN.fullmatch(module):
        raise RemovalRecoveryError(f"Unsupported module name: {module!r}")
    if not _PACKAGE_PATTERN.fullmatch(project_package):
        raise RemovalRecoveryError(f"Unsupported project package: {project_package!r}")
    existing = load_record(project_path)
    if existing is not None:
        raise RemovalRecoveryError(
            "A removal recovery record already exists; retry the removal to "
            "continue it, or remove .quickscale/remove-recovery after manual "
            "reconciliation."
        )
    _ensure_dockerignore_rule(project_path)
    clean_state_stage_debris(project_path)
    _prepare_store(project_path)
    (Path(project_path) / PREIMAGE_DIRECTORY).mkdir(parents=True, exist_ok=True)

    preimages: list[RemovalPreimage] = []
    for label, raw_relative, kind in targets:
        relative = _safe_relative(raw_relative)
        if kind not in {"copy", "move"}:
            raise RemovalRecoveryError(f"Unsupported preimage kind: {kind!r}")
        live = Path(project_path) / relative
        current = digest_path(live)
        preimages.append(
            RemovalPreimage(
                label=label,
                path=relative,
                kind=kind,
                existed=current != _ABSENT,
                is_dir=_is_real_directory(live),
                digest=current,
            )
        )
    record = RemovalRecord(
        transaction_id=secrets.token_hex(16),
        module=module,
        phase="prepared",
        started_at=datetime.now(timezone.utc).isoformat(),
        project_package=project_package,
        preimages=tuple(preimages),
        outputs={},
    )
    record = _save(project_path, record)
    _stage_preimages(project_path, record)
    return set_phase(project_path, record, "mutating")


def _clean_up(
    project_path: Path,
    record: RemovalRecord,
    *,
    completed: bool,
) -> ResumeOutcome:
    """Clear a settled store, keeping a cleanup failure retryable."""
    try:
        _clear_store(project_path)
    except RemovalCleanupError as error:
        return ResumeOutcome(
            record=record if completed else None,
            completed=completed,
            start_fresh=False,
            cleanup_error=str(error),
        )
    return ResumeOutcome(
        record=record if completed else None,
        completed=completed,
        start_fresh=not completed,
    )


def resume(
    project_path: Path,
    *,
    module: str,
) -> ResumeOutcome:
    """Inspect a pending record for *module* and prepare the next step.

    - ``prepared`` re-verifies the live preimages, re-stages them and returns
      the record ready to continue;
    - ``mutating`` verifies every live path is a preimage or a recorded output
      and returns the record ready to continue;
    - ``finishing``/``committed`` verify the same and clean the store;
    - ``rolling_back``/``rolled_back`` finish or verify compensation, clean the
      store, and return no record so the caller can start a fresh removal.

    Raises:
        RemovalRecoveryError: When the record names another module or the live
            bytes are not provably this transaction's.
    """
    clean_state_stage_debris(project_path)
    record = load_record(project_path)
    if record is None:
        return ResumeOutcome(record=None, completed=False)
    if record.module != module:
        raise RemovalRecoveryError(
            f"An interrupted removal of module {record.module!r} is pending; "
            f"finish or reconcile it before removing {module!r}."
        )

    if record.phase == "prepared":
        _verify_preimages_unchanged(project_path, record)
        _stage_preimages(project_path, record)
        return ResumeOutcome(
            record=set_phase(project_path, record, "mutating"),
            completed=False,
        )

    if record.phase in {"mutating", "finishing"}:
        _stage_preimages(project_path, record)
        changed = ambiguous_paths(project_path, record)
        if changed:
            raise RemovalRecoveryError(
                "The interrupted removal left paths the record cannot prove it "
                f"wrote: {', '.join(changed)}. Reconcile them manually; no file "
                "was changed."
            )
        if record.publication_path is not None:
            record = complete_pending_publication(project_path, record)
        if record.phase == "finishing":
            record = set_phase(project_path, record, "committed", publication="cleanup")
            return _clean_up(project_path, record, completed=True)
        return ResumeOutcome(record=record, completed=False)

    if record.phase == "committed":
        return _clean_up(project_path, record, completed=True)

    if record.phase == "rolling_back":
        record = compensate(project_path, record, strict=True)
        return _clean_up(project_path, record, completed=False)

    if record.phase == "rolled_back":
        if record.publication_path is not None:
            record = complete_pending_publication(project_path, record)
        for preimage in record.preimages:
            if digest_path(Path(project_path) / preimage.path) != preimage.digest:
                raise RemovalRecoveryError(
                    f"The path {preimage.path!r} does not match the rollback "
                    "record; reconcile the project manually."
                )
        return _clean_up(project_path, record, completed=False)

    raise RemovalRecoveryError(
        f"The removal recovery record has an unhandled phase {record.phase!r}."
    )
