"""Core-owned sealed-installation proof entry point and comparator rules."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from quickscale_core.contracts._adoption_sealed import (
    compare_sealed_module_trees,
    toml_literal,
)
from quickscale_core.contracts._adoption_sealed_installation import (
    SealedInstallationProof,
    SealedSealUnreadableError,
    SealedTreeSide,
    prove_sealed_installation,
)

_MODULE = "forms"
_COMMIT = "c" * 40
_BRANCH = "splits/forms-module"
_SEAL_PYPROJECT = (
    '[tool.poetry.dependencies]\nquickscale-core = {path = "../../quickscale_core"}\n'
)
_INSTALLED_PYPROJECT = (
    '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
)
_SERVICES = b"def value():\n    return 1\n"
_SEAL_ENTRIES = {
    "pyproject.toml": ("100644", "seal-pyproject"),
    "services.py": ("100644", "seal-services"),
}
_INSTALLED_ENTRIES = {
    "pyproject.toml": ("100644", "installed-pyproject"),
    "services.py": ("100644", "installed-services"),
}
_BLOBS: dict[str, bytes] = {
    "seal-pyproject": _SEAL_PYPROJECT.encode(),
    "installed-pyproject": _INSTALLED_PYPROJECT.encode(),
    "seal-services": _SERVICES,
    "installed-services": _SERVICES,
}


def _prove(
    tmp_path: Path,
    *,
    worktree: SealedTreeSide | None = None,
    staged: SealedTreeSide | None = None,
    ignored: tuple[str, ...] = (),
    seal_provider: Callable[[], Mapping[str, tuple[str, str]]] | None = None,
    receipt_version: str | None = "0.91.0",
    receipt_branch: str | None = _BRANCH,
    root_wheel_paths: Mapping[str, Mapping[str, Path]] | None = None,
    blobs: Mapping[str, bytes] | None = None,
    minimum_version: str | None = None,
) -> SealedInstallationProof:
    """Run the core entry point with fake Git-evidence providers."""
    available = _BLOBS if blobs is None else blobs
    return prove_sealed_installation(
        module=_MODULE,
        receipt_version=receipt_version,
        receipt_commit_sha=_COMMIT,
        receipt_branch=receipt_branch,
        canonical_branch=_BRANCH,
        seal_entries_provider=seal_provider or (lambda: dict(_SEAL_ENTRIES)),
        worktree_side_provider=lambda: (
            worktree or SealedTreeSide("present", dict(_INSTALLED_ENTRIES))
        ),
        staged_side_provider=lambda: (
            staged or SealedTreeSide("present", dict(_INSTALLED_ENTRIES))
        ),
        install_evidence_provider=lambda: (None, root_wheel_paths or {}),
        ignored_paths_provider=lambda: ignored,
        read_blob=available.get,
        project_path=tmp_path,
        minimum_version=minimum_version,
    )


def test_core_proof_proves_matching_trees(tmp_path: Path) -> None:
    """Both present sides equal to the seal prove with no divergent paths."""
    proof = _prove(tmp_path)

    assert proof.proven
    assert proof.divergent_paths == ()


def test_core_proof_absent_both_sides_names_seal_and_ignored(
    tmp_path: Path,
) -> None:
    """Readable absence on both sides names every seal path plus ignored files."""
    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("absent"),
        staged=SealedTreeSide("absent"),
        ignored=("modules/forms/.env",),
    )

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms/.env",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )
    assert "missing" in proof.reason


def test_core_proof_unreadable_side_wins_over_absent(tmp_path: Path) -> None:
    """An unreadable side suppresses divergence from the absent side."""
    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("absent"),
        staged=SealedTreeSide("unreadable"),
    )

    assert not proof.proven
    assert proof.local_unreadable
    assert proof.divergent_paths == ()


def test_core_proof_not_tree_side_names_prefix_and_seal(tmp_path: Path) -> None:
    """A readable file at the prefix diverges naming the prefix and seal paths."""
    proof = _prove(tmp_path, worktree=SealedTreeSide("not_tree"))

    assert not proof.proven
    assert not proof.local_unreadable
    assert proof.divergent_paths == (
        "modules/forms",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def test_core_proof_rejects_incomplete_and_wrong_branch_receipts(
    tmp_path: Path,
) -> None:
    """Receipt validation is core's: incomplete and non-canonical stay unproven."""
    incomplete = _prove(tmp_path, receipt_version=None)
    wrong_branch = _prove(tmp_path, receipt_branch="splits/other-module")

    assert not incomplete.proven
    assert "incomplete" in incomplete.reason
    assert not wrong_branch.proven
    assert "canonical" in wrong_branch.reason


def test_core_proof_classifies_seal_read_failure(tmp_path: Path) -> None:
    """A seal provider read failure is seal-unreadable, never divergence."""

    def _fail() -> Mapping[str, tuple[str, str]]:
        raise SealedSealUnreadableError("sealed tag could not be read")

    proof = _prove(tmp_path, seal_provider=_fail)

    assert not proof.proven
    assert proof.seal_unreadable
    assert not proof.local_unreadable
    assert proof.divergent_paths == ()


def test_core_proof_accepts_crlf_text_without_git_attributes(
    tmp_path: Path,
) -> None:
    """CRLF text blobs compare equal to LF seal blobs by normalized content."""
    crlf_entries = dict(_INSTALLED_ENTRIES)
    crlf_entries["services.py"] = ("100644", "installed-services-crlf")
    blobs = dict(_BLOBS)
    blobs["installed-services-crlf"] = _SERVICES.replace(b"\n", b"\r\n")

    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("present", crlf_entries),
        staged=SealedTreeSide("present", crlf_entries),
        blobs=blobs,
    )

    assert proof.proven


def test_core_proof_rejects_binary_line_ending_difference(
    tmp_path: Path,
) -> None:
    """Binary blobs never compare equal under line-ending normalization."""
    entries = dict(_INSTALLED_ENTRIES)
    entries["services.py"] = ("100644", "installed-binary")
    blobs = dict(_BLOBS)
    blobs["seal-services"] = b"\x00line\r\n"
    blobs["installed-binary"] = b"\x00line\n"

    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("present", entries),
        staged=SealedTreeSide("present", entries),
        blobs=blobs,
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/services.py",)


def test_core_comparator_writer_terminator_on_missing_seal_newline(
    tmp_path: Path,
) -> None:
    """A seal ending at the pin line without LF accepts the writer's LF form.

    The writer always terminates its rewritten file, so the canonical
    substitution ends with a newline even when the seal's last line
    has none; the genuine writer output then proves.
    """
    seal_text = (
        '[tool.poetry.dependencies]\nquickscale-core = {path = "../../quickscale_core"}'
    )
    installed_text = (
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
    )
    blobs = {
        "seal-pyproject": seal_text.encode(),
        "installed-pyproject": installed_text.encode(),
    }
    proof = compare_sealed_module_trees(
        module="forms",
        receipt_version="0.91.0",
        seal_entries={"pyproject.toml": ("100644", "seal-pyproject")},
        installed_entries={"pyproject.toml": ("100644", "installed-pyproject")},
        read_blob=blobs.get,
        project_path=tmp_path,
    )

    assert proof.proven


def test_core_comparator_writer_output_after_trailing_comment(
    tmp_path: Path,
) -> None:
    """Writer output proves when the seal ends in a comment without LF.

    The seal's last line is a comment after the pin line with no
    final newline; the real writer adds the newline, and the
    reconstruction (join plus final newline) accepts exactly that
    output while still rejecting an installed-only pin comment.
    """
    seal_text = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = "../../quickscale_core"}\n'
        "# seal note"
    )
    installed_text = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        "# seal note\n"
    )
    blobs = {
        "seal-pyproject": seal_text.encode(),
        "installed-pyproject": installed_text.encode(),
    }
    proof = compare_sealed_module_trees(
        module="forms",
        receipt_version="0.91.0",
        seal_entries={"pyproject.toml": ("100644", "seal-pyproject")},
        installed_entries={"pyproject.toml": ("100644", "installed-pyproject")},
        read_blob=blobs.get,
        project_path=tmp_path,
    )

    assert proof.proven


def test_core_comparator_newline_only_edit_without_pin_change_diverges(
    tmp_path: Path,
) -> None:
    """A final-newline-only edit with an unchanged pin is not writer output.

    The seal ends in a comment without a final newline and the pin
    value is unchanged; the writer's final-newline reconstruction
    applies only when a permitted pin value actually changes, so
    adding just the newline diverges by name.
    """
    seal_text = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = "../../quickscale_core"}\n'
        "# seal note"
    )
    installed_text = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = "../../quickscale_core"}\n'
        "# seal note\n"
    )
    blobs = {
        "seal-pyproject": seal_text.encode(),
        "installed-pyproject": installed_text.encode(),
    }
    proof = compare_sealed_module_trees(
        module="forms",
        receipt_version="0.91.0",
        seal_entries={"pyproject.toml": ("100644", "seal-pyproject")},
        installed_entries={"pyproject.toml": ("100644", "installed-pyproject")},
        read_blob=blobs.get,
        project_path=tmp_path,
    )

    assert not proof.proven
    assert proof.divergent_paths == ("pyproject.toml",)


def test_core_comparator_crlf_seal_writer_output_proves(tmp_path: Path) -> None:
    """A CRLF seal ending without a terminator accepts the writer's LF output.

    The real writer reads CRLF input through universal newlines and
    emits LF lines plus one final newline; with a permitted pin
    change, exactly that LF output proves against the CRLF seal.
    """
    seal_text = (
        "[tool.poetry.dependencies]\r\n"
        'quickscale-core = {path = "../../quickscale_core"}\r\n'
        "# seal note"
    )
    installed_text = (
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        "# seal note\n"
    )
    blobs = {
        "seal-pyproject": seal_text.encode(),
        "installed-pyproject": installed_text.encode(),
    }
    proof = compare_sealed_module_trees(
        module="forms",
        receipt_version="0.91.0",
        seal_entries={"pyproject.toml": ("100644", "seal-pyproject")},
        installed_entries={"pyproject.toml": ("100644", "installed-pyproject")},
        read_blob=blobs.get,
        project_path=tmp_path,
    )

    assert proof.proven


def test_core_proof_unreadable_blob_is_local_unreadable_not_divergent(
    tmp_path: Path,
) -> None:
    """A readable tree referencing an unreadable blob is local evidence trouble.

    The installed entry differs from the seal only by a CRLF-only
    change, but its blob cannot be read, so line-ending equivalence
    cannot be completed: the verdict is local-unreadable with no
    divergent paths, never a confirmed edit.
    """
    blobs = dict(_BLOBS)
    del blobs["installed-services"]

    proof = _prove(tmp_path, blobs=blobs)

    assert not proof.proven
    assert proof.local_unreadable
    assert not proof.seal_unreadable
    assert proof.divergent_paths == ()


def test_core_proof_older_seal_still_names_side_mismatches(
    tmp_path: Path,
) -> None:
    """An older receipt stays unproven while absent/extra mismatches are named.

    The worktree side is readable-absent and the staged side carries
    an extra file: the verdict carries the older-seal reason plus
    every missing seal path and the staged extra path.
    """
    staged_entries = dict(_INSTALLED_ENTRIES)
    staged_entries["extra.py"] = ("100644", "installed-services")

    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("absent"),
        staged=SealedTreeSide("present", staged_entries),
        minimum_version="0.92.0",
    )

    assert not proof.proven
    assert "older" in proof.reason
    assert proof.divergent_paths == (
        "modules/forms/extra.py",
        "modules/forms/pyproject.toml",
        "modules/forms/services.py",
    )


def _wheel_project(
    tmp_path: Path,
    *,
    wheel_name: str,
    root_wheel_name: str,
) -> tuple[Path, dict[str, dict[str, Path]], dict[str, bytes]]:
    """Build a root-reused wheel pin image for one distribution pairing."""
    wheel_dir = tmp_path / ".quickscale" / "wheels"
    wheel_dir.mkdir(parents=True)
    root_wheel = wheel_dir / root_wheel_name
    root_wheel.write_bytes(b"wheel bytes")
    candidate = tmp_path / "modules" / "forms" / wheel_name
    candidate.parent.mkdir(parents=True)
    candidate.write_bytes(b"wheel bytes")
    installed_pyproject = (
        "[tool.poetry.dependencies]\n"
        f'quickscale-core = {{path = "../../.quickscale/wheels/{wheel_name}"}}\n'
    )
    entries = dict(_INSTALLED_ENTRIES)
    entries["pyproject.toml"] = ("100644", "installed-wheel-pyproject")
    blobs = dict(_BLOBS)
    blobs["installed-wheel-pyproject"] = installed_pyproject.encode()
    wheel_value = {"path": f"../../.quickscale/wheels/{wheel_name}"}
    return (
        candidate,
        {"quickscale-core": {toml_literal(wheel_value): root_wheel.resolve()}},
        blobs,
    )


def test_core_proof_rejects_other_distribution_root_wheel(
    tmp_path: Path,
) -> None:
    """Root-wheel reuse for the wrong distribution is divergence, not a pin form."""
    _candidate, root_wheels, blobs = _wheel_project(
        tmp_path,
        wheel_name="quickscale_ui-0.91.0-py3-none-any.whl",
        root_wheel_name="quickscale_ui-0.91.0-py3-none-any.whl",
    )
    entries = dict(_INSTALLED_ENTRIES)
    entries["pyproject.toml"] = ("100644", "installed-wheel-pyproject")

    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("present", entries),
        staged=SealedTreeSide("present", entries),
        root_wheel_paths=root_wheels,
        blobs=blobs,
    )

    assert not proof.proven
    assert proof.divergent_paths == ("modules/forms/pyproject.toml",)


def test_core_proof_accepts_same_distribution_root_wheel(tmp_path: Path) -> None:
    """The root-pinned wheel of the same distribution still proves."""
    _candidate, root_wheels, blobs = _wheel_project(
        tmp_path,
        wheel_name="quickscale_core-0.90.0-py3-none-any.whl",
        root_wheel_name="quickscale_core-0.90.0-py3-none-any.whl",
    )
    entries = dict(_INSTALLED_ENTRIES)
    entries["pyproject.toml"] = ("100644", "installed-wheel-pyproject")

    proof = _prove(
        tmp_path,
        worktree=SealedTreeSide("present", entries),
        staged=SealedTreeSide("present", entries),
        root_wheel_paths=root_wheels,
        blobs=blobs,
    )

    assert proof.proven
