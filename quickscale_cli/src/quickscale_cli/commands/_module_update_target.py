"""Target matching and transaction-output recording for a resumed update."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from quickscale_cli.commands._module_update_helpers import _MODULE_UPDATE_REMOTE
from quickscale_cli.commands._module_update_journal import _ModuleUpdateTarget

import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._module_update_seal as _module_update_seal
import quickscale_core.utils.git_errors as _git_errors


def _module_matches_target(
    project_path: Path,
    target: _ModuleUpdateTarget,
    recorded_digests: tuple[str, ...] = (),
    pre_update_head: str = "",
    remote: str = _MODULE_UPDATE_REMOTE,
) -> bool | None:
    """Return whether the module tree is the target or a recorded output.

    The target tree is read from the split commit, or from the retained subtree
    squash commit when the split object was pruned.  Ownership then requires
    the exact target tree, a whole-tree digest the transaction recorded, or a
    target with the baseline's module ``pyproject.toml`` dependency pin
    preserved.  Returns ``None`` when no target tree is readable.
    """
    target_tree = _module_update_ownership._resolve_target_tree(
        project_path, target.name, target.commit_sha
    )
    if target_tree is None:
        try:
            _module_update_seal._fetch_remote_commit(remote, target.commit_sha)
        except _git_errors.GitError:
            return None
        target_tree = _module_update_ownership._resolve_target_tree(
            project_path, target.name, target.commit_sha
        )
    if target_tree is None:
        return None
    return _module_update_ownership._module_matches_target_tree_or_recorded(
        project_path,
        f"modules/{target.name}",
        pre_update_head,
        target_tree,
        recorded_digests,
    )


def _record_update_outputs(
    project_path: Path,
    state: Any,
    targets: list[_ModuleUpdateTarget],
) -> None:
    """Record the tracking files and module trees the finalize rewrote.

    Module trees are recorded too: dependency sync rewrites a module
    ``pyproject.toml`` to a published pin, and that rewrite is the
    transaction's own output on a later resume.
    """
    _module_update_ownership._record_update_journal_outputs(
        project_path,
        [
            *_module_update_io._update_tracking_paths(state.project.package),
            *(f"modules/{target.name}" for target in targets),
        ],
    )
