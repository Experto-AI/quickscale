"""
Documented commit-level range exceptions for the contract vintage gate.

A WIP checkpoint that a later reviewed commit superseded cannot be rewritten,
so the gate accepts an exact-SHA exception from the checked repository's
``scripts/project_contract_vintage_exceptions.json`` instead of forcing a
history rewrite.  An entry excludes the whole commit from the reviewed range;
it never names a rule or path, and each entry carries its reason and a durable
decision reference so the bypass stays reviewable.  ``PROJECT_VINTAGE_EXCEPTIONS``
points the loader at a control document; the ledger is read on every invocation
and a malformed, duplicated or empty entry fails the gate closed.

The facade imports this name from this defining sibling, never through the
facade (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from _vintage_git import REPO_ROOT, VintageError, _git

EXCEPTIONS_FILENAME = "project_contract_vintage_exceptions.json"
EXCEPTIONS_PATH = REPO_ROOT / "scripts" / EXCEPTIONS_FILENAME

_ENV_OVERRIDE = "PROJECT_VINTAGE_EXCEPTIONS"
_COMMIT_RE = re.compile(r"[0-9a-f]{40,64}")
_ENTRY_KEYS = frozenset({"commit", "reason", "decision_ref"})


def _exceptions_path() -> Path:
    """Return the override document when set, otherwise the repository ledger."""
    override = os.environ.get(_ENV_OVERRIDE, "").strip()
    return Path(override) if override else EXCEPTIONS_PATH


def _validate_repository_ledger(path: Path, exceptions: dict[str, dict[str, str]]) -> None:
    """
    Prove a committed exception names real, merged history where it can.

    A control document names fixtures in another repository and a shallow
    checkout cannot answer reachability, so both skip this check; the
    full-history gate validates the ledger it ships.
    """
    if not exceptions or path.resolve() != EXCEPTIONS_PATH.resolve():
        return
    if Path.cwd().resolve() != REPO_ROOT:
        return
    if _git("rev-parse", "--is-shallow-repository").strip() == "true":
        return
    for commit in exceptions:
        _git("cat-file", "-e", f"{commit}^{{commit}}")
        _git("merge-base", "--is-ancestor", commit, "HEAD")


def _load_commit_exceptions() -> dict[str, dict[str, str]]:
    """Return ``commit -> exception`` from the documented ledger, or raise."""
    path = _exceptions_path()
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise VintageError(
            f"cannot read project-contract vintage exceptions {path}: {exc}"
        ) from None
    except json.JSONDecodeError as exc:
        raise VintageError(
            f"project-contract vintage exceptions {path} is not valid JSON: {exc}"
        ) from None
    if not isinstance(document, dict) or document.get("schema_version") != 1:
        raise VintageError(
            f"project-contract vintage exceptions {path} must declare schema_version 1"
        )
    entries = document.get("exceptions")
    if not isinstance(entries, list):
        raise VintageError(
            f"project-contract vintage exceptions {path} must declare an exceptions list"
        )
    exceptions: dict[str, dict[str, str]] = {}
    for index, entry in enumerate(entries):
        label = f"exceptions[{index}]"
        if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS:
            raise VintageError(
                f"project-contract vintage {label} must declare exactly {sorted(_ENTRY_KEYS)}"
            )
        commit = entry["commit"]
        if not isinstance(commit, str) or _COMMIT_RE.fullmatch(commit) is None:
            raise VintageError(f"project-contract vintage {label}.commit must be a full commit SHA")
        for field in ("reason", "decision_ref"):
            value = entry[field]
            if not isinstance(value, str) or not value.strip():
                raise VintageError(
                    f"project-contract vintage {label}.{field} must be non-empty text"
                )
        if commit in exceptions:
            raise VintageError(f"duplicate project-contract vintage exception for {commit}")
        exceptions[commit] = {
            "reason": entry["reason"].strip(),
            "decision_ref": entry["decision_ref"].strip(),
        }
    _validate_repository_ledger(path, exceptions)
    return exceptions
