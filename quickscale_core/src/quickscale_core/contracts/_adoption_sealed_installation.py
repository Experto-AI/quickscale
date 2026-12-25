"""Core-owned receipt-to-verdict sealed-installation proof.

The comparator and its pin forms live in
:mod:`quickscale_core.contracts._adoption_sealed`; this module owns
the receipt-to-verdict entry point built on it.  Callers supply Git
evidence through providers (seal entries, tree sides, install
evidence, ignored paths) and this entry point owns receipt
validation, per-side classification and the verdict, with no
core-to-CLI dependency.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from quickscale_core.contracts._adoption_sealed import compare_sealed_module_trees
from quickscale_core.manifest import parse_version_tuple


class SealedSealUnreadableError(RuntimeError):
    """The seal evidence itself could not be read by the seal provider."""


class SealedSealRejectedError(RuntimeError):
    """The seal provider proved the receipt against the seal is invalid."""


@dataclass(frozen=True)
class SealedTreeSide:
    """One installed-tree side (worktree or staged) as classified by its provider.

    ``status`` is ``present`` (``entries`` carries the module-relative
    tree map), ``absent`` (the prefix was read successfully and is not
    there), ``not_tree`` (a readable file, symlink or gitlink sits at
    the prefix instead of a tree), or ``unreadable`` (the provider
    could not read the side).  Only ``present`` carries entries.
    """

    status: str
    entries: Mapping[str, tuple[str, str]] | None = None


@dataclass(frozen=True)
class SealedInstallationProof:
    """The receipt-to-verdict result for one installed module.

    ``divergent_paths`` are project-relative and sorted; it is empty
    when the proof stayed unproven for a receipt, seal or read reason
    instead.  ``seal_unreadable`` and ``local_unreadable`` keep the
    comparator's mutually exclusive unreadable classes.
    """

    module: str
    proven: bool
    divergent_paths: tuple[str, ...] = ()
    reason: str = ""
    seal_unreadable: bool = False
    local_unreadable: bool = False


def _receipt_rejection(
    module: str,
    receipt_version: str | None,
    receipt_commit_sha: str | None,
    receipt_branch: str | None,
    canonical_branch: str,
) -> SealedInstallationProof | None:
    """Return the rejection proof for an incomplete or non-canonical receipt."""
    if not receipt_version or not receipt_commit_sha:
        return SealedInstallationProof(
            module,
            False,
            reason=(
                "the seal receipt recorded in state is incomplete "
                "(version and commit_sha are required)"
            ),
        )
    if receipt_branch is not None and receipt_branch != canonical_branch:
        return SealedInstallationProof(
            module,
            False,
            reason=(
                f"seal receipt branch {receipt_branch!r} is not the "
                f"canonical split branch {canonical_branch!r}"
            ),
        )
    return None


def _older_seal_reason(receipt_version: str, minimum_version: str | None) -> str | None:
    """Return the genuinely-older-seal reason, or ``None`` when not older."""
    if minimum_version is None:
        return None
    if parse_version_tuple(receipt_version) < parse_version_tuple(minimum_version):
        return (
            f"sealed receipt version {receipt_version} is older than "
            f"required minimum {minimum_version}"
        )
    return None


def _seal_entries_or_proof(
    module: str,
    seal_entries_provider: Callable[[], Mapping[str, tuple[str, str]]],
) -> tuple[Mapping[str, tuple[str, str]] | None, SealedInstallationProof | None]:
    """Return the seal entries, or the proof classifying the seal failure."""
    try:
        return seal_entries_provider(), None
    except SealedSealUnreadableError as error:
        return None, SealedInstallationProof(
            module, False, reason=str(error), seal_unreadable=True
        )
    except SealedSealRejectedError as error:
        return None, SealedInstallationProof(module, False, reason=str(error))
    except OSError as error:
        return None, SealedInstallationProof(
            module, False, reason=str(error), local_unreadable=True
        )


def _sides_and_ignored(
    module: str,
    worktree_side_provider: Callable[[], SealedTreeSide],
    staged_side_provider: Callable[[], SealedTreeSide],
    ignored_paths_provider: Callable[[], Iterable[str]],
) -> tuple[
    tuple[SealedTreeSide, SealedTreeSide] | None,
    tuple[str, ...],
    SealedInstallationProof | None,
]:
    """Return both tree sides and ignored paths, or the unreadable proof."""
    try:
        sides = (worktree_side_provider(), staged_side_provider())
        ignored = tuple(ignored_paths_provider())
    except OSError as error:
        return (
            None,
            (),
            SealedInstallationProof(
                module, False, reason=str(error), local_unreadable=True
            ),
        )
    if any(
        side.status not in {"present", "absent", "not_tree", "unreadable"}
        for side in sides
    ) or any(side.status == "unreadable" for side in sides):
        return (
            None,
            ignored,
            SealedInstallationProof(
                module,
                False,
                reason="the final module tree could not be read",
                local_unreadable=True,
            ),
        )
    return sides, ignored, None


def _missing_side_paths(
    prefix: str,
    seal_entries: Mapping[str, tuple[str, str]],
    side: SealedTreeSide,
) -> set[str]:
    """Return the divergent paths one absent or non-tree side contributes."""
    paths = {f"{prefix}/{path}" for path in seal_entries}
    if side.status == "not_tree":
        paths.add(prefix)
    return paths


def _judge_sides(
    *,
    module: str,
    prefix: str,
    receipt_version: str,
    seal_entries: Mapping[str, tuple[str, str]],
    sides: tuple[SealedTreeSide, SealedTreeSide],
    ignored: tuple[str, ...],
    preserved_entry: tuple[str, str] | None,
    root_wheel_paths: Mapping[str, Mapping[str, Path | tuple[Path, ...]]],
    read_blob: Callable[[str], bytes | None],
    project_path: Path,
    pyproject_path: str,
    install_prefix: str | None,
    minimum_version: str | None,
    older_reason: str | None,
) -> SealedInstallationProof:
    """Judge both sides against the seal and return the final verdict.

    An older seal stays unproven with its reason while every side's
    mismatch paths are still reported; unreadable evidence wins over
    divergence and suppresses divergent paths.
    """
    divergent: set[str] = set(ignored)
    unproven_reason = ""
    compare_minimum = None if older_reason is not None else minimum_version
    for side in sides:
        if side.status == "not_tree":
            divergent.update(_missing_side_paths(prefix, seal_entries, side))
            continue
        core_proof = compare_sealed_module_trees(
            module=module,
            receipt_version=receipt_version,
            seal_entries=seal_entries,
            installed_entries={} if side.status == "absent" else (side.entries or {}),
            read_blob=read_blob,
            project_path=project_path,
            minimum_version=compare_minimum,
            preserved_entry=preserved_entry,
            root_wheel_paths=root_wheel_paths,
            pyproject_path=pyproject_path,
            install_prefix=install_prefix,
        )
        if core_proof.local_unreadable:
            return SealedInstallationProof(
                module, False, reason=core_proof.reason, local_unreadable=True
            )
        if core_proof.proven:
            continue
        unproven_reason = core_proof.reason
        divergent.update(f"{prefix}/{path}" for path in core_proof.divergent_paths)
    if older_reason is not None:
        return SealedInstallationProof(
            module,
            False,
            divergent_paths=tuple(sorted(divergent)),
            reason=older_reason,
        )
    if divergent:
        return SealedInstallationProof(
            module,
            False,
            divergent_paths=tuple(sorted(divergent)),
            reason="the final module tree diverges from the sealed tree",
        )
    if unproven_reason:
        return SealedInstallationProof(module, False, reason=unproven_reason)
    return SealedInstallationProof(module, True)


def prove_sealed_installation(
    *,
    module: str,
    receipt_version: str | None,
    receipt_commit_sha: str | None,
    receipt_branch: str | None,
    canonical_branch: str,
    seal_entries_provider: Callable[[], Mapping[str, tuple[str, str]]],
    worktree_side_provider: Callable[[], SealedTreeSide],
    staged_side_provider: Callable[[], SealedTreeSide],
    install_evidence_provider: Callable[
        [],
        tuple[
            tuple[str, str] | None, Mapping[str, Mapping[str, Path | tuple[Path, ...]]]
        ],
    ],
    ignored_paths_provider: Callable[[], Iterable[str]],
    read_blob: Callable[[str], bytes | None],
    project_path: Path,
    pyproject_path: str = "pyproject.toml",
    install_prefix: str | None = None,
    minimum_version: str | None = None,
) -> SealedInstallationProof:
    """Prove an installed module from its receipt alone, journal-free.

    This is the core-owned receipt-to-verdict entry point: the CLI
    adapter and any core reader supply the Git evidence through the
    providers (seal entries, the worktree and staged tree sides, the
    install-commit preserved entry with root-wheel evidence, and
    ignored paths), and this function owns receipt validation, the
    per-side classification precedence, and the verdict.  Providers
    raise ``OSError`` for local read failures, which stay
    ``local_unreadable``; the seal provider raises
    ``SealedSealUnreadableError`` or ``SealedSealRejectedError`` for
    seal-side outcomes.  A readable absent or non-tree side is
    divergence naming every seal path (plus the prefix itself for a
    non-tree side) alongside the other side's own mismatches and the
    ignored paths; an unreadable side is ``local_unreadable`` and
    suppresses divergent paths.  Nothing here writes: provider side
    effects, if any, are the caller's isolation responsibility.
    """
    prefix = f"modules/{module}"
    rejection = _receipt_rejection(
        module, receipt_version, receipt_commit_sha, receipt_branch, canonical_branch
    )
    if rejection is not None:
        return rejection
    seal_entries, seal_proof = _seal_entries_or_proof(module, seal_entries_provider)
    if seal_proof is not None or seal_entries is None:
        return seal_proof or SealedInstallationProof(
            module,
            False,
            reason="the sealed tree could not be read",
            seal_unreadable=True,
        )
    sides, ignored, sides_proof = _sides_and_ignored(
        module, worktree_side_provider, staged_side_provider, ignored_paths_provider
    )
    if sides_proof is not None or sides is None:
        return sides_proof or SealedInstallationProof(
            module,
            False,
            reason="the final module tree could not be read",
            local_unreadable=True,
        )
    older_reason = _older_seal_reason(str(receipt_version), minimum_version)
    if not any(side.status == "present" for side in sides):
        divergent = set(ignored)
        for side in sides:
            divergent.update(_missing_side_paths(prefix, seal_entries, side))
        reason = older_reason or (
            "the installed module tree is missing from the project"
            if any(side.status == "absent" for side in sides)
            else "the final module tree diverges from the sealed tree"
        )
        return SealedInstallationProof(
            module,
            False,
            divergent_paths=tuple(sorted(divergent)),
            reason=reason,
        )
    try:
        preserved_entry, root_wheel_paths = install_evidence_provider()
    except OSError as error:
        return SealedInstallationProof(
            module, False, reason=str(error), local_unreadable=True
        )
    return _judge_sides(
        module=module,
        prefix=prefix,
        receipt_version=str(receipt_version),
        seal_entries=seal_entries,
        sides=sides,
        ignored=ignored,
        preserved_entry=preserved_entry,
        root_wheel_paths=root_wheel_paths,
        read_blob=read_blob,
        project_path=project_path,
        pyproject_path=pyproject_path,
        install_prefix=install_prefix,
        minimum_version=minimum_version,
        older_reason=older_reason,
    )
