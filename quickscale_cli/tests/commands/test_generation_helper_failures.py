"""Failure-path tests for the private apply generation and cleanup helpers.

The publication boundary's happy paths already have focused coverage.  These
tests exercise the inspection, identification and removal refusals that keep a
replaced or unreadable staging entry from being mistaken for apply's own.
"""

from __future__ import annotations

import errno
import os
import stat
from pathlib import Path

import click
import pytest

import quickscale_cli.commands._generation_copy as _copy
import quickscale_cli.commands._generation_descriptor as _descriptor
import quickscale_cli.commands._generation_private as _private
import quickscale_cli.commands._generation_stale as _stale
import quickscale_cli.commands._generation_stale_cleanup as _cleanup
import quickscale_cli.commands._generation_stale_fifo as _stale_fifo
import quickscale_cli.commands._generation_tree as _tree


def _open_directory(path: Path) -> int:
    return os.open(path, os.O_RDONLY | os.O_DIRECTORY)


class _FakePrimitive:
    """A ctypes callable stand-in that accepts signature attributes."""

    argtypes: list[object] | None = None
    restype: object | None = None

    def __call__(self, *_args: object) -> int:
        return 0


# -- _generation_tree ---------------------------------------------------------


def test_remove_tree_at_skips_an_entry_that_disappeared_before_unlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unopenable entry that is already gone needs no failure report."""
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "entry").write_text("payload", encoding="utf-8")

    real_open = _tree.os.open
    real_unlink = _tree.os.unlink

    def deny_open(name: object, *args: object, **kwargs: object) -> int:
        if name == "entry":
            raise OSError(errno.EACCES, "denied")
        return real_open(name, *args, **kwargs)  # type: ignore[arg-type]

    def fail_unlink(name: object, *args: object, **kwargs: object) -> None:
        if name == "entry":
            raise FileNotFoundError(errno.ENOENT, "gone")
        real_unlink(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_tree.os, "open", deny_open)
    monkeypatch.setattr(_tree.os, "unlink", fail_unlink)
    descriptor = _open_directory(stage)
    try:
        _tree.remove_tree_at(descriptor)
    finally:
        os.close(descriptor)

    assert (stage / "entry").exists()


def test_remove_tree_at_reports_a_stage_it_cannot_prepare(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child whose mode cannot be widened is reported, not silently kept."""
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "child").mkdir()

    def deny_fchmod(_descriptor: int, _mode: int) -> None:
        raise OSError(errno.EPERM, "denied")

    monkeypatch.setattr(_tree.os, "fchmod", deny_fchmod)
    descriptor = _open_directory(stage)
    try:
        with pytest.raises(click.ClickException, match="prepare apply-owned staging"):
            _tree.remove_tree_at(descriptor)
    finally:
        os.close(descriptor)


def test_remove_tree_at_ignores_a_directory_removed_before_rmdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A child that vanished between the walk and the rmdir is complete."""
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "child").mkdir()

    real_rmdir = _tree.os.rmdir

    def fail_rmdir(name: object, *args: object, **kwargs: object) -> None:
        if name == "child":
            raise FileNotFoundError(errno.ENOENT, "gone")
        real_rmdir(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_tree.os, "rmdir", fail_rmdir)
    descriptor = _open_directory(stage)
    try:
        _tree.remove_tree_at(descriptor)
    finally:
        os.close(descriptor)

    assert (stage / "child").exists()


def test_remove_tree_at_reports_a_directory_it_cannot_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An OS refusal on the final rmdir is surfaced to the operator."""
    stage = tmp_path / "stage"
    stage.mkdir()
    (stage / "child").mkdir()

    def deny_rmdir(name: object, *args: object, **kwargs: object) -> None:
        if name == "child":
            raise OSError(errno.EPERM, "denied")
        _tree.os.rmdir(name, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_tree.os, "rmdir", deny_rmdir)
    descriptor = _open_directory(stage)
    try:
        with pytest.raises(
            click.ClickException, match="remove an apply-owned directory"
        ):
            _tree.remove_tree_at(descriptor)
    finally:
        os.close(descriptor)


# -- _generation_descriptor ---------------------------------------------------


def test_load_rename_primitives_binds_the_platform_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A host exposing renameatx_np gets its signature bound."""
    fake_libc = type(
        "FakeLibc",
        (),
        {"renameat2": _FakePrimitive(), "renameatx_np": _FakePrimitive()},
    )()
    monkeypatch.setattr(_descriptor.ctypes, "CDLL", lambda *_args, **_kwargs: fake_libc)

    renameat2, renameatx_np = _descriptor._load_rename_primitives()

    assert isinstance(renameat2, _FakePrimitive)
    assert isinstance(renameatx_np, _FakePrimitive)
    assert renameatx_np.argtypes is not None
    assert renameatx_np.restype is _descriptor.ctypes.c_int


def test_raise_rename_error_keeps_a_generic_os_error() -> None:
    """A non-existence failure raises the matching OSError, not FileExistsError."""
    with pytest.raises(OSError) as excinfo:
        _descriptor._raise_rename_error(errno.EIO, "source", "destination")

    assert excinfo.value.errno == errno.EIO


def test_rename_no_replace_at_uses_the_exclusive_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hosts with renameatx_np use RENAME_EXCL for the no-replace move."""
    calls: list[tuple[bytes, bytes, int]] = []

    def renameatx_np(
        source_fd: int,
        source: bytes,
        destination_fd: int,
        destination: bytes,
        flags: int,
    ) -> int:
        calls.append((source, destination, flags))
        return 0

    monkeypatch.setattr(_descriptor, "_RENAMEAT2", None)
    monkeypatch.setattr(_descriptor, "_RENAMEATX_NP", renameatx_np)

    _descriptor._rename_no_replace_at(1, "source", 2, "destination")

    assert calls == [(b"source", b"destination", _descriptor._RENAME_EXCL)]


def test_rename_no_replace_at_refuses_a_host_without_an_atomic_call(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Neither primitive means the move cannot be proven, so it is refused."""
    monkeypatch.setattr(_descriptor, "_RENAMEAT2", None)
    monkeypatch.setattr(_descriptor, "_RENAMEATX_NP", None)

    with pytest.raises(OSError) as excinfo:
        _descriptor._rename_no_replace_at(1, "source", 2, "destination")

    assert excinfo.value.errno == errno.ENOTSUP


def test_quarantine_name_at_retries_an_occupied_private_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A name already taken by another writer is retried, never reused."""
    attempts: list[int] = []

    def rename(
        source_fd: int, source: str, destination_fd: int, destination: str
    ) -> None:
        attempts.append(1)
        if len(attempts) == 1:
            raise FileExistsError(errno.EEXIST, "occupied")

    monkeypatch.setattr(_descriptor, "_rename_no_replace_at", rename)

    quarantine = _descriptor._quarantine_name_at(0, "stage")

    assert quarantine is not None
    assert quarantine.startswith(".qs-discard-")
    assert len(attempts) == 2


def test_quarantine_name_at_treats_absence_as_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The entry vanishing before the rename means nothing is left to keep."""
    monkeypatch.setattr(
        _descriptor,
        "_rename_no_replace_at",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.ENOENT, "gone")),
    )

    assert _descriptor._quarantine_name_at(0, "stage") is None


def test_quarantine_name_at_reports_an_unexpected_rename_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rename fault that is not absence is reported with the entry name."""
    monkeypatch.setattr(
        _descriptor,
        "_rename_no_replace_at",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EIO, "disk fault")),
    )

    with pytest.raises(click.ClickException, match="Could not quarantine"):
        _descriptor._quarantine_name_at(0, "stage")


def test_quarantine_name_at_gives_up_after_eight_occupied_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An adversarial run of occupied names stops without deleting a stage."""
    monkeypatch.setattr(
        _descriptor,
        "_rename_no_replace_at",
        lambda *_args: (_ for _ in ()).throw(FileExistsError(errno.EEXIST, "occupied")),
    )

    with pytest.raises(click.ClickException, match="no private name"):
        _descriptor._quarantine_name_at(0, "stage")


def test_proof_at_reports_an_uninspectable_shape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A shape inspection error leaves the entry unproven, not foreign."""
    stage = tmp_path / "stage"
    stage.mkdir()
    monkeypatch.setattr(
        _descriptor,
        "_shape_matches_at",
        lambda *_args: (_ for _ in ()).throw(click.ClickException("cannot inspect")),
    )
    descriptor = _open_directory(tmp_path)
    try:
        state, proof = _descriptor._proof_at(
            descriptor, "stage", "marker", "marker-name", "token"
        )
    finally:
        os.close(descriptor)

    assert state == "unproven"
    assert proof == "cannot inspect"


def test_inspection_at_distinguishes_owned_foreign_and_unproven(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each inspection result carries the retry ownership decision."""
    results = iter(
        [
            ("owned", None),
            ("foreign", None),
            ("unproven", "inspection fault"),
        ]
    )
    monkeypatch.setattr(_descriptor, "_proof_at", lambda *_args: next(results))

    owned = _descriptor._inspection_at(0, "stage", "", "marker", None, None)
    foreign = _descriptor._inspection_at(0, "stage", "", "marker", None, None)
    unproven = _descriptor._inspection_at(0, "stage", "", "marker", None, None)

    assert owned.owned is True and owned.uncertain is False
    assert foreign.owned is False and foreign.uncertain is False
    assert unproven.owned is True and unproven.uncertain is True
    assert unproven.cause == " inspection fault"


def test_state_outcome_marks_a_foreign_payload_not_owned() -> None:
    """A proved foreign stage is reported with no retry ownership."""
    outcome = _descriptor._state_outcome(Path("stage"), "foreign", "changed")

    assert outcome.removed is False
    assert outcome.owned is False
    assert outcome.retained == Path("stage")


def test_quarantine_entry_at_accepts_a_departed_entry(
    tmp_path: Path,
) -> None:
    """An entry missing before quarantine is already cleaned up."""
    descriptor = _open_directory(tmp_path)
    try:
        quarantine, outcome = _descriptor._quarantine_entry_at(
            descriptor, "missing", (0, 0), "empty", None, None
        )
    finally:
        os.close(descriptor)

    assert quarantine is None
    assert outcome is not None and outcome.removed is True


def test_quarantine_entry_at_refuses_a_replaced_entry(
    tmp_path: Path,
) -> None:
    """A non-directory at the staged name is foreign and must survive."""
    (tmp_path / "payload").write_text("operator content", encoding="utf-8")
    descriptor = _open_directory(tmp_path)
    try:
        quarantine, outcome = _descriptor._quarantine_entry_at(
            descriptor, "payload", (0, 0), "empty", None, None
        )
    finally:
        os.close(descriptor)

    assert quarantine is None
    assert outcome is not None and outcome.owned is False
    assert outcome.cause == "the staged entry changed before cleanup"
    assert (tmp_path / "payload").exists()


def test_quarantine_entry_at_puts_back_a_changed_quarantine(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A moved entry whose inode changed is returned, never removed."""
    stage = tmp_path / "stage"
    stage.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    identity = (os.lstat(stage).st_dev, os.lstat(stage).st_ino)
    monkeypatch.setattr(_descriptor, "_quarantine_name_at", lambda *_args: "other")
    descriptor = _open_directory(tmp_path)
    try:
        quarantine, outcome = _descriptor._quarantine_entry_at(
            descriptor, "stage", identity, "empty", None, None
        )
    finally:
        os.close(descriptor)

    assert quarantine is None
    assert outcome is not None and outcome.owned is False
    assert outcome.retained == Path("other")
    assert (tmp_path / "stage").exists()


# -- _generation_private ------------------------------------------------------


def test_change_directory_mode_binds_the_recorded_inode(tmp_path: Path) -> None:
    """A mode change reaches the recorded directory, never a replacement path."""
    stage = tmp_path / "stage"
    stage.mkdir(mode=0o755)
    info = os.lstat(stage)
    identity = (info.st_dev, info.st_ino)

    assert _private._change_directory_mode(stage, identity, 0o700) is True
    assert os.stat(stage).st_mode & 0o777 == 0o700
    assert (
        _private._change_directory_mode(stage, (identity[0], identity[1] + 1), 0o700)
        is False
    )
    assert (
        _private._change_directory_mode(tmp_path / "missing", identity, 0o700) is False
    )


def test_change_directory_mode_refuses_an_unappliable_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused fchmod is a failed proof, not a silent success."""
    stage = tmp_path / "stage"
    stage.mkdir()
    info = os.lstat(stage)
    identity = (info.st_dev, info.st_ino)
    monkeypatch.setattr(
        _private.os,
        "fchmod",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EPERM, "denied")),
    )

    assert _private._change_directory_mode(stage, identity, 0o700) is False


# -- _generation_copy ---------------------------------------------------------


def test_stage_copy_matches_reports_a_missing_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stage with our token but no copy payload is not ours to remove."""
    monkeypatch.setattr(_copy, "_copy_stage_token_matches", lambda *_args: True)
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(FileNotFoundError(errno.ENOENT, "gone")),
    )

    assert _copy._stage_copy_matches(tmp_path, "marker", "token", (0, 0)) is False


def test_stage_copy_matches_reports_an_uninspectable_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault surfaces instead of declaring the stage foreign."""
    monkeypatch.setattr(_copy, "_copy_stage_token_matches", lambda *_args: True)
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    with pytest.raises(
        click.ClickException, match="Could not inspect the private copy"
    ):
        _copy._stage_copy_matches(tmp_path, "marker", "token", (0, 0))


def test_failed_copy_stage_matches_accepts_an_unwritten_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A crash before the copy shape exists still owns a valid marker."""
    monkeypatch.setattr(_copy, "_copy_stage_token_matches", lambda *_args: False)
    monkeypatch.setattr(_copy, "_owned_marker", lambda _root: ("marker", "token"))

    assert _copy._failed_copy_stage_matches(tmp_path, "marker", "token", None) is True


def test_failed_copy_stage_matches_reports_a_missing_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded copy that vanished cannot be claimed on a retry."""
    monkeypatch.setattr(_copy, "_copy_stage_token_matches", lambda *_args: True)
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(FileNotFoundError(errno.ENOENT, "gone")),
    )

    assert (
        _copy._failed_copy_stage_matches(tmp_path, "marker", "token", (0, 0)) is False
    )


def test_failed_copy_stage_matches_reports_an_uninspectable_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on the failed stage is surfaced."""
    monkeypatch.setattr(_copy, "_copy_stage_token_matches", lambda *_args: True)
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    with pytest.raises(
        click.ClickException, match="Could not inspect the private copy"
    ):
        _copy._failed_copy_stage_matches(tmp_path, "marker", "token", (0, 0))


def test_report_stage_outcome_accepts_a_vanished_stage() -> None:
    """A vanished stage with nothing retained is a completed cleanup."""
    outcome = _stale._DiscardOutcome(False, None)

    assert (
        _copy._report_stage_outcome(outcome, marker_name="marker", token="token")
        is False
    )


def test_record_copy_identity_reports_an_unopenable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker that cannot be opened cannot record the copy inode."""
    monkeypatch.setattr(
        _copy.os,
        "open",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    assert _copy._record_copy_identity(tmp_path, "marker", "token", (0, 0)) is False


def test_record_copy_identity_reports_a_partial_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A short write leaves the identity unrecorded."""
    (tmp_path / "marker").write_text("", encoding="utf-8")
    writes: list[bytes] = []

    def short_write(descriptor: int, payload: bytes) -> int:
        writes.append(payload)
        return len(payload) - 1

    monkeypatch.setattr(_copy.os, "write", short_write)

    assert _copy._record_copy_identity(tmp_path, "marker", "token", (0, 0)) is False
    assert writes


def test_record_copy_identity_reports_a_refused_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused write leaves the identity unrecorded."""
    (tmp_path / "marker").write_text("", encoding="utf-8")
    monkeypatch.setattr(
        _copy.os,
        "write",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EIO, "write fault")),
    )

    assert _copy._record_copy_identity(tmp_path, "marker", "token", (0, 0)) is False


def test_record_copy_identity_reports_an_unreadable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker that cannot be re-read after writing is not trusted."""
    (tmp_path / "marker").write_text("", encoding="utf-8")
    monkeypatch.setattr(
        _copy,
        "_read_owner_marker_strict",
        lambda *_args: (_ for _ in ()).throw(click.ClickException("unreadable")),
    )

    assert _copy._record_copy_identity(tmp_path, "marker", "token", (0, 0)) is False


def test_copy_proof_persisted_reports_an_unreadable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unreadable marker leaves the copy proof unavailable."""
    monkeypatch.setattr(
        _copy,
        "_read_owner_marker_strict",
        lambda *_args: (_ for _ in ()).throw(click.ClickException("unreadable")),
    )

    assert _copy._copy_proof_persisted(tmp_path, "marker") is False


def test_copy_proof_persisted_reports_a_missing_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded inode with no payload no longer proves ownership."""
    marker = tmp_path / "marker"
    marker.write_text("token\n0:0", encoding="utf-8")
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(FileNotFoundError(errno.ENOENT, "gone")),
    )

    assert _copy._copy_proof_persisted(tmp_path, "marker") is False


def test_copy_proof_persisted_reports_an_uninspectable_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on the payload is not a persisted proof."""
    marker = tmp_path / "marker"
    marker.write_text("token\n0:0", encoding="utf-8")
    monkeypatch.setattr(
        _copy.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    assert _copy._copy_proof_persisted(tmp_path, "marker") is False


def test_add_retained_marker_keeps_the_stage_out_of_retry(tmp_path: Path) -> None:
    """An extra payload marks a stage whose marker could not be revoked."""
    result = _copy._add_retained_marker(tmp_path, ["unlink failed"])

    assert result == "unlink failed; a retained marker keeps the stage out of retry"
    assert list(tmp_path.glob(".qs-retained-*"))


def test_add_retained_marker_reports_an_unwritable_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retained marker that cannot be created is reported, not raised."""
    monkeypatch.setattr(
        _copy.os,
        "open",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    result = _copy._add_retained_marker(tmp_path, ["unlink failed"])

    assert result.startswith("unlink failed; could not add a retained marker:")


def test_release_failed_stage_leaves_a_foreign_marker_alone(tmp_path: Path) -> None:
    """A marker carrying another token belongs to another writer."""
    marker_name = ".qs-owner-0123456789ab"
    (tmp_path / marker_name).write_text("other-token", encoding="utf-8")

    assert _copy._release_failed_stage(tmp_path, marker_name, "our-token") is None
    assert (tmp_path / marker_name).read_text(encoding="utf-8") == "other-token"


def test_release_failed_stage_truncates_an_unrevokable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Unlink and rename refusals fall through to emptying the token proof."""
    marker_name = ".qs-owner-0123456789ab"
    marker = tmp_path / marker_name
    marker.write_text("our-token", encoding="utf-8")

    def deny(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.EACCES, "denied")

    monkeypatch.setattr(_copy.os, "unlink", deny)
    monkeypatch.setattr(_copy.os, "rename", deny)

    result = _copy._release_failed_stage(tmp_path, marker_name, "our-token")

    assert result is None
    assert marker.exists()
    assert "our-token" not in marker.read_text(encoding="utf-8")


def test_release_failed_stage_retains_a_stage_it_cannot_truncate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused truncation leaves an unreadable marker and a retained payload."""
    marker_name = ".qs-owner-0123456789ab"
    marker = tmp_path / marker_name
    marker.write_text("our-token", encoding="utf-8")

    def deny(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.EACCES, "denied")

    real_open = _copy.os.open

    def deny_truncation(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        if Path(path) == marker and flags & os.O_WRONLY:
            raise OSError(errno.EACCES, "denied")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_copy.os, "unlink", deny)
    monkeypatch.setattr(_copy.os, "rename", deny)
    monkeypatch.setattr(_copy.os, "open", deny_truncation)

    result = _copy._release_failed_stage(tmp_path, marker_name, "our-token")

    assert result is not None
    assert "retained marker" in result
    assert list(tmp_path.glob(".qs-retained-*"))
    assert marker.stat().st_mode & 0o777 == 0o000


# -- _generation_stale --------------------------------------------------------


def test_empty_apply_shape_treats_absence_as_not_empty(tmp_path: Path) -> None:
    """A probe that vanished is not an empty probe to remove again."""
    assert _stale._empty_apply_shape(tmp_path / "missing") is False


def test_empty_apply_shape_reports_an_unreadable_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault raises instead of declaring the stage foreign."""
    stage = tmp_path / "stage"
    stage.mkdir()
    real_iterdir = Path.iterdir

    def fail_iterdir(path: Path):
        if path == stage:
            raise OSError(errno.EACCES, "denied")
        return real_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)

    with pytest.raises(
        click.ClickException, match="Could not inspect the staged entry"
    ):
        _stale._empty_apply_shape(stage)


def test_empty_apply_shape_treats_a_departed_child_as_not_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A probe child that vanished mid-inspection keeps the probe."""
    stage = tmp_path / "stage"
    stage.mkdir()
    child = stage / "source"
    child.mkdir()
    real_iterdir = Path.iterdir

    def fail_iterdir(path: Path):
        if path == child:
            raise FileNotFoundError(errno.ENOENT, "gone")
        return real_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)

    assert _stale._empty_apply_shape(stage) is False


def test_empty_apply_shape_reports_an_unreadable_child(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on a probe child is surfaced."""
    stage = tmp_path / "stage"
    stage.mkdir()
    child = stage / "destination"
    child.mkdir()
    real_iterdir = Path.iterdir

    def fail_iterdir(path: Path):
        if path == child:
            raise OSError(errno.EACCES, "denied")
        return real_iterdir(path)

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)

    with pytest.raises(
        click.ClickException, match="Could not inspect the staged entry"
    ):
        _stale._empty_apply_shape(stage)


def test_owned_marker_reports_a_missing_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker that vanished between listing and inspection is not owned."""
    stage = tmp_path / "stage"
    stage.mkdir()
    marker = stage / ".qs-owner-0123456789ab"
    token = "A" * 22
    marker.write_text(token, encoding="utf-8")
    assert _stale._owned_marker(stage) == (marker.name, token)

    real_lstat = _stale.os.lstat
    faulted: list[Path] = []

    def fail_marker_lstat(path: object, *args: object, **kwargs: object):
        if Path(path) == marker:
            faulted.append(Path(path))
            raise FileNotFoundError(errno.ENOENT, "gone")
        return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_stale.os, "lstat", fail_marker_lstat)

    assert _stale._owned_marker(stage) is None
    assert faulted == [marker]


def test_owned_marker_reports_an_uninspectable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on the marker is raised."""
    stage = tmp_path / "stage"
    stage.mkdir()
    marker = stage / ".qs-owner-0123456789ab"
    marker.write_text("token", encoding="utf-8")
    monkeypatch.setattr(
        _stale.os,
        "lstat",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    with pytest.raises(
        click.ClickException, match="Could not inspect the ownership marker"
    ):
        _stale._owned_marker(stage)


def test_read_owner_marker_strict_reports_a_missing_marker(tmp_path: Path) -> None:
    """A marker absent before the strict read is not an error."""
    assert _stale._read_owner_marker_strict(tmp_path, "missing") is None


def test_read_owner_marker_strict_reports_an_uninspectable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An lstat fault is surfaced rather than read as an absent marker."""
    monkeypatch.setattr(
        _stale.os,
        "lstat",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    with pytest.raises(
        click.ClickException, match="Could not inspect the ownership marker"
    ):
        _stale._read_owner_marker_strict(tmp_path, "marker")


def test_read_owner_marker_strict_reports_a_marker_gone_before_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The marker vanishing between lstat and open is treated as absent."""
    marker = tmp_path / "marker"
    marker.write_text("token", encoding="utf-8")
    monkeypatch.setattr(
        _stale.os,
        "open",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            FileNotFoundError(errno.ENOENT, "gone")
        ),
    )

    assert _stale._read_owner_marker_strict(tmp_path, "marker") is None


def test_read_owner_marker_strict_reports_an_unopenable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An open fault is surfaced rather than read as an absent marker."""
    marker = tmp_path / "marker"
    marker.write_text("token", encoding="utf-8")
    monkeypatch.setattr(
        _stale.os,
        "open",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    with pytest.raises(
        click.ClickException, match="Could not open the ownership marker"
    ):
        _stale._read_owner_marker_strict(tmp_path, "marker")


def test_read_owner_marker_strict_reports_an_unreadable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A read fault is surfaced instead of producing an empty token."""
    marker = tmp_path / "marker"
    marker.write_text("token", encoding="utf-8")
    monkeypatch.setattr(
        _stale.os,
        "read",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EIO, "read fault")),
    )

    with pytest.raises(
        click.ClickException, match="Could not read the ownership marker"
    ):
        _stale._read_owner_marker_strict(tmp_path, "marker")


def test_read_owner_marker_strict_reports_an_unclosable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A close fault is surfaced so the marker read is never assumed complete."""
    marker = tmp_path / "marker"
    marker.write_text("token", encoding="utf-8")
    real_open = _stale.os.open
    real_close = _stale.os.close

    def tracked_open(*args: object, **kwargs: object) -> int:
        return real_open(*args, **kwargs)  # type: ignore[arg-type]

    def fail_close(descriptor: int) -> None:
        real_close(descriptor)
        raise OSError(errno.EIO, "close fault")

    monkeypatch.setattr(_stale.os, "open", tracked_open)
    monkeypatch.setattr(_stale.os, "close", fail_close)

    with pytest.raises(
        click.ClickException, match="Could not close the ownership marker"
    ):
        _stale._read_owner_marker_strict(tmp_path, "marker")


def test_stale_shape_still_matches_refuses_a_missing_marker_proof(
    tmp_path: Path,
) -> None:
    """A marker shape without its recorded name or token cannot be proved."""
    assert _stale._stale_shape_still_matches(tmp_path, "marker", None, "token") is False
    assert (
        _stale._stale_shape_still_matches(tmp_path, "copy_stage", "marker", None)
        is False
    )


def test_stale_shape_still_matches_treats_a_departed_empty_stage_as_clean(
    tmp_path: Path,
) -> None:
    """An empty stage that vanished is complete."""
    assert (
        _stale._stale_shape_still_matches(tmp_path / "missing", "empty", None, None)
        is True
    )


def test_stale_shape_still_matches_reports_an_unreadable_empty_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on an empty stage is surfaced."""
    stage = tmp_path / "stage"
    stage.mkdir()

    def fail_iterdir(path: Path):
        if path == stage:
            raise OSError(errno.EACCES, "denied")
        return iter(())

    monkeypatch.setattr(Path, "iterdir", fail_iterdir)

    with pytest.raises(
        click.ClickException, match="Could not inspect the staged entry"
    ):
        _stale._stale_shape_still_matches(stage, "empty", None, None)


def test_unlink_stale_fifo_reports_an_uninspectable_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An lstat fault leaves the FIFO unremoved and owned by this operation."""
    monkeypatch.setattr(
        _stale_fifo.os,
        "lstat",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    outcome = _stale_fifo._unlink_stale_fifo(tmp_path / "fifo", (0, 0))

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not inspect the prepared FIFO" in (outcome.cause or "")


def test_unlink_stale_fifo_reports_an_unremovable_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused unlink keeps the FIFO in its quarantine for manual inspection."""
    fifo = tmp_path / ".qs-fifo-0123456789abcdef"
    os.mkfifo(fifo)
    info = os.lstat(fifo)
    monkeypatch.setattr(
        _stale_fifo.os,
        "unlink",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    outcome = _stale_fifo._unlink_stale_fifo(fifo, (info.st_dev, info.st_ino))

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not remove the quarantined FIFO" in (outcome.cause or "")
    assert outcome.retained is not None
    assert stat.S_ISFIFO(os.lstat(outcome.retained / "fifo").st_mode)
    assert not fifo.exists()


def test_stale_apply_entry_treats_a_departed_fifo_as_absent(tmp_path: Path) -> None:
    """A prepared FIFO that vanished before classification is not an entry."""
    fifo = tmp_path / ".qs-fifo-0123456789abcdef"

    assert _stale._stale_apply_entry(fifo) is None


def test_stale_apply_entry_reports_an_uninspectable_fifo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault on a FIFO name is surfaced."""
    fifo = tmp_path / ".qs-fifo-0123456789abcdef"
    monkeypatch.setattr(
        _stale.os,
        "lstat",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            OSError(errno.EACCES, "denied")
        ),
    )

    with pytest.raises(click.ClickException, match="Could not inspect the staged FIFO"):
        _stale._stale_apply_entry(fifo)


def test_remove_empty_fifo_stage_at_reports_a_refused_descriptor_unlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A descriptor-relative unlink refusal is a failed removal."""
    stage = tmp_path / ".qs-discard-0123456789abcdef"
    stage.mkdir()
    marker = stage / ".qs-owner-0123456789ab"
    marker.write_text("token", encoding="utf-8")
    stage_info = os.stat(stage)
    stage_identity = (stage_info.st_dev, stage_info.st_ino)
    calls: list[tuple[str, tuple[int, int]]] = []

    def refuse_unlink(name: object, *args: object, **kwargs: object) -> None:
        dir_fd = kwargs.get("dir_fd")
        if not isinstance(dir_fd, int):
            raise AssertionError(f"unlink had no descriptor: {name!r}")
        opened = os.fstat(dir_fd)
        calls.append((str(name), (opened.st_dev, opened.st_ino)))
        raise OSError(errno.EACCES, "denied")

    descriptor = _open_directory(tmp_path)
    monkeypatch.setattr(_descriptor.os, "unlink", refuse_unlink)
    try:
        assert (
            _descriptor._remove_empty_fifo_stage_at(descriptor, stage.name, marker.name)
            is False
        )
    finally:
        os.close(descriptor)

    assert calls == [(marker.name, stage_identity)]
    assert marker.exists()


def test_bound_directory_treats_an_unreadable_alias_as_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A host whose descriptor alias cannot be inspected uses the fallback."""
    monkeypatch.setattr(
        Path,
        "is_dir",
        lambda _path: (_ for _ in ()).throw(OSError(errno.EACCES, "denied")),
    )

    assert _stale._bound_directory(3) is None


# -- _generation_stale_cleanup ------------------------------------------------


def test_retained_path_resolves_a_relative_name(tmp_path: Path) -> None:
    """A retained stage with no path is reported under the output directory."""
    entry = tmp_path / "stage"

    assert _cleanup._retained_path(tmp_path, entry, None) == entry


def test_revoke_marker_path_reports_an_unreadable_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inspection fault returns the failure detail, never a cleared marker."""
    monkeypatch.setattr(
        _cleanup,
        "_read_owner_marker_strict",
        lambda *_args: (_ for _ in ()).throw(click.ClickException("unreadable")),
    )

    assert _cleanup._revoke_marker_path(tmp_path, "marker", "token") == "unreadable"


def test_revoke_marker_path_reports_both_refused_removals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unlink and rename refusal leaves the failure detail for the operator."""
    marker = tmp_path / "marker"
    marker.write_text("token", encoding="utf-8")
    monkeypatch.setattr(
        _cleanup.os,
        "unlink",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "unlink denied")),
    )
    monkeypatch.setattr(
        _cleanup.os,
        "rename",
        lambda *_args: (_ for _ in ()).throw(OSError(errno.EACCES, "rename denied")),
    )

    failure = _cleanup._revoke_marker_path(tmp_path, "marker", "token")

    assert failure is not None
    assert "unlink denied" in failure
    assert "rename denied" in failure


def test_entry_identity_treats_absence_as_complete(tmp_path: Path) -> None:
    """An entry that vanished before identity recording is already disposed."""
    entry = tmp_path / "missing"

    assert _cleanup._entry_identity(entry, entry) is None


def test_revoke_marker_at_reports_an_unopenable_stage(tmp_path: Path) -> None:
    """An unopenable retained stage returns its failure detail."""
    failure = _cleanup._revoke_marker_at(-1, "stage", "marker", "token")

    assert failure is not None
    assert "could not open the retained stage" in failure


def test_raise_retained_stage_asks_for_manual_inspection_when_uncertain(
    tmp_path: Path,
) -> None:
    """An uncertain stage is reported with the manual-inspection action."""
    outcome = _stale._DiscardOutcome(
        False,
        Path("stage"),
        owned=True,
        cause="inspection fault",
        uncertain=True,
    )

    with pytest.raises(click.ClickException, match="Inspect the retained stage"):
        _cleanup._raise_retained_stage(tmp_path, tmp_path / "stage", outcome)
