#!/usr/bin/env python3
"""
Private sibling: pure replay-command derivations for the failure recorder.

``record_failures`` re-exports these helpers and keeps the single
``RECORD_PATH`` owner its callers monkeypatch; these functions take records
as data and touch no filesystem state.
"""

from __future__ import annotations


def _is_named_collection_error(
    kind: str, name: str | None, ids: list[str], failed: set[str]
) -> bool:
    """Detect a failed module whose cache holds only a collection-error id."""
    return kind == "module" and name in failed and any("::" not in node_id for node_id in ids)


def _parse_keep(value: str) -> dict[str, set[str]]:
    """Parse ``stage:selector`` tokens into a stage-to-selectors mapping."""
    keep: dict[str, set[str]] = {}
    for token in value.split(","):
        token = token.strip()
        if not token:
            continue
        stage, _, selector = token.partition(":")
        if stage and selector:
            keep.setdefault(stage, set()).add(selector)
    return keep


def _record_commands(record: dict) -> list[str]:
    """Return one record's rerun commands, including a mandatory stage fallback."""
    commands = [str(entry["repro"]) for entry in record.get("entries", []) if entry.get("repro")]
    if not record.get("entries") or record.get("always_fallback"):
        fallback = str(record.get("fallback_repro") or "make ci")
        if fallback not in commands:
            commands.append(fallback)
    return commands


def _stage_map_lines(records: list[dict]) -> list[str]:
    """
    Return ``selectors<TAB>command`` lines for a stage-aware retry.

    A selector is ``stage:entry:<index>`` for one focused command or
    ``stage:fallback`` for a stage-level rerun.  An identical command from
    several records shares one line and one execution; all of its originating
    selectors travel with it, so a failure is recorded against each.  A retry
    suppresses every replay command's own recording, so the retry recipe's
    outer reconciliation owns the saved record and no child can overwrite a
    sibling entry or another stage.
    """
    grouped: dict[str, list[str]] = {}
    order: list[str] = []
    for record in records:
        stage = str(record.get("stage", "unknown"))
        entries = record.get("entries", [])
        commands = [str(entry["repro"]) for entry in entries if entry.get("repro")]
        selectors = [
            f"{stage}:entry:{index}" for index, entry in enumerate(entries) if entry.get("repro")
        ]
        if not entries or record.get("always_fallback"):
            commands.append(str(record.get("fallback_repro") or "make ci"))
            selectors.append(f"{stage}:fallback")
        for selector, command in zip(selectors, commands, strict=True):
            if command not in grouped:
                grouped[command] = []
                order.append(command)
            grouped[command].append(selector)
    return [f"{','.join(grouped[command])}\t{command}" for command in order]
