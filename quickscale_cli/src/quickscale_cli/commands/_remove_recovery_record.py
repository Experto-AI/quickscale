"""Closed-schema record and validation for ``quickscale remove`` recovery.

Implementation detail of :mod:`quickscale_cli.commands._remove_recovery`.
The schema, record I/O and ``load_record`` validation live beside the
lifecycle surface in their own module, so the hub module stays below the
source-size gate.
"""

from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Mapping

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
    loader = _StrictLoader(text)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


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


def _existing_record_path(project_path: Path) -> Path | None:
    """Return the record path when a usable store and record exist."""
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
    return path


def _parse_record_document(path: Path) -> dict[str, Any]:
    """Read and schema-check the top level of the record at *path*."""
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
    return data


def _parse_record_identity(
    path: Path, data: dict[str, Any]
) -> tuple[str, str, str, str, str]:
    """Validate the identifying scalar fields of the record at *path*."""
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
    return (
        transaction_id,
        module,
        phase,
        started_at,
        project_package,
    )


def _parse_publication_fields(
    path: Path, data: dict[str, Any]
) -> tuple[Any, str | None, str | None, str | None]:
    """Validate the publication sub-state fields of the record at *path*."""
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
    return (
        publication,
        publication_path,
        staged_directory,
        discarded_directory,
    )


def _validate_preimage_fields(
    path: Path, label: str, relative: str, raw_preimage: dict[Any, Any]
) -> tuple[str, bool, bool, str]:
    """Validate kind, existence flags and digest of one raw preimage."""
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
    return kind, existed, is_dir, digest


def _parse_preimage(
    path: Path, raw_preimage: object, labels: set[str], paths: set[str]
) -> RemovalPreimage:
    """Validate and build one preimage, registering its label and path."""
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
    kind, existed, is_dir, digest = _validate_preimage_fields(
        path, label, relative, raw_preimage
    )
    return RemovalPreimage(
        label=label,
        path=relative,
        kind=kind,
        existed=existed,
        is_dir=is_dir,
        digest=digest,
    )


def _parse_preimages(
    path: Path, raw_preimages: object
) -> tuple[tuple[RemovalPreimage, ...], set[str]]:
    """Validate the preimage section of the record at *path*."""
    if not isinstance(raw_preimages, list) or not raw_preimages:
        raise RemovalRecoveryError(
            f"The removal recovery record {path} does not record any preimages."
        )
    preimages: list[RemovalPreimage] = []
    labels: set[str] = set()
    paths: set[str] = set()
    for raw_preimage in raw_preimages:
        preimages.append(_parse_preimage(path, raw_preimage, labels, paths))
    return tuple(preimages), paths


def _parse_outputs(
    path: Path, raw_outputs: object, paths: set[str]
) -> dict[str, tuple[str, ...]]:
    """Validate the outputs section of the record at *path*."""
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
    return outputs


def load_record(project_path: Path) -> RemovalRecord | None:
    """Load and validate the removal record, returning ``None`` when absent.

    A store directory is not itself a record: before the record is published no
    live byte has changed, so a store without a record is abandoned staging.
    A record that exists must be a regular file carrying the closed schema.

    Raises:
        RemovalRecoveryError: When the store or record exists in an unusable
            form, or the record does not match the supported schema.
    """
    path = _existing_record_path(project_path)
    if path is None:
        return None
    data = _parse_record_document(path)
    transaction_id, module, phase, started_at, project_package = _parse_record_identity(
        path, data
    )
    publication, publication_path, staged_directory, discarded_directory = (
        _parse_publication_fields(path, data)
    )
    preimages, paths = _parse_preimages(path, data.get("preimages"))
    outputs = _parse_outputs(path, data.get("outputs"), paths)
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


def _preimage_for(record: RemovalRecord, relative: str) -> RemovalPreimage:
    """Return the recorded preimage for *relative*."""
    for preimage in record.preimages:
        if preimage.path == relative:
            return preimage
    raise RemovalRecoveryError(
        f"The removal record does not carry a preimage for {relative!r}."
    )
