"""Canonical apply-intent identity for the recovery ledger.

The recovery ledger records *where* an interrupted apply stopped.  It also
has to record *what was being applied*: the desired inputs and execution
choices whose completed steps a resume may reuse.  This module owns that
identity.

Design invariants
-----------------
* **Canonical and deterministic.**  Desired inputs and execution choices are
  reduced to a canonical JSON payload (object keys sorted, no insignificant
  whitespace) and hashed with SHA-256.  Semantically equivalent desired state
  — reordered YAML keys, flow versus block style, an omitted versus empty
  module mapping, an omitted option versus its explicit declared default —
  produces one digest.  Each module's installed manifest version is part of
  the payload, so a changed default contract is an explicit identity change.
* **Nonsecret.**  The payload is built only from the allowlisted fields the
  apply workflow reads.  ``quickscale.yml`` carries environment-variable
  *names*, never credential values, and this module never reads the process
  environment.  Credentials are therefore outside the digest by construction.
* **Distinct from applied state.**  Intent is recovery metadata, not a second
  applied-state owner.  It is persisted only in ``apply-recovery.yml`` and
  removed with that ledger on completion; ``state.yml`` never carries it.
  The per-operation token minted beside it (see ``RecoveryLedger``) is a
  separate durable witness: embed checkpoints record it in Git history,
  where it stays after the ledger is cleaned up, while the intent digest
  itself never leaves the transient ledger.
* **Format-versioned.**  A reader refuses an intent written by a newer format
  instead of silently ignoring identity it cannot check.

No imports from ``quickscale_cli`` are permitted here; this module is pure
``quickscale_core`` domain code.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Final

if TYPE_CHECKING:
    from quickscale_core.manifest.schema import ModuleManifest
    from quickscale_core.schema.config_schema import QuickScaleConfig

#: Version of the canonical payload and digest contract.  Bump it when the
#: payload shape or canonicalization changes; an older reader then refuses the
#: record instead of comparing digests computed over different inputs.
INTENT_FORMAT_VERSION: Final[int] = 1

#: Domain separator so an apply-intent digest cannot be confused with an
#: unrelated SHA-256 over the same canonical JSON.
_DIGEST_DOMAIN: Final[bytes] = b"quickscale.apply-intent\0"

_DIGEST_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
_INTENT_FIELDS: Final[frozenset[str]] = frozenset({"format", "digest"})


class ApplyIntentError(ValueError):
    """Raised when an apply-intent value is malformed or unsupported."""


class IntentMatch(StrEnum):
    """How a ledger's recorded intent relates to the current invocation."""

    SAME = "same"
    MISMATCHED = "mismatched"
    LEGACY = "legacy"


@dataclass(frozen=True)
class ApplyIntentRecord:
    """Persisted intent identity carried by the recovery ledger.

    Attributes:
        digest: Lowercase hexadecimal SHA-256 of the canonical intent payload.
        format_version: Version of the canonicalization contract that produced
            *digest*.  Only :data:`INTENT_FORMAT_VERSION` is readable.
    """

    digest: str
    format_version: int = INTENT_FORMAT_VERSION

    def __post_init__(self) -> None:
        if isinstance(self.format_version, bool) or not isinstance(
            self.format_version, int
        ):
            raise ApplyIntentError(
                f"apply intent 'format' must be an integer, got {self.format_version!r}"
            )
        if self.format_version > INTENT_FORMAT_VERSION:
            raise ApplyIntentError(
                f"apply intent format {self.format_version} was written by a newer "
                f"QuickScale; this version reads format {INTENT_FORMAT_VERSION}. "
                "Upgrade QuickScale before resuming."
            )
        if self.format_version != INTENT_FORMAT_VERSION:
            raise ApplyIntentError(
                f"unsupported apply intent format {self.format_version}; this "
                f"QuickScale reads format {INTENT_FORMAT_VERSION}"
            )
        if not isinstance(self.digest, str) or not _DIGEST_PATTERN.fullmatch(
            self.digest
        ):
            raise ApplyIntentError(
                "apply intent 'digest' must be 64 lowercase hexadecimal characters, "
                f"got {self.digest!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the ledger's ``intent`` mapping."""
        return {"format": self.format_version, "digest": self.digest}

    @classmethod
    def from_dict(cls, data: Any) -> ApplyIntentRecord:
        """Build a record from a raw ledger mapping.

        Raises:
            ApplyIntentError: If the mapping is malformed, carries an unknown
                field, or was written by an unsupported format.
        """
        if not isinstance(data, dict):
            raise ApplyIntentError(
                f"apply intent must be a mapping, got {type(data).__name__}"
            )

        unknown = set(data) - _INTENT_FIELDS
        if unknown:
            raise ApplyIntentError(
                f"apply intent has unknown field(s): {sorted(unknown)}"
            )
        if "format" not in data:
            raise ApplyIntentError("apply intent is missing required field 'format'")
        if "digest" not in data:
            raise ApplyIntentError("apply intent is missing required field 'digest'")

        return cls(digest=data["digest"], format_version=data["format"])


@dataclass(frozen=True)
class ApplyIntent:
    """Canonical identity of one apply invocation's desired state.

    Construction fixes the identity: ``digest`` and ``canonical_json`` are
    computed once from the supplied mappings.  A caller that later mutates a
    mapping it passed in does not change this value's digest.

    Attributes:
        desired_inputs: The desired-state fields that affect generated output.
        execution_choices: The invocation choices that change which effects a
            step performs.
        digest: Lowercase hexadecimal SHA-256 of the canonical payload.
    """

    desired_inputs: Mapping[str, Any]
    execution_choices: Mapping[str, Any]
    digest: str = field(init=False, repr=False)
    _canonical_json: str = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.desired_inputs, Mapping):
            raise ApplyIntentError(
                "desired_inputs must be a mapping, got "
                f"{type(self.desired_inputs).__name__}"
            )
        if not isinstance(self.execution_choices, Mapping):
            raise ApplyIntentError(
                "execution_choices must be a mapping, got "
                f"{type(self.execution_choices).__name__}"
            )
        canonical = _canonical_intent_json(
            desired_inputs=self.desired_inputs,
            execution_choices=self.execution_choices,
        )
        object.__setattr__(self, "_canonical_json", canonical)
        object.__setattr__(
            self,
            "digest",
            hashlib.sha256(_DIGEST_DOMAIN + canonical.encode("utf-8")).hexdigest(),
        )

    @property
    def canonical_json(self) -> str:
        """Return the canonical JSON payload the digest covers."""
        return self._canonical_json

    @property
    def format_version(self) -> int:
        """Return the canonicalization format version."""
        return INTENT_FORMAT_VERSION

    def to_payload(self) -> dict[str, Any]:
        """Return a fresh copy of the canonical payload."""
        payload: dict[str, Any] = json.loads(self._canonical_json)
        return payload

    def to_record(self) -> ApplyIntentRecord:
        """Return the ledger-persistable identity for this intent."""
        return ApplyIntentRecord(digest=self.digest)


def build_apply_intent(
    config: QuickScaleConfig,
    *,
    manifests: Mapping[str, ModuleManifest] | None = None,
    modules_enabled: bool = True,
    docker_enabled: bool = True,
    split_refs: Mapping[str, str] | None = None,
    deploy_requested: bool = False,
    deploy_target: tuple[str, str, str] | None = None,
) -> ApplyIntent:
    """Build the canonical intent for an apply invocation.

    The payload copies the desired fields the 16-step workflow reads: project
    identity, the module set with each installed manifest's version and fully
    resolved option values, and the ``docker.start``/``docker.build``
    switches.  Resolution goes through the authoritative manifest resolver, so
    an omitted option and its explicit declared default are one intent; the
    manifest version binds that default contract, so a module update changes
    the identity even when ``quickscale.yml`` did not.
    ``docker.create_superuser`` is excluded because apply never reads it.

    Execution choices cover the invocation flags that change effects:
    ``--no-modules`` (*modules_enabled*), ``--no-docker`` (*docker_enabled*),
    the resolved ``--split-ref`` mapping (*split_refs*), and whether the
    project asked for a Railway deploy (the live provider link state at the
    output path confirmed a link).  Output-only
    flags such as ``--verbose-docker`` are excluded, as are preflight flags
    that do not change step work.

    Args:
        config: The validated desired-state configuration.
        manifests: Already-loaded module manifests, when the caller has them.
            A missing entry is loaded through the source-then-bundled
            resolution contract.
        modules_enabled: ``False`` when the invocation disables module
            embedding (``--no-modules``).
        docker_enabled: ``False`` when the invocation disables Docker
            handling (``--no-docker``).
        split_refs: Resolved per-module embed references.
        deploy_requested: Whether a Railway deployment is requested.
        deploy_target: The proved ``(project_id, environment_id,
            service_id)`` a requested deploy is bound to, or ``None`` when
            no deploy is requested or no target was proved.  A proved
            target is part of the identity: relinking the project to a
            different project, environment or service is a changed intent,
            so a resumed run refuses instead of deploying to the new target
            under the old approval.

    Raises:
        ApplyIntentError: If an argument is not representable in the canonical
            payload, or a supplied manifest names a different module.
        ManifestError: If a module's manifest cannot be loaded.
    """
    for name, value in (
        ("modules_enabled", modules_enabled),
        ("docker_enabled", docker_enabled),
        ("deploy_requested", deploy_requested),
    ):
        if not isinstance(value, bool):
            raise ApplyIntentError(f"{name} must be a boolean, got {value!r}")

    if deploy_target is not None and (
        not isinstance(deploy_target, tuple)
        or len(deploy_target) != 3
        or not all(isinstance(part, str) and part for part in deploy_target)
    ):
        raise ApplyIntentError(
            "deploy_target must be a (project_id, environment_id, service_id) "
            f"tuple of non-empty strings, got {deploy_target!r}"
        )

    refs: dict[str, str] = {}
    for module_name, ref in dict(split_refs or {}).items():
        if not isinstance(module_name, str) or not isinstance(ref, str):
            raise ApplyIntentError(
                "split_refs must map module names to string refs, got "
                f"{module_name!r}: {ref!r}"
            )
        if not module_name or not ref:
            raise ApplyIntentError(
                "split_refs entries must be non-empty strings, got "
                f"{module_name!r}: {ref!r}"
            )
        refs[module_name] = ref

    modules: dict[str, Any] = {}
    for module_name, module_config in config.modules.items():
        manifest = manifests.get(module_name) if manifests is not None else None
        if manifest is None:
            manifest = _load_module_manifest(module_name)
        if manifest.name != module_name:
            raise ApplyIntentError(
                f"manifest for module {module_name!r} identifies itself as "
                f"{manifest.name!r}"
            )
        modules[module_name] = {
            "manifest_version": manifest.version,
            "options": _resolve_module_options(manifest, module_config.options),
        }

    desired_inputs: dict[str, Any] = {
        "config_version": config.version,
        "project": {
            "slug": config.project.slug,
            "package": config.project.package,
            "theme": config.project.theme,
        },
        "modules": modules,
        "docker": {
            "start": config.docker.start,
            "build": config.docker.build,
        },
    }
    execution_choices: dict[str, Any] = {
        "modules_enabled": modules_enabled,
        "docker_enabled": docker_enabled,
        "split_refs": refs,
        "deploy_requested": deploy_requested,
    }
    if deploy_target is not None:
        deploy_project_id, deploy_environment_id, deploy_service_id = deploy_target
        execution_choices["deploy_project_id"] = deploy_project_id
        execution_choices["deploy_environment_id"] = deploy_environment_id
        execution_choices["deploy_service_id"] = deploy_service_id
    return ApplyIntent(
        desired_inputs=desired_inputs,
        execution_choices=execution_choices,
    )


def _load_module_manifest(module_name: str) -> ModuleManifest:
    """Load a module manifest through the source-then-bundled contract."""
    from quickscale_core.contracts.resolvers import load_module_manifest_with_fallback

    manifest: ModuleManifest = load_module_manifest_with_fallback(module_name)
    return manifest


def _resolve_module_options(
    manifest: ModuleManifest,
    supplied: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Resolve supplied options against the manifest's declared defaults."""
    from quickscale_core.manifest.resolver import normalize_module_option_values

    return normalize_module_option_values(manifest, supplied)


def classify_intent(
    record: ApplyIntentRecord | None,
    current: ApplyIntent,
) -> IntentMatch:
    """Classify a recorded intent against the current invocation.

    A legacy ledger has no ``intent`` section and
    has no identity to compare.  A supported record either carries the same
    digest or a different one.  An unsupported record never reaches this
    function: :meth:`ApplyIntentRecord.from_dict` refuses it at load time.
    """
    if record is None:
        return IntentMatch.LEGACY
    if record.digest == current.digest:
        return IntentMatch.SAME
    return IntentMatch.MISMATCHED


def _canonical_intent_json(
    *,
    desired_inputs: Mapping[str, Any],
    execution_choices: Mapping[str, Any],
) -> str:
    """Return the canonical JSON covered by the intent digest."""
    payload = {
        "format": INTENT_FORMAT_VERSION,
        "desired": _canonical_json_value(desired_inputs, "desired_inputs"),
        "execution": _canonical_json_value(execution_choices, "execution_choices"),
    }
    return json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def _canonical_json_value(value: Any, path: str) -> Any:
    """Return a JSON-compatible copy of *value*, refusing unsupported types.

    Only the manifest option vocabulary reaches this function: strings,
    booleans, integers, lists, and mappings with string keys.  Anything else
    would make the digest ambiguous, so it is refused rather than stringified.
    """
    if isinstance(value, Mapping):
        canonical: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ApplyIntentError(f"{path} contains a non-string key: {key!r}")
            canonical[key] = _canonical_json_value(item, f"{path}.{key}")
        return canonical
    if isinstance(value, (list, tuple)):
        return [
            _canonical_json_value(item, f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    if isinstance(value, (str, bool, int)) or value is None:
        return value
    raise ApplyIntentError(
        f"{path} contains an unsupported value type: {type(value).__name__}"
    )


__all__ = [
    "INTENT_FORMAT_VERSION",
    "ApplyIntent",
    "ApplyIntentError",
    "ApplyIntentRecord",
    "IntentMatch",
    "build_apply_intent",
    "classify_intent",
]
