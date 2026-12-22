"""Recovery-ledger schema and loader for QuickScale F12.1b.

The recovery ledger is a YAML file (``.quickscale/apply-recovery.yml``) that
records *where an interrupted apply stopped*: the resume checkpoint, the git
index checkpoint captured at the post-embed boundary, and optional diagnostic
step-progress entries keyed by the stable
:data:`~quickscale_core.apply.step.APPLY_STEPS` step ids.  It also
carries the optional canonical apply-intent identity
(:class:`~quickscale_core.apply.intent.ApplyIntentRecord`) for the pre-effect
resume gate to compare before a completed prefix is reused.

Design invariants
-----------------
* **One state owner.**  ``.quickscale/state.yml`` is the sole authoritative
  applied-state store.  The recovery ledger never embeds a second applied-state
  snapshot; resume reads ``state.yml`` and uses the ledger only for the resume
  pointer and diagnostic progress.
* **Presence semantics are unchanged.**  Resume gating is driven purely by
  whether the ledger file *exists* (``recovery_state is not None``), matching
  the existing ``apply_command.py`` pattern.  The ``step_progress`` section
  is diagnostic-only and must never be used as a resume gate.
* **Fail-hard / no-legacy-fallback.**  A ledger file that is malformed or that
  references an unknown step id raises :class:`LedgerError` immediately.  There
  is no silent degradation.  Ledgers written before the single-owner change
  still load: this parser ignores their old applied-state section.  The CLI
  reads that section once, outside this module, only to migrate an interrupted
  legacy apply into ``state.yml``.
* **state.yml is a separate concern.**  The ``step_progress`` section only
  exists in the recovery ledger; the canonical ``state.yml`` schema is never
  extended with recovery-only fields.

Serialization convention
------------------------
* File path: ``<project_root>/.quickscale/apply-recovery.yml``
* Atomic write via ``.quickscale/apply-recovery.tmp`` (distinct from
  ``state.yml``'s ``.tmp``).
* PyYAML ``yaml.dump(..., default_flow_style=False, sort_keys=False)``.

No imports from ``quickscale_cli`` are permitted here; this module is pure
``quickscale_core`` domain code.
"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from quickscale_core.apply.intent import ApplyIntentError, ApplyIntentRecord
from quickscale_core.apply.ledger_evidence import (
    DOCKER_EVIDENCE_VERSION,
    validate_docker_evidence,
)
from quickscale_core.apply.step import APPLY_STEPS
from quickscale_core.schema.state_schema import StateError

# ---------------------------------------------------------------------------
# Public error type
# ---------------------------------------------------------------------------

_VALID_STEP_IDS: frozenset[str] = frozenset(s.step_id for s in APPLY_STEPS)


class LedgerError(StateError):
    """Raised when the recovery ledger file is malformed or inconsistent.

    Subclasses :class:`~quickscale_core.schema.state_schema.StateError` so
    that callers that already catch ``StateError`` will also catch ledger
    failures without code changes.
    """

    pass


# ---------------------------------------------------------------------------
# AF5 resume-checkpoint entry
# ---------------------------------------------------------------------------


@dataclass
class ResumeCheckpoint:
    """AF5 resume/checkpoint metadata for the apply recovery ledger.

    This object stores the step-level resume checkpoint that the AF5 runner
    expansion (Phase 2+) will use to resume an interrupted apply pass from
    a specific step rather than re-running from the beginning.

    For Phase 1, the shape is defined and frozen here so that the recovery
    ledger YAML contract is stable before any runner code is written.
    Consumers that save or update the recovery ledger must carry the
    ``resume_checkpoint`` field forward when it is present in the existing
    ledger (caller parity / AF6-era compatibility).

    Attributes:
        resume_step_id: The stable step id (from
            :data:`~quickscale_core.apply.step.APPLY_STEPS`) from which
            resume should begin.  Step bodies with ``resume="idempotent-rerun"``
            are presence-gated and safe to re-run.
        suspend_after_step_id: Optional step id at which execution should
            pause after the resume pass completes.  When ``None`` the resume
            runs to completion.
        checkpoint_tree_id: The git tree id captured at checkpoint time.
            Mirrors the top-level ``git_index_checkpoint`` on the ledger but
            is duplicated here so that the resume checkpoint is self-describing.
    """

    resume_step_id: str
    suspend_after_step_id: str | None = None
    checkpoint_tree_id: str | None = None

    def to_dict(self) -> dict[str, str | None]:
        """Serialise to a YAML-friendly mapping."""
        result: dict[str, str | None] = {
            "resume_step_id": self.resume_step_id,
        }
        if self.suspend_after_step_id is not None:
            result["suspend_after_step_id"] = self.suspend_after_step_id
        if self.checkpoint_tree_id is not None:
            result["checkpoint_tree_id"] = self.checkpoint_tree_id
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ResumeCheckpoint":
        """Build a :class:`ResumeCheckpoint` from a raw mapping.

        Raises:
            LedgerError: If the ``resume_step_id`` field is absent or
                invalid, or if the step id is not recognised.
        """
        if not isinstance(data, dict):
            raise LedgerError(
                f"resume_checkpoint must be a mapping, got {type(data).__name__}"
            )

        if "resume_step_id" not in data:
            raise LedgerError(
                "resume_checkpoint is missing required field 'resume_step_id'"
            )

        resume_step_id = data["resume_step_id"]
        if not isinstance(resume_step_id, str) or not resume_step_id:
            raise LedgerError(
                f"resume_checkpoint 'resume_step_id' must be a non-empty string, "
                f"got {resume_step_id!r}"
            )

        # Validate against the registry — fail hard on unknown ids.
        if resume_step_id not in _VALID_STEP_IDS:
            raise LedgerError(
                f"resume_checkpoint references unknown step_id={resume_step_id!r}. "
                f"Valid ids: {sorted(_VALID_STEP_IDS)}"
            )

        suspend_after = data.get("suspend_after_step_id")
        if suspend_after is not None:
            if not isinstance(suspend_after, str) or not suspend_after:
                raise LedgerError(
                    f"resume_checkpoint 'suspend_after_step_id' must be a non-empty "
                    f"string, got {suspend_after!r}"
                )
            if suspend_after not in _VALID_STEP_IDS:
                raise LedgerError(
                    f"resume_checkpoint references unknown "
                    f"suspend_after_step_id={suspend_after!r}. "
                    f"Valid ids: {sorted(_VALID_STEP_IDS)}"
                )

        checkpoint_tree_id = data.get("checkpoint_tree_id")
        if checkpoint_tree_id is not None and (
            not isinstance(checkpoint_tree_id, str) or not checkpoint_tree_id
        ):
            raise LedgerError(
                f"resume_checkpoint 'checkpoint_tree_id' must be a non-empty "
                f"string, got {checkpoint_tree_id!r}"
            )

        return cls(
            resume_step_id=resume_step_id,
            suspend_after_step_id=suspend_after,
            checkpoint_tree_id=checkpoint_tree_id,
        )


# ---------------------------------------------------------------------------
# Step-progress entry
# ---------------------------------------------------------------------------


@dataclass
class StepProgress:
    """Diagnostic progress record for a single apply step.

    This object is **diagnostic-only**.  It must never be used to gate
    resume behaviour.

    Attributes:
        step_id: Stable id from the :data:`~quickscale_core.apply.step.APPLY_STEPS`
            registry.
        status: Free-form status string, e.g. ``"completed"``, ``"failed"``,
            ``"skipped"``.
        detail: Optional human-readable detail message recorded at runtime.
    """

    step_id: str
    status: str
    detail: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a YAML-friendly mapping."""
        result: dict[str, Any] = {
            "step_id": self.step_id,
            "status": self.status,
        }
        if self.detail is not None:
            result["detail"] = self.detail
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StepProgress":
        """Build a :class:`StepProgress` from a raw mapping.

        Raises:
            LedgerError: If required fields are missing or the step_id is not
                in the :data:`~quickscale_core.apply.step.APPLY_STEPS` registry.
        """
        if not isinstance(data, dict):
            raise LedgerError(
                f"Each step_progress entry must be a mapping, got {type(data).__name__}"
            )
        if "step_id" not in data:
            raise LedgerError("step_progress entry is missing required field 'step_id'")
        if "status" not in data:
            raise LedgerError("step_progress entry is missing required field 'status'")

        step_id = data["step_id"]
        if not isinstance(step_id, str) or not step_id:
            raise LedgerError(
                f"step_progress entry 'step_id' must be a non-empty string, "
                f"got {step_id!r}"
            )

        # Validate against the registry — fail hard on unknown ids.
        if step_id not in _VALID_STEP_IDS:
            raise LedgerError(
                f"step_progress references unknown step_id={step_id!r}. "
                f"Valid ids: {sorted(_VALID_STEP_IDS)}"
            )

        status = data["status"]
        if not isinstance(status, str) or not status:
            raise LedgerError(
                f"step_progress entry 'status' must be a non-empty string, "
                f"got {status!r}"
            )

        detail = data.get("detail")
        if detail is not None and not isinstance(detail, str):
            raise LedgerError(
                f"step_progress entry 'detail' must be a string or absent, "
                f"got {type(detail).__name__}"
            )

        return cls(step_id=step_id, status=status, detail=detail)


# ---------------------------------------------------------------------------
# Recovery ledger dataclass
# ---------------------------------------------------------------------------


@dataclass
class RecoveryLedger:
    """Parsed representation of ``.quickscale/apply-recovery.yml``.

    The ledger records recovery *metadata* only.  Applied state — project
    identity, modules, managed-file hashes, and adopted contract steps — lives
    in ``.quickscale/state.yml`` and is never duplicated here.

    Attributes:
        git_index_checkpoint: Git tree-id captured at the time the recovery
            ledger was written.  Records the current git-index state for
            diagnostic or recovery reference.  **Required — present ledgers
            must carry a non-empty string.**
        resume_checkpoint: Optional AF5 resume/checkpoint metadata.
            When present, the ledger carries a step-level checkpoint that
            the AF5 runner uses to resume from a specific step.  Absent in
            AF6-era ledgers; backward-compatible by default.
            **Preserved on save when present.**
        step_progress: Optional mapping of step_id to
            :class:`StepProgress`.  May be empty or absent (``None``);
            both are treated as valid.  **Diagnostic-only.**
        intent: Optional canonical apply-intent identity
            (:class:`~quickscale_core.apply.intent.ApplyIntentRecord`).
            Absent in ledgers written before the apply-intent identity; retained across checkpoints and
            removed with the ledger on completion.  It binds the completed
            prefix to the desired configuration; it is not applied state.
        docker_evidence: Optional versioned evidence identifying the live
            Docker target: the effective Compose identity, the Docker daemon,
            the exact Compose volume labels and, once migrations are reached,
            the PostgreSQL cluster/database identity.  A Docker-enabled resume
            verifies this evidence against the live target before it attaches
            volumes or runs migrations; legacy `{fingerprint, environment}`
            records are readable but never authorize a retry.
            **Kept as the fifth positional argument.**
        first_provision: Whether this apply is still provisioning the project
            for the first time.  A fresh bind records ``True`` when no
            authoritative state existed; the flag stays durable across
            checkpoints until the Docker startup evidence confirms the live
            target, so a resume keeps the first-start volume guard even though
            the post-embed snapshot has already written ``state.yml``.
            ``None`` means an older ledger predates the marker; a plain
            Docker retry from such a ledger is refused rather than guessed.
        docker_startup_attempted: Whether startup was dispatched before its
            target evidence was recorded; an unproven attempt refuses a retry.
        docker_namespace: Compose project of the Docker attempt this ledger
            last recorded.  It binds the attempt to the namespace whose
            settlement marker must clear before a retry can rewrite the
            checkout or replace this record, even when the retry resolves a
            different namespace from its own environment.  Absent in older
            ledgers; current evidence supplies the project, and an attempt with
        neither binding nor current evidence refuses retry and discard
        rather than guessing from the retry's environment.
        railway_deploy_submitted_at: ISO-8601 UTC time a detached Railway
            deploy submission was about to be dispatched for step 14,
            recorded before dispatch so an interruption cannot be mistaken
            for "never submitted".  It is an ambiguity marker, not a
            dispatch receipt: a retry whose step-14 checkpoint never landed
            refuses rather than submitting again, because a deployment
            listing cannot prove which submission created a deployment.
        railway_deploy_tracking_format: Format of the submission marker
            above.  Ledgers written before the marker existed carry ``0``;
            a retry reaching step 14 from such a ledger refuses, because
            the earlier CLI cannot prove no submission happened.  Only a
            fresh bind under a tracking CLI stamps ``1`` -- replay writes
            never upgrade a legacy ledger, or they would erase exactly
            that ambiguity.  ``2`` is the operator reconciliation stamp
            the dashboard-proof edit sets after reconciling a recorded
            or pre-tracking submission; a reconciled retry that still
            owes step 14 admits only under that stamp, never under the
            format-1 shape a fresh bind writes untouched.  ``3`` is the
            positive-proof stamp: the operator proved a deployment the
            interrupted apply created exists, so the retry checkpoints
            step 14 without submitting again, wherever the cursor sits.
        operation_token: Per-operation identity minted at bind time and
            carried across every rewrite of this ledger.  Embed
            checkpoints record it so a retry can prove the pending
            operation itself embedded a module, across separate
            operations that happen to share an intent digest.
        confirm_contract_adoption: Whether the bound invocation passed
            ``--confirm-contract-adoption``.  ``None`` means an older
            ledger predates the marker; a retry that drops a recorded
            confirmation refuses as stale intent instead of silently
            losing it, while adding one on retry stays allowed.
        acknowledge_contract_vintage: Whether the bound invocation passed
            ``--acknowledge-contract-vintage``; same presence semantics
            as *confirm_contract_adoption*.
    """

    git_index_checkpoint: str
    resume_checkpoint: ResumeCheckpoint | None = field(default=None)
    step_progress: dict[str, StepProgress] | None = field(default=None)
    intent: ApplyIntentRecord | None = field(default=None)
    docker_evidence: dict[str, Any] | None = field(default=None)
    first_provision: bool | None = field(default=None)
    docker_startup_attempted: bool = field(default=False)
    docker_namespace: str | None = field(default=None)
    railway_deploy_submitted_at: str | None = field(default=None)
    railway_deploy_tracking_format: int = field(default=0)
    operation_token: str | None = field(default=None)
    confirm_contract_adoption: bool | None = field(default=None)
    acknowledge_contract_vintage: bool | None = field(default=None)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to a YAML-friendly mapping suitable for atomic write."""
        data: dict[str, Any] = {}

        if self.resume_checkpoint is not None:
            data["resume_checkpoint"] = self.resume_checkpoint.to_dict()

        if self.intent is not None:
            data["intent"] = self.intent.to_dict()

        if self.first_provision is not None:
            data["first_provision"] = self.first_provision

        if self.docker_startup_attempted:
            data["docker_startup_attempted"] = True

        if self.docker_evidence is not None:
            data["docker_evidence"] = self.docker_evidence

        if self.docker_namespace is not None:
            data["docker_namespace"] = self.docker_namespace

        if self.railway_deploy_submitted_at is not None:
            data["railway_deploy_submitted_at"] = self.railway_deploy_submitted_at
        if self.railway_deploy_tracking_format:
            data["railway_deploy_tracking_format"] = self.railway_deploy_tracking_format

        if self.operation_token is not None:
            data["operation_token"] = self.operation_token

        if self.confirm_contract_adoption is not None:
            data["confirm_contract_adoption"] = self.confirm_contract_adoption

        if self.acknowledge_contract_vintage is not None:
            data["acknowledge_contract_vintage"] = self.acknowledge_contract_vintage

        if self.step_progress:
            data["step_progress"] = [
                entry.to_dict() for entry in self.step_progress.values()
            ]

        data["git_index_checkpoint"] = self.git_index_checkpoint

        return data


# ---------------------------------------------------------------------------
# Ledger manager
# ---------------------------------------------------------------------------

_LEDGER_FILENAME = "apply-recovery.yml"
_LEDGER_TMP_FILENAME = "apply-recovery.tmp"


class LedgerManager:
    """Manages the recovery-ledger file for a QuickScale project.

    The recovery ledger lives at ``<project_root>/.quickscale/apply-recovery.yml``.
    This manager provides three operations:

    * :meth:`load` — deserialise the ledger; returns ``None`` when the file
      is absent; raises :class:`LedgerError` on any malformed or inconsistent
      content.
    * :meth:`save` — serialise a :class:`RecoveryLedger` atomically via a
      temporary file.
    * :attr:`ledger_file` — the resolved :class:`~pathlib.Path` for the
      ledger file (useful for presence checks in callers).
    """

    def __init__(self, project_path: Path) -> None:
        self._project_path = Path(project_path)
        self._state_dir = self._project_path / ".quickscale"
        self.ledger_file = self._state_dir / _LEDGER_FILENAME
        self._tmp_file = self._state_dir / _LEDGER_TMP_FILENAME

    # ------------------------------------------------------------------
    # Public interface
    # ------------------------------------------------------------------

    def load(self) -> RecoveryLedger | None:
        """Load and validate the recovery ledger.

        Returns:
            A parsed :class:`RecoveryLedger` if the file exists and is valid,
            or ``None`` if the file does not exist.

        Raises:
            LedgerError: If the file exists but is unreadable, not a regular
                file, malformed, or inconsistent.
                "Inconsistent" includes: not a YAML mapping, missing the
                required ``git_index_checkpoint`` field, ``step_progress``
                containing a step id that is not in the
                :data:`~quickscale_core.apply.step.APPLY_STEPS` registry, or an
                ``intent`` section this reader cannot interpret (including a
                format written by a newer QuickScale).
        """
        try:
            mode = self.ledger_file.lstat().st_mode
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise LedgerError(
                f"Failed to inspect recovery ledger {self.ledger_file}: {exc}"
            ) from exc
        if not stat.S_ISREG(mode):
            raise LedgerError(
                f"The recovery ledger {self.ledger_file} is not a regular file. "
                "Fix or clear it before running 'quickscale apply'."
            )

        # Open non-blocking so a path swapped after the lstat cannot hang the
        # reader, then validate the opened descriptor.
        try:
            descriptor = os.open(
                self.ledger_file,
                os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW,
            )
        except OSError as exc:
            # The lstat already observed a present record, so a failed open
            # (including a swapped symlink or a vanished path) is a refusal.
            raise LedgerError(
                f"Failed to read recovery ledger {self.ledger_file}: {exc}"
            ) from exc
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise LedgerError(
                    f"The recovery ledger {self.ledger_file} changed to a "
                    "non-regular file. Fix or clear it before running "
                    "'quickscale apply'."
                )
            with os.fdopen(descriptor, "r", encoding="utf-8") as fh:
                descriptor = -1
                raw = yaml.safe_load(fh)
        except LedgerError:
            raise
        except (OSError, UnicodeError) as exc:
            raise LedgerError(
                f"Failed to read recovery ledger {self.ledger_file}: {exc}"
            ) from exc
        except yaml.YAMLError as exc:
            raise LedgerError(f"Failed to parse recovery ledger YAML: {exc}") from exc
        finally:
            if descriptor != -1:
                os.close(descriptor)

        return _parse_ledger(raw)

    def save(self, ledger: RecoveryLedger) -> None:
        """Serialise *ledger* atomically to the recovery-ledger file.

        Uses the project YAML convention (``default_flow_style=False``,
        ``sort_keys=False``) and writes via ``.quickscale/apply-recovery.tmp``
        then POSIX atomic replace.

        Args:
            ledger: The :class:`RecoveryLedger` to persist.

        Raises:
            LedgerError: If the file cannot be written.
        """
        try:
            self._state_dir.mkdir(parents=True, exist_ok=True)
            data = ledger.to_dict()
            try:
                with open(self._tmp_file, "w") as fh:
                    yaml.dump(data, fh, default_flow_style=False, sort_keys=False)
                self._tmp_file.replace(self.ledger_file)
            except Exception:
                if self._tmp_file.exists():
                    self._tmp_file.unlink()
                raise
        except LedgerError:
            raise
        except Exception as exc:
            raise LedgerError(f"Failed to save recovery ledger: {exc}") from exc


# ---------------------------------------------------------------------------
# Internal parsing helpers
# ---------------------------------------------------------------------------


def _parse_railway_deploy_marker(raw: dict[str, Any]) -> tuple[str | None, int]:
    """Parse the optional step-14 Railway submission marker and its format.

    Absent fields mean a pre-tracking ledger: no timestamp and format 0.
    """
    submitted_at = raw.get("railway_deploy_submitted_at")
    if submitted_at is not None and (
        not isinstance(submitted_at, str) or not submitted_at
    ):
        raise LedgerError("Invalid railway_deploy_submitted_at marker")
    tracking_format = raw.get("railway_deploy_tracking_format", 0)
    if (
        isinstance(tracking_format, bool)
        or not isinstance(tracking_format, int)
        or tracking_format < 0
    ):
        raise LedgerError("Invalid railway_deploy_tracking_format marker")
    return submitted_at, tracking_format


def _parse_intent_section(raw: dict[str, Any]) -> ApplyIntentRecord | None:
    """Parse the optional apply-intent section, refusing unsupported formats."""
    if "intent" not in raw:
        return None
    try:
        return ApplyIntentRecord.from_dict(raw["intent"])
    except ApplyIntentError as exc:
        raise LedgerError(f"Invalid apply intent section: {exc}") from exc


def _validate_docker_namespace_agreement(
    docker_namespace: str | None,
    evidence: dict[str, Any] | None,
) -> None:
    """Refuse a namespace that disagrees with current Docker evidence."""
    if (
        docker_namespace is not None
        and isinstance(evidence, dict)
        and evidence.get("version") == DOCKER_EVIDENCE_VERSION
    ):
        recorded_project = evidence.get("compose", {}).get("project")
        if recorded_project != docker_namespace:
            raise LedgerError(
                "docker_namespace disagrees with the recorded Docker evidence"
            )


def _parse_ledger(raw: Any) -> RecoveryLedger:
    """Parse raw ``yaml.safe_load`` output into a :class:`RecoveryLedger`.

    ``git_index_checkpoint`` is **required** — present ledgers that omit the
    field raise :class:`LedgerError`.  Older ledgers that still carry an
    applied-state section load with that section ignored; ``state.yml`` is the
    only source of applied state.  An ``intent`` section is optional but, when
    present, must be a supported :class:`ApplyIntentRecord`; a newer format is
    refused so an incompatible reader never ignores identity it cannot check.

    Raises:
        LedgerError: On any structural or consistency violation.
    """
    if not isinstance(raw, dict):
        raise LedgerError(
            f"Recovery ledger must be a YAML mapping, got {type(raw).__name__}"
        )

    # --- Optional step_progress section ----------------------------------
    step_progress: dict[str, StepProgress] | None = None
    raw_sp = raw.get("step_progress")
    if raw_sp is not None:
        step_progress = _parse_step_progress(raw_sp)

    # --- Optional resume_checkpoint section (AF5, absent in AF6-era) ----
    resume_checkpoint: ResumeCheckpoint | None = None
    raw_rc = raw.get("resume_checkpoint")
    if raw_rc is not None:
        resume_checkpoint = _parse_resume_checkpoint(raw_rc)

    # --- Optional apply-intent identity (absent in older ledgers) ---
    intent = _parse_intent_section(raw)

    # --- Required git_index_checkpoint field ----------------------------
    raw_gic = raw.get("git_index_checkpoint")
    if not isinstance(raw_gic, str) or not raw_gic:
        raise LedgerError(
            f"'git_index_checkpoint' is required and must be a non-empty string, "
            f"got {raw_gic!r}"
        )

    first_provision = raw.get("first_provision")
    if first_provision is not None and not isinstance(first_provision, bool):
        raise LedgerError("Invalid first_provision marker")

    startup_attempted = raw.get("docker_startup_attempted", False)
    if not isinstance(startup_attempted, bool):
        raise LedgerError("Invalid docker_startup_attempted marker")

    evidence = raw.get("docker_evidence")
    if evidence is not None:
        evidence = validate_docker_evidence(evidence)

    docker_namespace = raw.get("docker_namespace")
    if docker_namespace is not None and (
        not isinstance(docker_namespace, str) or not docker_namespace
    ):
        raise LedgerError("Invalid docker_namespace marker")

    operation_token = raw.get("operation_token")
    if operation_token is not None and (
        not isinstance(operation_token, str) or not operation_token
    ):
        raise LedgerError("Invalid operation_token marker")

    confirm_contract_adoption = raw.get("confirm_contract_adoption")
    if confirm_contract_adoption is not None and not isinstance(
        confirm_contract_adoption, bool
    ):
        raise LedgerError("Invalid confirm_contract_adoption marker")

    acknowledge_contract_vintage = raw.get("acknowledge_contract_vintage")
    if acknowledge_contract_vintage is not None and not isinstance(
        acknowledge_contract_vintage, bool
    ):
        raise LedgerError("Invalid acknowledge_contract_vintage marker")

    railway_deploy_submitted_at, tracking_format = _parse_railway_deploy_marker(raw)
    _validate_docker_namespace_agreement(docker_namespace, evidence)

    return RecoveryLedger(
        resume_checkpoint=resume_checkpoint,
        step_progress=step_progress,
        intent=intent,
        first_provision=first_provision,
        docker_startup_attempted=startup_attempted,
        docker_evidence=evidence,
        docker_namespace=docker_namespace,
        railway_deploy_submitted_at=railway_deploy_submitted_at,
        railway_deploy_tracking_format=tracking_format,
        operation_token=operation_token,
        confirm_contract_adoption=confirm_contract_adoption,
        acknowledge_contract_vintage=acknowledge_contract_vintage,
        git_index_checkpoint=raw_gic,
    )


def _parse_step_progress(raw_sp: Any) -> dict[str, StepProgress]:
    """Parse and validate the ``step_progress`` section.

    Accepts either a list of step-progress entry dicts or a dict keyed by
    step_id (both formats round-trip correctly via :meth:`RecoveryLedger.to_dict`
    which serialises as a list).

    Raises:
        LedgerError: If the section format is unrecognised, any entry is
            malformed, or any step_id is not in the
            :data:`~quickscale_core.apply.step.APPLY_STEPS` registry.
    """
    result: dict[str, StepProgress] = {}

    if isinstance(raw_sp, list):
        for entry in raw_sp:
            sp = StepProgress.from_dict(entry)
            result[sp.step_id] = sp
    elif isinstance(raw_sp, dict):
        # Tolerate dict-keyed form (step_id -> {status, detail}) for
        # hand-authored ledger files.
        for step_id, entry_data in raw_sp.items():
            if not isinstance(entry_data, dict):
                raise LedgerError(
                    f"step_progress[{step_id!r}] must be a mapping, "
                    f"got {type(entry_data).__name__}"
                )
            merged = {"step_id": step_id, **entry_data}
            sp = StepProgress.from_dict(merged)
            result[sp.step_id] = sp
    else:
        raise LedgerError(
            f"'step_progress' must be a list or mapping, got {type(raw_sp).__name__}"
        )

    return result


# ---------------------------------------------------------------------------
# Resume-checkpoint parser
# ---------------------------------------------------------------------------


def _parse_resume_checkpoint(raw_rc: Any) -> ResumeCheckpoint:
    """Parse and validate the ``resume_checkpoint`` section.

    Raises:
        LedgerError: If the section is not a mapping, required fields are
            missing, or referenced step ids are not in the
            :data:`~quickscale_core.apply.step.APPLY_STEPS` registry.
    """
    if not isinstance(raw_rc, dict):
        raise LedgerError(
            f"'resume_checkpoint' must be a mapping, got {type(raw_rc).__name__}"
        )
    return ResumeCheckpoint.from_dict(raw_rc)


__all__ = [
    "DOCKER_EVIDENCE_VERSION",
    "validate_docker_evidence",
    "LedgerError",
    "LedgerManager",
    "RecoveryLedger",
    "ResumeCheckpoint",
    "StepProgress",
]
