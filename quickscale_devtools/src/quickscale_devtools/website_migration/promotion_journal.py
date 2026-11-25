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


_PROMOTION_SCHEMA = 2


@dataclass(frozen=True)
class PromotionJournal:
    """The durable record of one in-flight recipient promotion."""

    recipient: Path
    retained: Path
    stage_project: Path
    recipient_identity: tuple[int, int] | None
    recipient_was_empty: bool
    staged_identity: tuple[int, int]
    token: str
    phase: str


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
    staged_identity: tuple[int, int],
    token: str,
    phase: str = "prepared",
) -> None:
    """Write and sync the promotion journal before the first rename."""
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
        "staged_identity": list(staged_identity),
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
        "recipient": str(recipient),
        "retained": str(retained_dir),
    }
    for key, expected in expected_paths.items():
        if payload.get(key) != expected:
            raise ValueError(
                f"Refusing a promotion journal that names another path: "
                f"{journal_path} {key}={payload.get(key)!r}, expected {expected!r}."
            )
    stage_project = payload.get("stage_project")
    if (
        not isinstance(stage_project, str)
        or Path(stage_project).parent != stage_dir
        or not Path(stage_project).name
    ):
        raise ValueError(
            f"Refusing a promotion journal with an unexpected staged project: "
            f"{journal_path} stage_project={stage_project!r}."
        )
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
    staged_identity = _journal_identity(
        payload.get("staged_identity"),
        allow_none=False,
        label="staged_identity",
        journal_path=journal_path,
    )
    if staged_identity is None:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "staged_identity is required."
        )
    token = payload.get("token")
    if not isinstance(token, str) or not token:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "token is required."
        )
    phase = payload.get("phase")
    if not isinstance(phase, str) or phase not in {"prepared", "published"}:
        raise ValueError(
            f"Refusing a malformed promotion journal at {journal_path}: "
            "phase must be 'prepared' or 'published'."
        )
    return PromotionJournal(
        recipient=recipient,
        retained=retained_dir,
        stage_project=Path(stage_project),
        recipient_identity=recipient_identity,
        recipient_was_empty=recipient_was_empty,
        staged_identity=staged_identity,
        token=token,
        phase=phase,
    )
