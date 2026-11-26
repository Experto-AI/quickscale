"""Durable journal for one website-migration recipient promotion.

The journal records the paths and rename-stable identities a promotion owns
before the first rename. It is written and synced through a private temporary
file, so a retry can read a complete record and a pre-existing sibling is never
truncated. The caller verifies the recorded paths against the current
recipient before using the record.

The journal also records whether the previous recipient held any entry. A
retained directory with no ownership marker can only be proved to be the
previous recipient when that record says it was empty, so a markerless empty
replacement is never restored over a recipient that held content.
"""

from dataclasses import dataclass
import json
import os
import tempfile
from pathlib import Path


_PROMOTION_SCHEMA = 4
_PHASES = {
    "initializing",
    "applying",
    "prepared",
    "published",
    "discarding",
}


@dataclass(frozen=True)
class PromotionJournal:
    """The durable record of one in-flight recipient promotion."""

    recipient: Path
    retained: Path
    stage_project: Path
    recipient_identity: tuple[int, int] | None
    recipient_was_empty: bool
    staged_identity: tuple[int, int] | None
    token: str
    phase: str
    run_identity: tuple[int, int] | None = None
    stage_identity: tuple[int, int] | None = None
    scratch_identity: tuple[int, int] | None = None
    creation_identity: tuple[int, int] | None = None
    discard_identity: tuple[int, int] | None = None


def _journal_identity(
    value: object,
    *,
    allow_none: bool,
    label: str,
    journal_path: Path,
) -> tuple[int, int] | None:
    """Parse one journal identity, refusing anything but two integers."""
    if value is None and allow_none:
        return None
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not all(type(part) is int for part in value)
    ):
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            f"{label} must be two integers or null."
        )
    return (int(value[0]), int(value[1]))


def _write_promotion_journal(
    journal_path: Path,
    *,
    recipient: Path,
    project_dir: Path,
    retained_dir: Path,
    recipient_identity: tuple[int, int] | None,
    recipient_was_empty: bool,
    staged_identity: tuple[int, int] | None,
    token: str,
    phase: str = "prepared",
    run_identity: tuple[int, int] | None = None,
    stage_identity: tuple[int, int] | None = None,
    scratch_identity: tuple[int, int] | None = None,
    creation_identity: tuple[int, int] | None = None,
    discard_identity: tuple[int, int] | None = None,
) -> None:
    """Write and sync the promotion journal before the first filesystem change."""
    payload = {
        "phase": phase,
        "schema": _PROMOTION_SCHEMA,
        "recipient": str(recipient),
        "retained": str(retained_dir),
        "stage_project": str(project_dir),
        "recipient_identity": (
            list(recipient_identity) if recipient_identity is not None else None
        ),
        "recipient_was_empty": recipient_was_empty,
        "staged_identity": (
            list(staged_identity) if staged_identity is not None else None
        ),
        "run_identity": (list(run_identity) if run_identity is not None else None),
        "stage_identity": (
            list(stage_identity) if stage_identity is not None else None
        ),
        "scratch_identity": (
            list(scratch_identity) if scratch_identity is not None else None
        ),
        "creation_identity": (
            list(creation_identity) if creation_identity is not None else None
        ),
        "discard_identity": (
            list(discard_identity) if discard_identity is not None else None
        ),
        "token": token,
    }
    try:
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{recipient.name}.promotion.",
            suffix=".tmp",
            dir=journal_path.parent,
        )
    except OSError as exc:
        raise ValueError(
            f"Could not create the promotion journal beside {journal_path}: {exc}"
        ) from exc
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, journal_path)
    except OSError as exc:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise ValueError(
            f"Could not record the promotion journal at {journal_path}: {exc}"
        ) from exc

    try:
        directory = os.open(journal_path.parent, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(directory)
    except OSError:
        pass
    finally:
        os.close(directory)


def _same_resolved_path(recorded: object, expected: Path) -> bool:
    """Compare a recorded path with the expected one by filesystem identity."""
    if not isinstance(recorded, str) or not recorded:
        return False
    try:
        return Path(recorded).resolve() == expected.resolve()
    except OSError, RuntimeError:
        return False


def _journal_stage_project(
    payload: dict[str, object], stage_dir: Path, journal_path: Path
) -> Path:
    """Parse the staged project path beneath the journal's stage directory."""
    stage_project = payload.get("stage_project")
    if not isinstance(stage_project, str) or not stage_project:
        raise ValueError(
            f"Refusing a promotion journal with an unexpected staged project: "
            f"{journal_path} stage_project={stage_project!r}."
        )
    stage_project_path = Path(stage_project)
    if not stage_project_path.name or not stage_project_path.parent.name:
        raise ValueError(
            f"Refusing a promotion journal with an unexpected staged project: "
            f"{journal_path} stage_project={stage_project!r}."
        )
    try:
        recorded_stage = stage_project_path.resolve().parent.parent
    except (OSError, RuntimeError) as exc:
        raise ValueError(
            f"Refusing a promotion journal whose staged project cannot be "
            f"resolved: {journal_path} stage_project={stage_project!r}: {exc}."
        ) from exc
    if recorded_stage != stage_dir.resolve():
        raise ValueError(
            f"Refusing a promotion journal with an unexpected staged project: "
            f"{journal_path} stage_project={stage_project!r}."
        )
    return stage_project_path


def _read_promotion_journal(
    journal_path: Path,
    *,
    recipient: Path,
    retained_dir: Path,
    stage_dir: Path,
) -> PromotionJournal:
    """Read and strictly validate the journal for this recipient."""
    try:
        raw = journal_path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(
            f"Could not read the promotion journal at {journal_path}: {exc}"
        ) from exc
    except UnicodeDecodeError as exc:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: {exc}"
        ) from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: {exc}"
        ) from exc
    if not isinstance(payload, dict):
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "the document is not an object."
        )
    if payload.get("schema") != _PROMOTION_SCHEMA:
        raise ValueError(
            f"Refusing an unsupported promotion journal at {journal_path}: "
            f"schema {payload.get('schema')!r}."
        )
    expected_paths = {
        "recipient": recipient,
        "retained": retained_dir,
    }
    for key, expected in expected_paths.items():
        if not _same_resolved_path(payload.get(key), expected):
            raise ValueError(
                f"Refusing a promotion journal that names another path: "
                f"{journal_path} {key}={payload.get(key)!r}, expected {expected!r}."
            )
    stage_project_path = _journal_stage_project(payload, stage_dir, journal_path)
    recipient_identity = _journal_identity(
        payload.get("recipient_identity"),
        allow_none=True,
        label="recipient_identity",
        journal_path=journal_path,
    )
    recipient_was_empty = payload.get("recipient_was_empty")
    if type(recipient_was_empty) is not bool:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "recipient_was_empty must be a boolean."
        )
    phase = payload.get("phase")
    if not isinstance(phase, str) or phase not in _PHASES:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            f"phase must be one of {sorted(_PHASES)}."
        )
    staged_identity = _journal_identity(
        payload.get("staged_identity"),
        allow_none=phase == "initializing",
        label="staged_identity",
        journal_path=journal_path,
    )
    if staged_identity is None and phase != "initializing":
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "staged_identity is required after initialization."
        )
    run_identity = _journal_identity(
        payload.get("run_identity"),
        allow_none=True,
        label="run_identity",
        journal_path=journal_path,
    )
    stage_identity = _journal_identity(
        payload.get("stage_identity"),
        allow_none=True,
        label="stage_identity",
        journal_path=journal_path,
    )
    scratch_identity = _journal_identity(
        payload.get("scratch_identity"),
        allow_none=True,
        label="scratch_identity",
        journal_path=journal_path,
    )
    creation_identity = _journal_identity(
        payload.get("creation_identity"),
        allow_none=True,
        label="creation_identity",
        journal_path=journal_path,
    )
    token = payload.get("token")
    if not isinstance(token, str) or not token:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "token is required."
        )
    if phase == "discarding" and "discard_identity" not in payload:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "discard_identity is required for a discard."
        )
    discard_identity = _journal_identity(
        payload.get("discard_identity"),
        allow_none=True,
        label="discard_identity",
        journal_path=journal_path,
    )
    expected_run = "run"
    if stage_project_path.parent.name != expected_run:
        raise ValueError(
            f"Refusing a promotion journal with an unexpected staged project: "
            f"{journal_path} stage_project={stage_project_path!r}, expected it beneath "
            f"the run directory {expected_run!r}."
        )
    return PromotionJournal(
        recipient=recipient,
        retained=retained_dir,
        stage_project=stage_project_path,
        recipient_identity=recipient_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        token=token,
        phase=phase,
        run_identity=run_identity,
        stage_identity=stage_identity,
        scratch_identity=scratch_identity,
        creation_identity=creation_identity,
        discard_identity=discard_identity,
    )
