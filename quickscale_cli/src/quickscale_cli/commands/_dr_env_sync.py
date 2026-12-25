"""Environment-variable classification and sync planning for DR commands.

Implementation detail of :mod:`quickscale_cli.commands.dr_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

from typing import Any

from quickscale_cli.commands._dr_context import DisasterRecoveryContext

import quickscale_core.contracts.module_options as _module_options
import quickscale_core.dr_engine._primitives as _primitives
import quickscale_cli.commands._dr_adapter as _dr_adapter
import quickscale_cli.utils._railway_cli as _railway_cli


def _classify_env_var(name: str) -> tuple[str, str]:
    """Backward-compatible wrapper around the centralized helper.

    The classification rules live in
    :func:`quickscale_core.contracts.module_options.get_env_var_portability`
    so that the schema layer and any future caller can reuse them. This
    thin shim preserves the original private name and signature so any
    caller that still reaches into ``dr_commands._classify_env_var`` —
    including the legacy test suite — continues to receive the same
    ``(category, reason)`` tuple with the same reason strings.
    """
    return _module_options.get_env_var_portability(name)


def _classify_one_env_name(
    name: str,
    *,
    category: str,
    reason: str,
    source_live_variables: dict[str, str | None],
    target_live_variables: dict[str, str | None],
) -> tuple[str, dict[str, Any] | None]:
    """Classify one captured env name against live source/target values.

    A present key with a ``None`` value is sealed: the provider reports
    the name set but its value unreadable. Sealed is neither a readable
    string nor an absent key, on either side. Returns the outcome bucket
    (``ignored``/``candidate``/``existing``/``conflict``/``manual``/
    ``none``) and, for conflict/manual outcomes, the entry to record.
    """
    if category == "ignored":
        return "ignored", None

    source_raw = source_live_variables.get(name)
    source_sealed = name in source_live_variables and source_raw is None
    source_value = "" if source_raw is None else str(source_raw).strip()
    target_raw = target_live_variables.get(name)
    target_sealed = name in target_live_variables and target_raw is None
    target_value = "" if target_raw is None else str(target_raw).strip()
    target_has_value = target_sealed or bool(target_value)

    if category != "portable":
        return "manual", {
            "name": name,
            "reason": reason,
            "target_has_value": target_has_value,
        }

    if source_sealed:
        # Sealed on both sides proves neither equality nor a copyable
        # value: the key stays unresolved follow-up.
        return "manual", {
            "name": name,
            "reason": (
                "source value is sealed on both sides"
                if target_sealed
                else "source value is unreadable"
            ),
            "target_has_value": target_has_value,
        }
    if not source_value:
        if not target_has_value:
            # Captured by name but missing on both sides: nothing can be
            # copied, so name it as unresolved manual work instead of
            # dropping it from every list.
            return "manual", {
                "name": name,
                "reason": "source value is missing",
                "target_has_value": False,
            }
        return "none", None
    if target_sealed:
        # A sealed target value is defined there; copying over it would
        # overwrite a value this command cannot read.
        return "conflict", {
            "name": name,
            "reason": "target already defines a different value",
        }
    if not target_value:
        return "candidate", None
    if target_value == source_value:
        return "existing", None
    return "conflict", {
        "name": name,
        "reason": "target already defines a different value",
    }


def _build_env_sync_plan(
    context: DisasterRecoveryContext,
    snapshot_report: dict[str, Any],
) -> dict[str, Any]:
    payloads = snapshot_report.get("sidecar_payloads") or {}
    env_manifest = payloads.get(_primitives._ENV_VAR_MANIFEST_FILENAME)
    if not isinstance(env_manifest, dict):
        return {
            "status": "unavailable",
            "portable_candidates": [],
            "portable_conflicts": [],
            "portable_existing": [],
            "manual_requirements": [],
            "ignored_count": 0,
            "reason": "env-var sidecar payload was not requested or could not be parsed",
        }

    if str(env_manifest.get("status", "")).strip() != "ready":
        return {
            "status": "unavailable",
            "portable_candidates": [],
            "portable_conflicts": [],
            "portable_existing": [],
            "manual_requirements": [],
            "ignored_count": 0,
            "reason": str(env_manifest.get("reason", "env-var manifest is not ready")),
        }

    source_live_variables = _dr_adapter._load_source_live_variables(context)
    target_live_variables = context.target_runtime_variables
    portable_candidates: list[str] = []
    portable_existing: list[str] = []
    portable_conflicts: list[dict[str, str]] = []
    manual_requirements: list[dict[str, Any]] = []
    ignored_count = 0

    raw_names = env_manifest.get("names", [])
    source_names = [name for name in raw_names if isinstance(name, str)]
    for name in sorted(source_names):
        category, reason = _classify_env_var(name)
        outcome, entry = _classify_one_env_name(
            name,
            category=category,
            reason=reason,
            source_live_variables=source_live_variables,
            target_live_variables=target_live_variables,
        )
        if outcome == "ignored":
            ignored_count += 1
        elif outcome == "candidate":
            portable_candidates.append(name)
        elif outcome == "existing":
            portable_existing.append(name)
        elif outcome == "conflict" and entry is not None:
            portable_conflicts.append(entry)
        elif outcome == "manual" and entry is not None:
            manual_requirements.append(entry)

    status = "ready"
    if portable_conflicts or manual_requirements:
        status = "manual_required"

    return {
        "status": status,
        "portable_candidates": portable_candidates,
        "portable_existing": portable_existing,
        "portable_conflicts": portable_conflicts,
        "manual_requirements": manual_requirements,
        "ignored_count": ignored_count,
    }


def _execute_portable_env_sync(
    context: DisasterRecoveryContext,
    env_sync_plan: dict[str, Any],
) -> dict[str, Any]:
    if str(env_sync_plan.get("status", "")).strip() == "unavailable":
        return {
            "status": "failed",
            "error": str(
                env_sync_plan.get("reason", "env-var manifest is unavailable")
            ),
            "copied": [],
            "failed": [],
            "manual_requirements": [],
            "portable_conflicts": [],
        }
    source_live_variables = _dr_adapter._load_source_live_variables(context)
    variables_to_copy: dict[str, str] = {}
    for candidate_name in env_sync_plan.get("portable_candidates", []):
        candidate_value = source_live_variables.get(candidate_name)
        if isinstance(candidate_value, str) and candidate_value.strip():
            variables_to_copy[candidate_name] = candidate_value
    # Candidates whose source value vanished since planning were not
    # written; name them as failed instead of letting them disappear
    # from copied/failed accounting.
    missing_keys = sorted(
        set(env_sync_plan.get("portable_candidates", [])) - set(variables_to_copy)
    )
    if not variables_to_copy:
        if missing_keys:
            status = "partial"
        elif env_sync_plan.get("manual_requirements") or env_sync_plan.get(
            "portable_conflicts"
        ):
            status = "manual_required"
        else:
            status = "skipped"
        return {
            "status": status,
            "copied": [],
            "failed": missing_keys,
            "manual_requirements": env_sync_plan.get("manual_requirements", []),
            "portable_conflicts": env_sync_plan.get("portable_conflicts", []),
        }

    success, failed_keys = _railway_cli.set_railway_variables_batch(
        variables_to_copy,
        service=context.target_service,
        environment=context.target_railway_environment,
    )
    copied = sorted(set(variables_to_copy) - set(failed_keys))
    failed = sorted(set(failed_keys) | set(missing_keys))
    if failed or not success:
        status = "partial"
    elif env_sync_plan.get("manual_requirements") or env_sync_plan.get(
        "portable_conflicts"
    ):
        # Writes succeeded, but unresolved keys remain for the operator.
        # manual_required (not completed) keeps the surface resumable and
        # exits 0 downstream, unlike a failed write's partial.
        status = "manual_required"
    else:
        status = "completed"
    return {
        "status": status,
        "copied": copied,
        "failed": failed,
        "manual_requirements": env_sync_plan.get("manual_requirements", []),
        "portable_conflicts": env_sync_plan.get("portable_conflicts", []),
    }
