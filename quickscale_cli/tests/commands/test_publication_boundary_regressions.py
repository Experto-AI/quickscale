"""Reproduction tests for the findings F-017 and F-020-F-025.

Each test drives the publication boundary that reported the finding.  The
tests are written against the required behaviour: a rollback never removes a
competitor's replacement, a cancelled install leaves no apply-owned entry
untracked, a replaced lock cannot prove ownership, an interrupted move still
restores the original project, and a surviving directory keeps its mode.
"""

from __future__ import annotations

import errno
import inspect
import io
import os
import shutil
import stat
from pathlib import Path
from types import SimpleNamespace

import click
import pytest

import quickscale_cli.commands._generation as _generation
import quickscale_cli.commands._generation_copy as _generation_copy
import quickscale_cli.commands._generation_descriptor as _generation_descriptor
import quickscale_cli.commands._generation_discard as _generation_discard
import quickscale_cli.commands._generation_rename as _generation_rename
import quickscale_cli.commands._generation_files as _generation_files
import quickscale_cli.commands._generation_private as _generation_private
import quickscale_cli.commands._generation_stale as _generation_stale
import quickscale_cli.commands._generation_stale_cleanup as _generation_stale_cleanup
import quickscale_cli.commands._generation_stale_fifo as _generation_stale_fifo
import quickscale_cli.commands._generation_tree as _generation_tree
import quickscale_cli.commands._steps as _steps
import quickscale_core.advisory_lock as _advisory_lock
from quickscale_cli.commands._types import ApplyContext

_VALID_TOKEN = "aB3dEfGhIjKlMnOpQrStUv"


def _call_swap(output_path: Path) -> None:
    """Run the force swap with only the keywords this tree's helper accepts."""
    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))
    parameters = inspect.signature(_generation._swap_generated_project).parameters
    kwargs: dict[str, object] = {}
    if "apply_lock" in parameters:
        kwargs["apply_lock"] = None
    if "post_generation_check" in parameters:
        kwargs["post_generation_check"] = None
    if "pre_publish_check" in parameters:
        kwargs["pre_publish_check"] = None
    _generation._swap_generated_project(
        qs_config,
        output_path,
        preserve_config=None,
        **kwargs,
    )


def _staged_project(_config: object, output: Path) -> bool:
    """Create a staged tree with two directories and a trailing file."""
    output.mkdir(parents=True, exist_ok=True)
    for name in ("pkg", "pkg2"):
        directory = output / name
        directory.mkdir()
        (directory / "module.py").write_text(f"# {name}\n")
    (output / "zzz.txt").write_text("# tail\n")
    return True


def test_f017_directory_and_symlink_replacements_survive_cleanup(
    tmp_path: Path,
) -> None:
    """F-017: cleanup preserves a replaced directory and symlink."""
    staging = tmp_path / "stage"
    staging.mkdir()
    package = staging / "pkg"
    package.mkdir()
    (package / "module.py").write_text("# generated\n")
    (staging / "link").symlink_to("generated-target")
    target = tmp_path / "target"
    target.mkdir()
    installed: list[tuple[Path, tuple[int, int], bool]] = []

    _generation_files._install_no_overwrite(package, target / "pkg", installed)
    _generation_files._install_no_overwrite(
        staging / "link", target / "link", installed
    )

    competitor_dir = target / ".competitor-pkg"
    competitor_dir.mkdir()
    shutil.rmtree(target / "pkg")
    competitor_dir.rename(target / "pkg")
    competitor_link = target / ".competitor-link"
    competitor_link.symlink_to("competitor-target")
    (target / "link").unlink()
    competitor_link.rename(target / "link")

    _generation_files._remove_installed_entries(installed)

    assert (target / "pkg").is_dir()
    assert not (target / "pkg" / "module.py").exists()
    assert os.readlink(target / "link") == "competitor-target"


def test_f017_replaced_directory_refusal_preserves_competitor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-017: a directory replaced during publication is never removed."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        package = staged / "pkg"
        package.mkdir()
        (package / "module.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_rename = os.rename

    def rename_then_replace(source: object, destination: object) -> None:
        real_rename(source, destination)
        dest = Path(destination)
        if dest.parent != output or dest.name != "pkg":
            return
        # Allocate the competitor's inode while the published inode is still
        # live, so the replacement cannot reuse its identity.
        competitor = output / ".competitor-pkg"
        competitor.mkdir()
        shutil.rmtree(dest)
        real_rename(competitor, dest)

    monkeypatch.setattr(_generation_files, "_rename_no_replace", rename_then_replace)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg").is_dir()
    assert not (output / "pkg" / "module.py").exists()


def test_f020_cancelled_directory_install_leaves_no_untracked_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a cancellation after the owner marker removes the created entry."""
    staging = tmp_path / "stage" / "proj"
    staging.mkdir(parents=True)
    package = staging / "pkg"
    package.mkdir()
    (package / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()

    real_write = _generation_files.os.write
    cancelled: list[int] = []

    def cancel_marker_write(descriptor: int, payload: bytes) -> int:
        written = real_write(descriptor, payload)
        if not cancelled:
            cancelled.append(1)
            raise KeyboardInterrupt
        return written

    monkeypatch.setattr(_generation_files.os, "write", cancel_marker_write)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._move_staged_project_items(
            staging,
            target,
            frozenset(),
        )

    assert not list(target.glob(".qs-publish-*"))
    assert not (target / "pkg").exists()


def test_f020_replacement_during_private_create_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a replacement created while the private directory is made survives."""
    parent = tmp_path / "target"
    parent.mkdir()
    real_mkdir = _generation_files.os.mkdir
    replaced: list[Path] = []

    def replace_then_cancel(path: object, *args: object, **kwargs: object) -> None:
        real_mkdir(path, *args, **kwargs)
        if Path(path).name.startswith(".qs-publish-") and not replaced:
            replaced.append(Path(path))
            Path(path).rename(parent / "moved")
            real_mkdir(path, 0o750)
            raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "mkdir", replace_then_cancel)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._create_private_directory(parent)

    assert replaced and replaced[0].is_dir()
    assert (parent / "moved").is_dir()


def test_f021_force_rollback_preserves_late_file_inside_moved_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-021: a late file and its directory's mode survive rollback."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")

    monkeypatch.setattr(_generation, "_generate_project", _staged_project)
    real_rename = os.rename
    real_install = _generation_files._install_no_overwrite
    late_directory: list[Path] = []
    late_mode: list[int] = []
    installed_ops: list[int] = []
    failed: list[int] = []

    def rename_with_late_note(source: object, destination: object) -> None:
        real_rename(source, destination)
        dest = Path(destination)
        if dest.parent != output:
            return
        if not late_directory and dest.name == "pkg":
            (dest / "operator-notes.txt").write_text("operator notes\n")
            late_directory.append(dest)

    def install_then_fail(
        source: object, dest: object, *args: object, **kwargs: object
    ) -> None:
        real_install(source, dest, *args, **kwargs)  # type: ignore[arg-type]
        if Path(dest).parent != output:
            return
        installed_ops.append(1)
        if len(installed_ops) == 3 and not failed:
            if late_directory:
                late_mode.append(stat.S_IMODE(late_directory[0].stat().st_mode))
            failed.append(1)
            raise OSError("F-021 injected failure after the late note")

    monkeypatch.setattr(_generation_files, "_rename_no_replace", rename_with_late_note)
    monkeypatch.setattr(
        _generation_files,
        "_install_no_overwrite",
        install_then_fail,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    late_parent = late_directory[0]
    assert (late_parent / "operator-notes.txt").read_text() == "operator notes\n"
    assert stat.S_IMODE(late_parent.stat().st_mode) == late_mode[0]


def test_f022_verify_ownership_rejects_a_replaced_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-022: a descriptor detached by a path replacement no longer proves ownership."""
    lock = _advisory_lock.AdvisoryLock(tmp_path, operation="publish")
    lock.acquire()
    replacement = tmp_path / ".quickscale" / "replacement"
    real_matches = _advisory_lock._descriptor_matches_owner

    def matches_then_replace(
        descriptor: int,
        *,
        acquired_pid: int,
        acquisition_token: str,
    ) -> bool:
        result = real_matches(
            descriptor,
            acquired_pid=acquired_pid,
            acquisition_token=acquisition_token,
        )
        # The descriptor still holds the acquisition inode, but the pathname
        # now names another file.  Verification must not trust the detached
        # descriptor alone.
        replacement.write_text("replacement owner\n")
        replacement.replace(lock.lock_path)
        return result

    monkeypatch.setattr(
        _advisory_lock,
        "_descriptor_matches_owner",
        matches_then_replace,
    )

    try:
        assert lock.verify_ownership() is False
    finally:
        lock.release()


def test_f023_fresh_lock_is_released_when_context_clear_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-023: adoption keeps the fresh lock reachable while clearing the context."""
    project = tmp_path / "proj"
    project.mkdir()
    ctx = _InterruptOnLateLockClear(
        config_path=tmp_path / "quickscale.yml",
        qs_config=SimpleNamespace(),
        output_path=project,
        state_manager=SimpleNamespace(),
        existing_state=None,
        manifests={},
        delta=SimpleNamespace(),
        expected_publishable_empty=True,
    )
    lock = _advisory_lock.AdvisoryLock(project, operation="apply")

    def prepare_with_lock(*_args: object, **_kwargs: object) -> bool:
        lock.acquire()
        ctx.late_apply_lock = lock
        return True

    monkeypatch.setattr(_steps._generation, "_prepare_apply_project", prepare_with_lock)
    monkeypatch.setattr(
        _steps._apply_lock,
        "_acquire_apply_lock",
        lambda *_args, **_kwargs: pytest.fail("the fresh lock must be adopted"),
    )
    monkeypatch.setattr(
        _steps._state,
        "_warn_version_drift_for_apply",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(KeyboardInterrupt):
        _steps._execute_apply_steps(ctx, False, False, False)

    assert not lock.lock_path.exists()


class _InterruptOnLateLockClear(ApplyContext):
    """Context whose clear of ``late_apply_lock`` is interrupted afterwards."""

    def __setattr__(self, name: str, value: object) -> None:
        if name == "late_apply_lock" and value is None:
            current = self.__dict__.get("late_apply_lock")
            super().__setattr__(name, value)
            if current is not None:
                raise KeyboardInterrupt
            return
        super().__setattr__(name, value)


def test_f024_force_rollback_restores_populated_readonly_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-024: a populated 0555 directory is restored with its file and mode."""
    if os.geteuid() == 0:
        pytest.skip("root can write into a 0555 directory")
    output = tmp_path / "myapp"
    output.mkdir()
    private = output / "private"
    private.mkdir()
    (private / "secret.txt").write_text("secret\n")
    private.chmod(0o555)

    monkeypatch.setattr(_generation, "_generate_project", _staged_project)
    real_install = _generation_files._install_no_overwrite
    failed: list[int] = []

    def fail_first_staged_install(*args: object, **kwargs: object) -> None:
        if not failed:
            failed.append(1)
            raise OSError("F-024 injected staged-move failure")
        real_install(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        _generation_files,
        "_install_no_overwrite",
        fail_first_staged_install,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    restored = output / "private"
    assert (restored / "secret.txt").read_text() == "secret\n"
    assert stat.S_IMODE(restored.stat().st_mode) == 0o555


def test_f024_interrupted_backup_move_preserves_readonly_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-024: an interrupted backup move restores the original directory mode."""
    if os.geteuid() == 0:
        pytest.skip("root can write into a 0555 directory")
    output = tmp_path / "myapp"
    output.mkdir()
    private = output / "private"
    private.mkdir()
    (private / "secret.txt").write_text("secret\n")
    private.chmod(0o555)

    monkeypatch.setattr(_generation, "_generate_project", _staged_project)
    real_rename = _generation_files._rename_no_replace

    def rename_then_interrupt(source: Path, destination: Path) -> None:
        real_rename(source, destination)
        if Path(source) == private:
            raise OSError("F-024 injected backup interruption")

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_interrupt,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    restored = output / "private"
    assert (restored / "secret.txt").read_text() == "secret\n"
    assert stat.S_IMODE(restored.stat().st_mode) == 0o555


def test_f025_interrupted_move_still_restores_originals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: an install interrupted before recording still rolls back cleanly."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    original = output / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        package = staged / "pkg"
        package.mkdir()
        (package / "module.py").write_text("# generated\n")
        (staged / "zzz.txt").write_text("# tail\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_install = _generation_files._install_no_overwrite
    failed: list[int] = []

    def install_then_interrupt(
        source: object, dest: object, *args: object, **kwargs: object
    ) -> None:
        real_install(source, dest, *args, **kwargs)  # type: ignore[arg-type]
        if Path(dest) == output / "pkg" and not failed:
            failed.append(1)
            raise OSError("F-025 injected failure after the completed pkg install")

    monkeypatch.setattr(
        _generation_files,
        "_install_no_overwrite",
        install_then_interrupt,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert not (output / "pkg" / "module.py").exists()
    assert not (output / "zzz.txt").exists()


def test_f025_late_same_name_directory_is_refused_without_nesting(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a late same-name directory is preserved, never nested into."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    original = output / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        package = staged / "pkg"
        package.mkdir()
        (package / "module.py").write_text("# generated\n")
        (staged / "zzz.txt").write_text("# tail\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_backup = _generation_files._backup_project_items

    def backup_then_compete(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        real_backup(output_path, backup_dir, preserved_name, verify=verify)  # type: ignore[arg-type]
        competitor = output / "pkg"
        competitor.mkdir()
        (competitor / "competitor.txt").write_text("competitor\n")

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_compete,
    )

    with pytest.raises(click.ClickException, match="original files remain"):
        _call_swap(output)

    assert (output / "pkg" / "competitor.txt").read_text() == "competitor\n"
    assert not (output / "pkg" / "pkg").exists()
    assert not (output / "pkg" / "module.py").exists()


def test_f017_replaced_before_mode_publish_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-017: a directory swapped in before the mode is set is not mutated."""
    staging = tmp_path / "stage"
    staging.mkdir()
    package = staging / "pkg"
    package.mkdir()
    (package / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    installed: list[tuple[Path, tuple[int, int], bool]] = []
    real_open = _generation_files.os.open
    replaced: list[int] = []
    directory_flag = getattr(os, "O_DIRECTORY", 0)
    competitor_mode: list[int] = []

    def open_then_replace(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        if Path(path) == target / "pkg" and flags & directory_flag and not replaced:
            replaced.append(1)
            competitor = target / ".competitor-pkg"
            competitor.mkdir(mode=0o700)
            competitor_mode.append(stat.S_IMODE(competitor.stat().st_mode))
            shutil.rmtree(target / "pkg")
            competitor.rename(target / "pkg")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(_generation_files.os, "open", open_then_replace)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._install_no_overwrite(package, target / "pkg", installed)

    assert (target / "pkg").is_dir()
    assert stat.S_IMODE((target / "pkg").stat().st_mode) == competitor_mode[0]
    assert not (target / "pkg" / "module.py").exists()


def test_f020_private_name_collision_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a directory another writer owns under our random name survives."""
    parent = tmp_path / "target"
    parent.mkdir()
    names = iter(
        [
            "aaaaaaaaaaaaaaaa",
            "bbbbbbbbbbbbbbbb",
            "cccccccccccccccc",
            "dddddddddddddddd",
            "eeeeeeeeeeeeeeee",
            "ffffffffffffffff",
        ]
    )
    monkeypatch.setattr(
        _generation_private.secrets,
        "token_hex",
        lambda _size: next(names),
    )
    collision = parent / ".qs-publish-aaaaaaaaaaaaaaaa"
    collision.mkdir()
    (collision / "marker.txt").write_text("other owner\n")

    staged, _marker, _token = _generation_files._create_private_directory(parent)

    assert staged != collision
    assert staged.is_dir()
    assert (collision / "marker.txt").read_text() == "other owner\n"


def test_f025_empty_directory_created_after_the_check_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: an empty directory appearing in the race window is not replaced."""
    staging = tmp_path / "stage"
    staging.mkdir()
    package = staging / "pkg"
    package.mkdir()
    (package / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    competitor = target / "pkg"
    competitor.mkdir()
    competitor_identity = (competitor.stat().st_dev, competitor.stat().st_ino)
    real_lexists = _generation_files.os.path.lexists
    bypassed: list[int] = []

    def hide_existing(path: object) -> bool:
        if Path(path) == competitor and not bypassed:
            bypassed.append(1)
            return False
        return real_lexists(path)

    monkeypatch.setattr(_generation_files.os.path, "lexists", hide_existing)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._install_no_overwrite(package, competitor, [])

    assert competitor.is_dir()
    assert (competitor.stat().st_dev, competitor.stat().st_ino) == competitor_identity
    assert not list(target.glob(".qs-publish-*"))


def test_f026_restore_collision_keeps_the_backup(tmp_path: Path) -> None:
    """F-026: a directory collision leaves the backup recoverable."""
    backup = tmp_path / "backup"
    backup.mkdir()
    original = backup / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    competitor = target / "pkg"
    competitor.mkdir()
    (competitor / "competitor.txt").write_text("competitor\n")

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert (backup / "pkg" / "original.txt").read_text() == "original\n"
    assert (competitor / "competitor.txt").read_text() == "competitor\n"
    assert not (competitor / "original.txt").exists()
    assert not list(target.glob(".qs-publish-*"))


def test_f001_interrupted_cleanup_restores_surviving_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-001: interrupted cleanup still restores a surviving directory's mode."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    directory.chmod(0o755)
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    real_fchmod = _generation_files.os.fchmod
    interrupted: list[int] = []

    def interrupt_fchmod(descriptor: int, mode: int) -> None:
        if mode == 0o700 and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt
        real_fchmod(descriptor, mode)

    monkeypatch.setattr(_generation_files.os, "fchmod", interrupt_fchmod)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_installed_entries(
            [(directory, identity, True)],
        )

    assert stat.S_IMODE(directory.stat().st_mode) == 0o755
    assert (directory / "late.txt").read_text() == "late\n"


def test_f017_replacement_before_fchmod_keeps_the_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-017: a replacement after the identity check is refused, backup retained."""
    backup = tmp_path / "backup"
    backup.mkdir()
    original = backup / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_files.os.fchmod
    replaced: list[int] = []

    def fchmod_then_replace(descriptor: int, mode: int) -> None:
        info = os.fstat(descriptor)
        try:
            published = os.lstat(target / "pkg")
        except OSError:
            published = None
        if (
            not replaced
            and stat.S_ISDIR(info.st_mode)
            and published is not None
            and (info.st_dev, info.st_ino) == (published.st_dev, published.st_ino)
        ):
            replaced.append(1)
            shutil.rmtree(target / "pkg")
            competitor = target / ".competitor"
            competitor.mkdir(mode=0o700)
            competitor.rename(target / "pkg")
        real_fchmod(descriptor, mode)

    monkeypatch.setattr(_generation_files.os, "fchmod", fchmod_then_replace)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert (backup / "pkg" / "original.txt").read_text() == "original\n"
    assert (target / "pkg").is_dir()
    assert not (target / "pkg" / "original.txt").exists()


def test_f026_restored_file_is_independent_of_the_retained_backup(
    tmp_path: Path,
) -> None:
    """F-026: editing a restored file cannot change the retained backup bytes."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)
    (target / "original.txt").write_text("changed\n")

    assert (backup / "original.txt").read_text() == "original\n"


def test_f029_disposal_does_not_change_a_symlink_target(tmp_path: Path) -> None:
    """F-029: disposing a private tree never chmods a link's referent."""
    outside = tmp_path / "outside"
    outside.mkdir()
    outside.chmod(0o750)
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "link").symlink_to(outside, target_is_directory=True)

    _generation_files._discard_private_directory(backup)

    assert stat.S_IMODE(outside.stat().st_mode) == 0o750
    assert not backup.exists()


def test_f030_cleanup_does_not_chmod_a_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-030: cleanup applies modes to the recorded inode, not a replacement."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    directory.chmod(0o755)
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    real_open = _generation_files.os.open
    replaced: list[int] = []

    def open_then_replace(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        if Path(path) == directory and not replaced:
            replaced.append(1)
            directory.rename(tmp_path / "moved")
            competitor = tmp_path / "generated"
            competitor.mkdir(mode=0o750)
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(_generation_files.os, "open", open_then_replace)

    _generation_files._remove_installed_entries(
        [(directory, identity, True)],
    )

    assert directory.is_dir()
    assert stat.S_IMODE(directory.stat().st_mode) == 0o750
    assert (tmp_path / "moved").is_dir()


def test_f031_interrupted_install_widening_restores_the_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-031: a cancelled directory install restores the source's read-only mode."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "file.txt").write_text("content\n")
    source.chmod(0o555)
    target = tmp_path / "target"
    target.mkdir()
    real_chmod = _generation_files.os.chmod
    widened: list[int] = []

    def chmod_then_cancel(path: object, mode: int) -> None:
        real_chmod(path, mode)
        if Path(path) == source and not widened:
            widened.append(1)
            raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "chmod", chmod_then_cancel)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._install_no_overwrite(source, target / "pkg", [])

    assert stat.S_IMODE(source.stat().st_mode) == 0o555


def test_f032_failed_mode_publish_keeps_the_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-032: a failed mode application refuses and retains the backup."""
    backup = tmp_path / "backup"
    backup.mkdir()
    package = backup / "pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    package.chmod(0o755)
    target = tmp_path / "target"
    target.mkdir()

    def fail_fchmod(_descriptor: int, _mode: int) -> None:
        raise PermissionError(errno.EACCES, "permission denied")

    monkeypatch.setattr(_generation_files.os, "fchmod", fail_fchmod)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert (backup / "pkg" / "original.txt").read_text() == "original\n"


def test_f025_host_without_atomic_rename_refuses(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a host without an atomic no-replace call refuses safely."""
    staging = tmp_path / "stage"
    package = staging / "pkg"
    package.mkdir(parents=True)
    (package / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    competitor = target / "pkg"
    competitor.mkdir()
    (competitor / "competitor.txt").write_text("competitor\n")
    monkeypatch.setattr(_generation_rename, "_RENAMEAT2", None)
    monkeypatch.setattr(_generation_rename, "_RENAMEX_NP", None)

    with pytest.raises(
        click.ClickException, match="Could not quarantine apply-owned staging"
    ):
        _generation_files._install_no_overwrite(package, competitor, [])

    assert (competitor / "competitor.txt").read_text() == "competitor\n"
    # Without the primitive the staging tree cannot be quarantined; it is
    # preserved rather than removed by name.
    assert list(target.glob(".qs-publish-*"))


def test_f025_cancellation_at_the_rename_restores_originals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a cancellation immediately after the rename rolls back cleanly."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    original = output / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        package = staged / "pkg"
        package.mkdir()
        (package / "module.py").write_text("# generated\n")
        (staged / "zzz.txt").write_text("# tail\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_rename = _generation_files._rename_no_replace
    interrupted: list[int] = []

    def rename_then_interrupt(source: Path, destination: Path) -> None:
        real_rename(source, destination)
        if Path(destination) == output / "pkg" and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_files,
        "_rename_no_replace",
        rename_then_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert not (output / "pkg" / "module.py").exists()
    assert not (output / "zzz.txt").exists()


def test_f017_replacement_during_verification_keeps_the_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-017: a replacement during the first verification pass is caught."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "first.txt").write_text("first\n")
    (backup / "second.txt").write_text("second\n")
    target = tmp_path / "target"
    target.mkdir()
    real_verify = _generation_files._verify_restored_entries
    calls: list[int] = []

    def verify_then_replace(
        installed: list[tuple[Path, tuple[int, int], bool]],
    ) -> None:
        real_verify(installed)
        calls.append(1)
        if len(calls) == 1:
            replacement = target / "replacement.tmp"
            replacement.write_text("replacement\n")
            os.replace(replacement, target / "first.txt")

    monkeypatch.setattr(
        _generation_files,
        "_verify_restored_entries",
        verify_then_replace,
    )

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert (backup / "first.txt").read_text() == "first\n"


def test_f020_replacement_at_the_vacated_staging_name_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a file at the vacated staging name is never removed."""
    staging = tmp_path / "stage" / "pkg"
    staging.mkdir(parents=True)
    (staging / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    real_rename = _generation_files._rename_no_replace
    replaced: list[Path] = []

    def rename_then_compete(source: Path, destination: Path) -> None:
        real_rename(source, destination)
        if Path(destination) == target / "pkg" and not replaced:
            source_path = Path(source)
            source_path.mkdir()
            (source_path / "competitor.txt").write_text("competitor\n")
            replaced.append(source_path)
            raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_files,
        "_rename_no_replace",
        rename_then_compete,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._install_no_overwrite(staging, target / "pkg", [])

    assert replaced and (replaced[0] / "competitor.txt").exists()
    assert (target / "pkg").is_dir()


def test_f020_cancellation_after_marker_unlink_removes_owned_staging(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a cancellation after the marker unlink removes our staging tree."""
    staging = tmp_path / "stage" / "pkg"
    staging.mkdir(parents=True)
    (staging / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    real_unlink = _generation_files.os.unlink
    cancelled: list[int] = []

    def unlink_then_cancel(path: object, *args: object, **kwargs: object) -> None:
        real_unlink(path, *args, **kwargs)
        if (
            Path(path).name.startswith(".qs-owner-")
            and "dir_fd" not in kwargs
            and not cancelled
        ):
            cancelled.append(1)
            raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "unlink", unlink_then_cancel)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._install_no_overwrite(staging, target / "pkg", [])

    assert not list(target.glob(".qs-publish-*"))
    assert not (target / "pkg").exists()


def test_f025_missing_atomic_rename_refuses_before_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a host without an atomic rename refuses before moving originals."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    package = output / "pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    monkeypatch.setattr(_generation_rename, "_RENAMEAT2", None)
    monkeypatch.setattr(_generation_rename, "_RENAMEX_NP", None)

    with pytest.raises(
        click.ClickException,
        match="Atomic directory publication is unavailable",
    ):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg" / "original.txt").read_text() == "original\n"


def test_f025_missing_atomic_rename_refuses_an_unoccupied_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: the fallback refuses an unoccupied publication without a mutation."""
    staging = tmp_path / "stage" / "pkg"
    staging.mkdir(parents=True)
    (staging / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    monkeypatch.setattr(_generation_rename, "_RENAMEAT2", None)
    monkeypatch.setattr(_generation_rename, "_RENAMEX_NP", None)

    with pytest.raises(
        click.ClickException, match="Could not quarantine apply-owned staging"
    ):
        _generation_files._install_no_overwrite(staging, target / "pkg", [])

    assert not (target / "pkg").exists()
    assert list(target.glob(".qs-publish-*"))


def test_f029_root_symlink_after_quarantine_is_not_followed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-029/F-040: a symlink replacing the quarantine root is not traversed."""
    outside = tmp_path / "outside"
    outside.mkdir()
    outside.chmod(0o750)
    backup = tmp_path / "backup"
    backup.mkdir()
    victim = backup / "victim"
    victim.mkdir()
    (victim / "file.txt").write_text("content\n")
    real_rename = _generation_rename._rename_no_replace
    injected: list[Path] = []

    def rename_then_link(source: Path, destination: Path) -> None:
        real_rename(source, destination)
        if Path(destination).name.startswith(".qs-discard-") and not injected:
            injected.append(Path(destination))
            shutil.rmtree(destination)
            Path(destination).symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_link,
    )

    _generation_files._discard_private_directory(backup)

    assert injected
    assert stat.S_IMODE(outside.stat().st_mode) == 0o750
    assert backup.is_symlink()


def test_f001_copy_name_collision_preserves_the_foreign_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-001: an existing temporary name is never overwritten or removed."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    foreign = target / "notes.txt"
    foreign.write_text("notes\n")
    collision = target / ".qs-copy-aaaaaaaaaaaaaaaa"
    os.link(foreign, collision)
    names = iter(["aaaaaaaaaaaaaaaa", "bbbbbbbbbbbbbbbb", "cccccccccccccccc"])
    monkeypatch.setattr(
        _generation_files.secrets,
        "token_hex",
        lambda _size: next(names),
    )

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert collision.read_text() == "notes\n"
    assert foreign.read_text() == "notes\n"
    assert (target / "original.txt").read_text() == "original\n"


def test_f003_replacement_between_inspection_and_removal_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-003: a replacement moved into quarantine is put back, never deleted."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    real_rename = _generation_rename._rename_no_replace
    replaced: list[int] = []

    def rename_then_replace(source: Path, destination: Path) -> None:
        if Path(source) == directory and not replaced:
            replaced.append(1)
            shutil.rmtree(directory)
            (tmp_path / "generated").write_text("replacement\n")
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_replace,
    )

    _generation_files._remove_installed_entries(
        [(directory, identity, True)],
    )

    assert directory.read_text() == "replacement\n"


def test_f004_mode_restore_follows_a_moved_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-004: a directory moved during cleanup keeps its restored mode."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    directory.chmod(0o755)
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    moved = tmp_path / "moved"
    real_rename = _generation_rename._rename_no_replace
    real_os_rename = os.rename
    moved_once: list[int] = []

    def rename_then_move(source: Path, destination: Path) -> None:
        if Path(source) == directory and not moved_once:
            moved_once.append(1)
            real_os_rename(directory, moved)
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_move,
    )

    _generation_files._remove_installed_entries(
        [(directory, identity, True)],
    )

    assert stat.S_IMODE(moved.stat().st_mode) == 0o755


def test_f006_restored_payload_may_contain_the_marker_name(tmp_path: Path) -> None:
    """F-006: a user file named .qs-owner is restored without special handling."""
    backup = tmp_path / "backup"
    backup.mkdir()
    package = backup / "pkg"
    package.mkdir()
    (package / ".qs-owner").write_text("operator data\n")
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_after_failure(
        backup,
        target,
        no_overwrite=True,
    )

    assert (target / "pkg" / ".qs-owner").read_text() == "operator data\n"


def test_f017_successful_restore_keeps_a_recovery_copy(tmp_path: Path) -> None:
    """F-017: the original bytes survive even after a successful restore."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_after_failure(
        backup,
        target,
        no_overwrite=True,
    )

    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"


def test_f020_disposal_root_replacement_is_put_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a replacement at the disposal root is put back, not deleted."""
    root = tmp_path / "owned"
    root.mkdir()
    (root / "payload.txt").write_text("payload\n")
    identity = (root.stat().st_dev, root.stat().st_ino)
    moved = tmp_path / "moved"
    competitor = tmp_path / "competitor"
    competitor.mkdir()
    (competitor / "notes.txt").write_text("notes\n")
    real_rename = _generation_rename._rename_no_replace
    real_os_rename = os.rename

    def rename_then_replace(source: Path, destination: Path) -> None:
        if Path(source) == root:
            real_os_rename(root, moved)
            real_os_rename(competitor, root)
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_replace,
    )

    _generation_files._discard_private_directory(root, identity=identity)

    assert (root / "notes.txt").read_text() == "notes\n"
    assert (moved / "payload.txt").read_text() == "payload\n"


def test_f029_root_symlink_during_disposal_is_not_traversed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-029: a root swapped for a symlink is put back without traversal."""
    outside = tmp_path / "outside"
    outside.mkdir()
    outside.chmod(0o750)
    root = tmp_path / "owned"
    root.mkdir()
    (root / "payload.txt").write_text("payload\n")
    identity = (root.stat().st_dev, root.stat().st_ino)
    real_rename = _generation_rename._rename_no_replace

    def rename_then_link(source: Path, destination: Path) -> None:
        if Path(source) == root:
            shutil.rmtree(root)
            root.symlink_to(outside, target_is_directory=True)
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_link,
    )

    _generation_files._discard_private_directory(root, identity=identity)

    assert stat.S_IMODE(outside.stat().st_mode) == 0o750
    assert root.is_symlink()


def test_f001_cleanup_replacement_at_the_copy_name_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-001: cleanup puts back a replacement that arrives at the copy name."""
    temporary = tmp_path / ".qs-copy-fixed"
    temporary.write_text("ours\n")
    identity = (temporary.stat().st_dev, temporary.stat().st_ino)
    real_rename = _generation_rename._rename_no_replace

    def rename_then_replace(source: Path, destination: Path) -> None:
        if Path(source) == temporary:
            replacement = tmp_path / "replacement.txt"
            replacement.write_text("notes\n")
            os.replace(replacement, temporary)
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_replace,
    )

    _generation_private._unlink_owned(temporary, identity)

    assert temporary.read_text() == "notes\n"


def test_f003_failed_put_back_preserves_the_quarantined_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-003: a put-back never clobbers a new occupant and keeps the quarantine."""
    path = tmp_path / "generated.txt"
    path.write_text("original\n")
    identity = (path.stat().st_dev, path.stat().st_ino)
    real_rename = _generation_rename._rename_no_replace
    step: list[int] = []

    def rename_then_compete(source: Path, destination: Path) -> None:
        if Path(source) == path and not step:
            step.append(1)
            replacement = tmp_path / "replacement.txt"
            replacement.write_text("writer A\n")
            os.replace(replacement, path)
        elif Path(destination) == path and len(step) == 1:
            step.append(1)
            path.write_text("writer B\n")
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_compete,
    )

    _generation_private._unlink_owned(path, identity)

    assert path.read_text() == "writer B\n"
    preserved = [entry for entry in tmp_path.glob(".qs-remove-*")]
    assert len(preserved) == 1
    assert preserved[0].read_text() == "writer A\n"


def test_f025_filesystem_probe_refuses_unsupported_rename(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a filesystem that rejects the atomic rename is refused before backup."""
    project = tmp_path / "myapp"
    project.mkdir()

    def unsupported(_source: Path, _destination: Path) -> None:
        raise OSError(errno.EOPNOTSUPP, "operation not supported")

    monkeypatch.setattr(
        _generation_files,
        "_rename_no_replace",
        unsupported,
    )

    with pytest.raises(
        click.ClickException,
        match="unavailable on this filesystem",
    ):
        _generation_files._require_atomic_publication(project)


def test_f107_restore_reads_an_owner_write_only_file(tmp_path: Path) -> None:
    """F-107: a write-only original is copied, not moved, and keeps its mode."""
    if os.geteuid() == 0:
        pytest.skip("root can read a 0200 file")
    backup = tmp_path / "backup"
    backup.mkdir()
    original = backup / "private.txt"
    original.write_text("secret\n")
    original.chmod(0o200)
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_after_failure(
        backup,
        target,
        no_overwrite=True,
    )

    restored = target / "private.txt"
    assert stat.S_IMODE(restored.stat().st_mode) == 0o200
    assert stat.S_IMODE(original.stat().st_mode) == 0o200
    restored.chmod(0o600)
    assert restored.read_text() == "secret\n"


def test_f107_interrupted_widening_restores_the_backup_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-107: an interrupt after widening returns the original mode."""
    if os.geteuid() == 0:
        pytest.skip("root can read a 0200 file")
    backup = tmp_path / "backup"
    backup.mkdir()
    original = backup / "private.txt"
    original.write_text("secret\n")
    original.chmod(0o200)
    target = tmp_path / "target"
    target.mkdir()
    real_chmod = _generation_files.os.chmod

    def widen_then_interrupt(path: object, mode: int) -> None:
        real_chmod(path, mode)
        if Path(path) == original and mode == 0o600:
            raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "chmod", widen_then_interrupt)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert stat.S_IMODE(original.stat().st_mode) == 0o200
    assert not (target / "private.txt").exists()


def test_f108_fifo_copy_preserves_mode_under_a_restrictive_umask(
    tmp_path: Path,
) -> None:
    """F-108: a restored FIFO keeps its recorded mode under a strict umask."""
    backup = tmp_path / "backup"
    backup.mkdir()
    os.mkfifo(backup / "pipe")
    (backup / "pipe").chmod(0o660)
    target = tmp_path / "target"
    target.mkdir()
    previous = os.umask(0o477)
    try:
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )
    finally:
        os.umask(previous)

    assert stat.S_IMODE(os.lstat(target / "pipe").st_mode) == 0o660
    assert stat.S_IMODE(os.lstat(backup / "pipe").st_mode) == 0o660


def test_f108_failed_fifo_preparation_leaves_no_live_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-108: a failed FIFO preparation leaves no live entry."""
    backup = tmp_path / "backup"
    backup.mkdir()
    os.mkfifo(backup / "pipe")
    (backup / "pipe").chmod(0o660)
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_files.os.fchmod

    def fail_fifo_fchmod(descriptor: int, mode: int) -> None:
        if stat.S_ISFIFO(os.fstat(descriptor).st_mode):
            raise PermissionError(errno.EPERM, "permission denied")
        real_fchmod(descriptor, mode)

    monkeypatch.setattr(_generation_files.os, "fchmod", fail_fifo_fchmod)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert not (target / "pipe").exists()
    assert stat.S_ISFIFO(os.lstat(backup / "pipe").st_mode)
    assert not list(target.glob(".qs-fifo-*"))


def test_f035_fifo_is_restored_without_blocking(tmp_path: Path) -> None:
    """F-035: a FIFO is recreated promptly instead of blocking the restore."""
    backup = tmp_path / "backup"
    backup.mkdir()
    os.mkfifo(backup / "pipe")
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_after_failure(
        backup,
        target,
        no_overwrite=True,
    )

    assert stat.S_ISFIFO(os.lstat(target / "pipe").st_mode)
    assert stat.S_ISFIFO(os.lstat(backup / "pipe").st_mode)


def test_f036_late_entry_during_render_refuses_before_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: an entry created during rendering is preserved and refuses the swap."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    original = output / "pkg"
    original.mkdir()
    (original / "original.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        (output / "operator-notes.txt").write_text("late\n")
        (output / "pkg" / "nested-notes.txt").write_text("nested late\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _call_swap(output)

    assert (output / "operator-notes.txt").read_text() == "late\n"
    assert (output / "pkg" / "nested-notes.txt").read_text() == "nested late\n"
    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_f037_symlink_restore_uses_the_backup_link_text(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-037: a restored symlink is published from the backup, not a temp name."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "link").symlink_to("original-referent")
    target = tmp_path / "target"
    target.mkdir()
    real_symlink = _generation_files.os.symlink
    replaced: list[int] = []

    def symlink_then_replace(
        link_target: str, path: object, *args: object, **kwargs: object
    ) -> None:
        real_symlink(link_target, path, *args, **kwargs)
        if Path(path) == target / "link" and not replaced:
            replaced.append(1)
            Path(path).unlink()
            real_symlink("foreign-referent", path)

    monkeypatch.setattr(_generation_files.os, "symlink", symlink_then_replace)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert replaced
    assert (backup / "link").is_symlink()
    assert os.readlink(target / "link") == "foreign-referent"


def test_f025_separate_destination_filesystem_refuses_before_backup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-025: a separate destination filesystem is refused before rendering."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")
    monkeypatch.setattr(
        _generation_files,
        "_staging_shares_filesystem",
        lambda _project: False,
    )

    with pytest.raises(click.ClickException, match="different filesystems"):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"


def test_f038_failed_widening_does_not_double_close(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-038: a widening failure leaves one owner for the descriptor."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    directory.chmod(0o755)
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    real_fchmod = _generation_files.os.fchmod

    def fail_widen(descriptor: int, mode: int) -> None:
        if mode == 0o700:
            raise PermissionError(errno.EPERM, "permission denied")
        real_fchmod(descriptor, mode)

    monkeypatch.setattr(_generation_files.os, "fchmod", fail_widen)

    _generation_files._remove_installed_entries(
        [(directory, identity, True)],
    )

    assert stat.S_IMODE(directory.stat().st_mode) == 0o755
    assert (directory / "late.txt").read_text() == "late\n"


def test_f039_restore_does_not_widen_the_retained_backup(tmp_path: Path) -> None:
    """F-039: a restore leaves the backup directory's mode untouched."""
    backup = tmp_path / "backup"
    backup.mkdir()
    private = backup / "private"
    private.mkdir()
    (private / "secret.txt").write_text("secret\n")
    private.chmod(0o555)
    target = tmp_path / "target"
    target.mkdir()

    _generation_files._restore_backup_after_failure(
        backup,
        target,
        no_overwrite=True,
    )

    assert stat.S_IMODE((target / "private").stat().st_mode) == 0o555
    assert stat.S_IMODE(private.stat().st_mode) == 0o555


def test_f020_marker_open_failure_preserves_the_staging_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-020: a marker-open error never disposes the staging name."""
    parent = tmp_path / "target"
    parent.mkdir()
    names = iter(
        [
            "aaaaaaaaaaaaaaaa",
            "bbbbbbbbbbbbbbbb",
            "cccccccccccccccc",
        ]
    )
    monkeypatch.setattr(
        _generation_private.secrets,
        "token_hex",
        lambda _size: next(names),
    )
    real_open = _generation_files.os.open

    def fail_marker_open(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.ENOSPC, "no space left on device")
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(_generation_files.os, "open", fail_marker_open)

    with pytest.raises(OSError):
        _generation_files._create_private_directory(parent)

    assert (parent / ".qs-publish-aaaaaaaaaaaaaaaa").is_dir()


def test_f036_successful_force_swap_keeps_a_recovery_copy(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: the replaced project's bytes survive a successful force swap."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)

    _call_swap(output)

    assert (output / "manage.py").exists()
    backups = [
        entry
        for entry in tmp_path.iterdir()
        if entry.is_dir()
        and entry.name != "myapp"
        and (entry / "sentinel.txt").exists()
    ]
    assert backups
    assert (backups[0] / "sentinel.txt").read_text() == "keep\n"


def test_f042_probe_cleanup_preserves_a_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-042: the preflight probe removes only its own directory."""
    project = tmp_path / "myapp"
    project.mkdir()
    probe = project / ".qs-probe-aaaaaaaaaaaaaaaa"
    real_rename = _generation_files._rename_no_replace
    monkeypatch.setattr(
        _generation_files.secrets,
        "token_hex",
        lambda _size: "aaaaaaaaaaaaaaaa",
    )
    replaced: list[int] = []

    def rename_then_replace(source: Path, destination: Path) -> None:
        real_rename(source, destination)
        if Path(destination).parent == probe and not replaced:
            replaced.append(1)
            competitor = project / ".competitor"
            competitor.mkdir()
            (competitor / "notes.txt").write_text("notes\n")
            shutil.rmtree(probe)
            os.rename(competitor, probe)

    monkeypatch.setattr(
        _generation_files,
        "_rename_no_replace",
        rename_then_replace,
    )

    _generation_files._require_atomic_publication(project)

    assert replaced
    assert (probe / "notes.txt").read_text() == "notes\n"


def test_f044_unsupported_probe_leaves_no_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-044: an unsupported-filesystem refusal leaves the project empty."""
    project = tmp_path / "myapp"
    project.mkdir()

    def unsupported(_source: Path, _destination: Path) -> None:
        raise OSError(errno.EOPNOTSUPP, "operation not supported")

    monkeypatch.setattr(
        _generation_files,
        "_rename_no_replace",
        unsupported,
    )

    with pytest.raises(
        click.ClickException,
        match="unavailable on this filesystem",
    ):
        _generation_files._require_atomic_publication(project)

    assert list(project.iterdir()) == []


def test_f041_cancellation_after_rename_reconciles_the_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-041: a rename interrupted before its check puts the competitor back."""
    source = tmp_path / "pkg"
    source.mkdir()
    (source / "original.txt").write_text("original\n")
    source.chmod(0o755)
    moved = tmp_path / "moved"
    destination = tmp_path / "backup"
    real_rename = _generation_rename._rename_no_replace
    competitor_created: list[int] = []

    def rename_then_interrupt(source_path: Path, destination_path: Path) -> None:
        if Path(source_path) == source and not competitor_created:
            competitor_created.append(1)
            os.rename(source, moved)
            competitor = tmp_path / "pkg"
            competitor.mkdir(mode=0o750)
            (competitor / "notes.txt").write_text("notes\n")
        real_rename(source_path, destination_path)
        if competitor_created:
            raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._move_owned_item(source, destination)

    assert (source / "notes.txt").read_text() == "notes\n"
    assert stat.S_IMODE(source.stat().st_mode) == 0o750
    assert (moved / "original.txt").read_text() == "original\n"
    assert not destination.exists()


def test_occupied_destination_refuses_without_moving_the_competitor(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An occupied destination is refused before any put-back attempt."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "ours.txt").write_text("ours\n")
    destination = tmp_path / "dest"
    destination.mkdir()
    (destination / "theirs.txt").write_text("theirs\n")

    with pytest.raises(
        _generation_files._MoveRefusedError,
        match="destination is occupied",
    ):
        _generation_files._move_owned_item(source, destination)

    assert (source / "ours.txt").read_text() == "ours\n"
    assert (destination / "theirs.txt").read_text() == "theirs\n"
    assert "Preserved an entry" not in capsys.readouterr().err


def test_f045_read_only_directory_is_refused_before_any_change(
    tmp_path: Path,
) -> None:
    """F-045: a read-only directory is refused before any mode change."""
    source = tmp_path / "pkg"
    source.mkdir()
    (source / "original.txt").write_text("original\n")
    source.chmod(0o555)
    destination = tmp_path / "backup"

    with pytest.raises(click.ClickException, match="read-only directory"):
        _generation_files._move_owned_item(source, destination)

    assert stat.S_IMODE(source.stat().st_mode) == 0o555
    assert not destination.exists()
    assert (source / "original.txt").read_text() == "original\n"


def test_f036_entry_added_after_backup_is_refused_and_restored(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: an entry arriving after the backup is preserved by a refusal."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_backup = _generation_files._backup_project_items

    def backup_then_add(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        real_backup(
            output_path,
            backup_dir,
            preserved_name,
            verify=verify,  # type: ignore[arg-type]
        )
        (output_path / "late.txt").write_text("late\n")

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_add,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "late.txt").read_text() == "late\n"
    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert not (output / "manage.py").exists()


def test_f036_unlistable_subtree_fails_closed(tmp_path: Path) -> None:
    """F-036: a subtree the snapshot cannot enumerate refuses the swap."""
    if os.geteuid() == 0:
        pytest.skip("root can list a 0333 directory")
    output = tmp_path / "myapp"
    output.mkdir()
    locked = output / "locked"
    locked.mkdir()
    locked.chmod(0o333)
    try:
        with pytest.raises(click.ClickException, match="Failed to inspect"):
            _generation_files._target_entry_snapshot(output)
    finally:
        locked.chmod(0o755)


def test_f036_same_name_replacement_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-036: a same-name replacement in the backup is not accepted as admitted."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_backup = _generation_files._backup_project_items

    def backup_then_replace(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        replacement = output_path / "replacement.tmp"
        replacement.write_text("changed\n")
        os.replace(replacement, output_path / "sentinel.txt")
        real_backup(
            output_path,
            backup_dir,
            preserved_name,
            verify=verify,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_replace,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "changed\n"
    assert not (output / "manage.py").exists()


def test_f047_interrupted_quarantine_rename_puts_the_replacement_back(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-047: a cancellation after the quarantine rename returns the replacement."""
    path = tmp_path / "published.txt"
    path.write_text("ours\n")
    identity = (path.stat().st_dev, path.stat().st_ino)
    foreign = tmp_path / "foreign.txt"
    foreign.write_text("foreign\n")
    real_rename = _generation_rename._rename_no_replace
    raised: list[int] = []

    def rename_then_interrupt(source: Path, destination: Path) -> None:
        if Path(source) == path and not raised:
            os.replace(foreign, path)
        real_rename(source, destination)
        if not raised:
            raised.append(1)
            raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_private._unlink_owned(path, identity)

    assert path.read_text() == "foreign\n"


def test_f048_reconciled_refusal_still_restores_prior_originals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-048: an identity refusal still restores entries already backed up."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "aaa-sentinel.txt").write_text("keep\n")
    package = output / "zzz-pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_move = _generation_files._move_owned_item

    def move_then_refuse(source: Path, destination: Path) -> None:
        if Path(source).name == "zzz-pkg":
            raise _generation_files._MoveRefusedError(
                "The apply target changed while moving a package."
            )
        real_move(source, destination)

    monkeypatch.setattr(
        _generation_files,
        "_move_owned_item",
        move_then_refuse,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "aaa-sentinel.txt").read_text() == "keep\n"
    assert (output / "zzz-pkg" / "original.txt").read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_f046_symlink_installed_during_the_stale_check_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-046: a symlink appearing after the stale read is never reported cleared."""
    import quickscale_core.advisory_lock as lock_module

    lock = lock_module.AdvisoryLock(tmp_path, operation="test")
    lock.state_dir.mkdir(parents=True)
    lock.lock_path.write_text(
        "pid: 0\n"
        "hostname: test\n"
        "operation: test\n"
        "acquired_at: 2000-01-01T00:00:00+00:00\n"
    )
    real_match = lock_module._path_matches_identity

    def replace_then_mismatch(lock_path: Path, identity: tuple[int, int]) -> bool:
        target = tmp_path / "target.lock"
        target.write_text("other\n")
        lock_path.unlink()
        lock_path.symlink_to(target)
        return real_match(lock_path, identity)

    monkeypatch.setattr(
        lock_module,
        "_path_matches_identity",
        replace_then_mismatch,
    )

    assert lock.clear_stale() is False
    assert lock.lock_path.is_symlink()


def test_f048_real_post_rename_refusal_restores_prior_originals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-048: the real post-rename refusal restores the already-backed-up entry."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "aaa-sentinel.txt").write_text("keep\n")
    package = output / "zzz-pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    moved = tmp_path / "moved"

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_rename = _generation_rename._rename_no_replace
    replaced: list[int] = []

    def rename_then_replace(source: Path, destination: Path) -> None:
        if Path(source) == package and not replaced:
            replaced.append(1)
            os.rename(package, moved)
            competitor = output / "zzz-pkg"
            competitor.mkdir(mode=0o750)
            (competitor / "notes.txt").write_text("notes\n")
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        rename_then_replace,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "aaa-sentinel.txt").read_text() == "keep\n"
    assert (output / "zzz-pkg" / "notes.txt").read_text() == "notes\n"
    assert (moved / "original.txt").read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_f036_late_fifo_is_restored_with_its_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: a rejected backup containing a FIFO is restored intact."""
    output = tmp_path / "myapp"
    output.mkdir()
    package = output / "pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    package.chmod(0o755)

    def staged_project(_config: object, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", staged_project)
    real_backup = _generation_files._backup_project_items

    def backup_then_fifo(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        os.mkfifo(output_path / "pkg" / "late.pipe")
        real_backup(
            output_path,
            backup_dir,
            preserved_name,
            verify=verify,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_fifo,
    )

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert stat.S_ISFIFO(os.lstat(output / "pkg" / "late.pipe").st_mode)
    assert not (output / "manage.py").exists()


def test_f050_cleanup_preserves_a_newer_directory_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-050: cleanup does not undo a writer's mode change on a surviving dir."""
    directory = tmp_path / "generated"
    directory.mkdir()
    (directory / "late.txt").write_text("late\n")
    directory.chmod(0o755)
    identity = (directory.stat().st_dev, directory.stat().st_ino)
    real_unlink = _generation_files._unlink_owned

    def unlink_then_tighten(
        path: Path,
        item_identity: tuple[int, int] | None,
        *,
        is_directory: bool = False,
    ) -> None:
        if Path(path) == directory:
            os.chmod(directory, 0o750)
        real_unlink(path, item_identity, is_directory=is_directory)

    monkeypatch.setattr(
        _generation_files,
        "_unlink_owned",
        unlink_then_tighten,
    )

    _generation_files._remove_installed_entries(
        [(directory, identity, True)],
    )

    assert stat.S_IMODE(directory.stat().st_mode) == 0o750
    assert (directory / "late.txt").read_text() == "late\n"


def test_f052_restore_stops_when_ownership_is_lost(tmp_path: Path) -> None:
    """F-052: a lost lock owner leaves the backup byte-identical."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    output = tmp_path / "target"
    output.mkdir()

    def verify() -> None:
        raise click.ClickException("The apply target changed while apply ran.")

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            output,
            verify,
            no_overwrite=True,
        )

    assert (backup / "original.txt").read_text() == "original\n"
    assert not (output / "original.txt").exists()


def test_f036_config_refusal_restores_a_fifo_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: a config refusal after backup restores a FIFO-bearing tree."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text("version: '1'\n")
    package = output / "pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    package.chmod(0o755)

    def fake_generate(_config: object, path: Path) -> bool:
        path.mkdir(parents=True, exist_ok=True)
        (path / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    real_backup = _generation_files._backup_project_items

    def backup_then_fifo(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        os.mkfifo(output_path / "pkg" / "late.pipe")
        real_backup(
            output_path,
            backup_dir,
            preserved_name,
            verify=verify,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_fifo,
    )

    def refuse() -> None:
        raise click.ClickException("desired configuration changed")

    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))

    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _generation._generate_with_existing_config(
            qs_config,
            output,
            config,
            True,
            apply_lock=None,
            pre_publish_check=refuse,
        )

    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert stat.S_ISFIFO(os.lstat(output / "pkg" / "late.pipe").st_mode)
    assert config.exists()
    assert not (output / "manage.py").exists()


def test_f036_prepublication_cancellation_restores_a_fifo_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-036: a pre-publication cancellation restores a FIFO-bearing tree."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text("version: '1'\n")
    package = output / "pkg"
    package.mkdir()
    (package / "original.txt").write_text("original\n")
    package.chmod(0o755)

    def fake_generate(_config: object, path: Path) -> bool:
        path.mkdir(parents=True, exist_ok=True)
        (path / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    real_backup = _generation_files._backup_project_items

    def backup_then_fifo(
        output_path: Path,
        backup_dir: Path,
        preserved_name: str | None,
        verify: object = None,
    ) -> None:
        os.mkfifo(output_path / "pkg" / "late.pipe")
        real_backup(
            output_path,
            backup_dir,
            preserved_name,
            verify=verify,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(
        _generation_files,
        "_backup_project_items",
        backup_then_fifo,
    )

    def cancel() -> None:
        raise KeyboardInterrupt

    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))

    with pytest.raises(KeyboardInterrupt):
        _generation._generate_with_existing_config(
            qs_config,
            output,
            config,
            True,
            apply_lock=None,
            pre_publish_check=cancel,
        )

    assert (output / "pkg" / "original.txt").read_text() == "original\n"
    assert stat.S_ISFIFO(os.lstat(output / "pkg" / "late.pipe").st_mode)
    assert config.exists()
    assert not (output / "manage.py").exists()


def test_f057_probe_cancellation_at_identity_leaves_the_target_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-057: a cancelled probe removes its directory before the target is reused."""
    project = tmp_path / "myapp"
    project.mkdir()

    def interrupt_identity(_path: Path) -> tuple[int, int]:
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_files,
        "_directory_identity",
        interrupt_identity,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._require_atomic_publication(project)

    assert list(project.iterdir()) == []


def test_f059_probe_cancellation_at_creation_leaves_the_target_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-059: a cancellation inside probe creation removes the probe directory."""
    project = tmp_path / "myapp"
    project.mkdir()
    real_mkdir = _generation_files.os.mkdir
    interrupted: list[int] = []

    def mkdir_then_interrupt(path: object, *args: object, **kwargs: object) -> None:
        real_mkdir(path, *args, **kwargs)
        if Path(path).name.startswith(".qs-probe-") and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt

    monkeypatch.setattr(_generation_files.os, "mkdir", mkdir_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._require_atomic_publication(project)

    assert not list(project.glob(".qs-probe-*"))
    assert list(project.iterdir()) == []


def test_f060_staging_cancellation_at_identity_leaves_no_staging_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-060: a cancellation at the staging identity read removes the staging dir."""
    staging = tmp_path / "stage" / "pkg"
    staging.mkdir(parents=True)
    (staging / "module.py").write_text("# generated\n")
    target = tmp_path / "target"
    target.mkdir()
    real_lstat = _generation_files.os.lstat
    interrupted: list[int] = []

    def lstat_then_interrupt(path: object) -> os.stat_result:
        if Path(path).name.startswith(".qs-publish-") and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt
        return real_lstat(path)

    monkeypatch.setattr(_generation_files.os, "lstat", lstat_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._install_no_overwrite(staging, target / "pkg", [])

    assert interrupted
    assert not list(target.glob(".qs-publish-*"))
    assert not (target / "pkg").exists()


def test_f059_retry_cleans_a_stale_probe(tmp_path: Path) -> None:
    """F-059: a leftover probe is publishable-empty and removed by the retry."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    probe = output / ".qs-probe-aaaaaaaaaaaaaaaa"
    probe.mkdir()

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not probe.exists()
    assert (output / ".quickscale").is_dir()


def test_f060_retry_cleans_a_stale_staging_dir(tmp_path: Path) -> None:
    """F-060: a leftover owner-marked staging dir is removed by the retry."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not staged.exists()
    assert (output / ".quickscale").is_dir()


def test_f059_in_project_config_retry_cleans_stale_entries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-059: a plain in-project retry cleans stale entries and keeps the YAML."""
    target = tmp_path / "myapp"
    target.mkdir()
    (target / "quickscale.yml").write_text("version: '1'\n")
    (target / ".quickscale").mkdir()
    (target / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()
    staged = target / ".qs-publish-bbbbbbbbbbbbbbbb"
    staged.mkdir()
    (staged / ".qs-owner-cccccccccccc").write_text(_VALID_TOKEN)

    def fake_generate(_config: object, output: Path) -> bool:
        output.mkdir(parents=True, exist_ok=True)
        (output / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", fake_generate)
    monkeypatch.chdir(target)

    result = _generation._check_output_directory(target, None, False)
    assert result is None
    _generation_files._remove_stale_apply_staging(target)
    assert (target / "quickscale.yml").exists()
    assert not (target / ".qs-probe-aaaaaaaaaaaaaaaa").exists()
    assert not staged.exists()


def test_f061_user_lookalike_entries_are_preserved(tmp_path: Path) -> None:
    """F-061: only exact apply-owned names with ownership evidence are removed."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    archive = output / ".qs-publish-archive"
    archive.mkdir()
    (archive / "notes.txt").write_text("user notes\n")
    (archive / ".qs-owner-notes").symlink_to("missing")

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert (archive / "notes.txt").read_text() == "user notes\n"
    assert archive.exists()


def test_f062_retry_quarantine_entry_is_removed(tmp_path: Path) -> None:
    """F-062: an empty retry quarantine is recognized and removed."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    quarantine = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    quarantine.mkdir()

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not quarantine.exists()


def test_f063_empty_markerless_staging_entry_is_removed(tmp_path: Path) -> None:
    """F-063: an empty pre-marker staging directory is recognized and removed."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not staged.exists()


def test_f061_exact_name_user_directory_with_payload_is_preserved(
    tmp_path: Path,
) -> None:
    """F-061: an exact-form directory holding a marker and payload is refused."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    archive = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    archive.mkdir()
    (archive / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)
    (archive / "notes.txt").write_text("user notes\n")

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert (archive / "notes.txt").read_text() == "user notes\n"
    assert archive.exists()


def test_f065_zero_byte_marker_staging_entry_is_removed(tmp_path: Path) -> None:
    """F-065: a marker created before its token write is retryable."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / ".qs-owner-bbbbbbbbbbbb").write_text("")

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not staged.exists()


def test_f066_probe_with_its_empty_children_is_removed(tmp_path: Path) -> None:
    """F-066: an interrupted probe cleanup is retryable."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    probe = output / ".qs-probe-aaaaaaaaaaaaaaaa"
    probe.mkdir()
    (probe / "destination").mkdir()

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not probe.exists()


def test_f066_retry_quarantine_holding_a_probe_shape_is_removed(
    tmp_path: Path,
) -> None:
    """F-066: a probe carried into a retry quarantine keeps its recognised shape."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    quarantine = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    quarantine.mkdir()
    (quarantine / "destination").mkdir()

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not quarantine.exists()


def test_f067_failed_stale_cleanup_refuses_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-067: a stale entry that survives cleanup blocks publication."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)

    failure = _generation_stale._DiscardOutcome(
        False,
        Path(".qs-publish-aaaaaaaaaaaaaaaa"),
        owned=True,
        cause="simulated cleanup failure",
    )
    monkeypatch.setattr(
        _generation_private,
        "_discard_private_directory_status",
        lambda *_args, **_kwargs: failure,
    )
    monkeypatch.setattr(
        _generation_private,
        "_discard_private_directory_at",
        lambda *_args, **_kwargs: failure,
    )

    with pytest.raises(click.ClickException, match="Could not remove"):
        _generation_files._remove_stale_apply_staging(output)

    assert staged.exists()


def test_f067_post_rename_cleanup_failure_refuses_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-067: a quarantine that survives removal refuses publication."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)

    monkeypatch.setattr(
        _generation_tree,
        "remove_tree_at",
        lambda *_args, **_kwargs: None,
    )

    with pytest.raises(click.ClickException, match="Could not remove"):
        _generation_files._remove_stale_apply_staging(output)

    assert list(output.glob(".qs-discard-*"))


def test_f113_cancelled_fifo_creation_leaves_no_private_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-113: a cancelled FIFO creation leaves no private entry behind."""
    backup = tmp_path / "backup"
    backup.mkdir()
    os.mkfifo(backup / "pipe")
    (backup / "pipe").chmod(0o660)
    target = tmp_path / "target"
    target.mkdir()
    real_mkfifo = _generation_private.os.mkfifo

    def mkfifo_then_cancel(path: object, mode: int) -> None:
        real_mkfifo(path, mode)
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_private.os, "mkfifo", mkfifo_then_cancel)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert not (target / "pipe").exists()
    assert stat.S_ISFIFO(os.lstat(backup / "pipe").st_mode)
    leftovers = list(target.glob(".qs-fifo-*"))
    assert len(leftovers) == 1
    _generation_files._remove_stale_apply_staging(target)
    assert not list(target.glob(".qs-fifo-*"))


def test_f001_fifo_cancellation_preserves_an_occupied_temp_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-001: an occupied temporary name is never unlinked before it is owned."""
    backup = tmp_path / "backup"
    backup.mkdir()
    os.mkfifo(backup / "pipe")
    target = tmp_path / "target"
    target.mkdir()
    occupant = target / ".qs-fifo-aaaaaaaaaaaaaaaa"
    occupant.write_text("user notes\n")
    monkeypatch.setattr(
        _generation_private.secrets,
        "token_hex",
        lambda _size: "a" * 16,
    )

    def deny_creation(path: object, mode: int) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_private.os, "mkfifo", deny_creation)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert occupant.read_text() == "user notes\n"
    assert stat.S_ISFIFO(os.lstat(backup / "pipe").st_mode)


@pytest.mark.parametrize("fallback", [False, True])
def test_f002_interrupted_fifo_cleanup_is_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-002: an interruption at the FIFO quarantine move stays retryable."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    interrupted: list[int] = []
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
        real_rename_at = _generation_descriptor._rename_no_replace_at

        def rename_at_then_interrupt(
            dir_fd: int,
            name: str,
            destination_fd: int,
            destination: str,
        ) -> None:
            if name == fifo.name and not interrupted:
                interrupted.append(1)
                raise KeyboardInterrupt
            real_rename_at(dir_fd, name, destination_fd, destination)

        monkeypatch.setattr(
            _generation_descriptor,
            "_rename_no_replace_at",
            rename_at_then_interrupt,
        )
    else:
        real_rename = _generation_rename._rename_no_replace

        def rename_then_interrupt(source: Path, destination: Path) -> None:
            if Path(source).name == fifo.name and not interrupted:
                interrupted.append(1)
                raise KeyboardInterrupt
            real_rename(source, destination)

        monkeypatch.setattr(
            _generation_rename, "_rename_no_replace", rename_then_interrupt
        )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_stale_apply_staging(output)

    assert interrupted
    assert os.path.lexists(fifo)

    monkeypatch.undo()
    _generation_files._remove_stale_apply_staging(output)

    assert not os.path.lexists(fifo)
    assert not list(output.glob(".qs-discard-*"))


def test_f114_user_discard_fifo_is_preserved(tmp_path: Path) -> None:
    """F-114: a user-created discard-named FIFO is not apply-owned."""
    output = tmp_path / "myapp"
    output.mkdir()
    user_fifo = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    os.mkfifo(user_fifo)

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert user_fifo.exists()


def test_f116_cancelled_copy_identity_read_leaves_no_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-116: a cancellation at the copy identity read leaves no stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fstat = _generation_files.os.fstat
    interrupted: list[int] = []

    def fstat_then_interrupt(descriptor: int) -> os.stat_result:
        info = real_fstat(descriptor)
        if stat.S_ISREG(info.st_mode) and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt
        return info

    monkeypatch.setattr(
        _generation_files.os,
        "fstat",
        fstat_then_interrupt,
    )

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert interrupted
    assert not list(target.glob(".qs-publish-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_cancelled_copy_close_is_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation at the private copy's close removes the stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    (target / "foreign.txt").write_text("foreign\n")
    real_close = _generation_files.os.close
    interrupted: list[int] = []

    def close_then_interrupt(descriptor: int) -> None:
        try:
            info = os.fstat(descriptor)
        except OSError:
            real_close(descriptor)
            raise
        if (
            stat.S_ISREG(info.st_mode)
            and list(target.glob(".qs-publish-*/copy"))
            and not interrupted
        ):
            interrupted.append(1)
            real_close(descriptor)
            raise KeyboardInterrupt
        real_close(descriptor)

    monkeypatch.setattr(_generation_files.os, "close", close_then_interrupt)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert interrupted
    assert not list(target.glob(".qs-publish-*"))
    assert (backup / "original.txt").read_text() == "original\n"
    assert (target / "foreign.txt").read_text() == "foreign\n"


def test_f120_cancelled_copy_handoff_is_cleaned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation after the copy returns still discards the stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    (target / "foreign.txt").write_text("foreign\n")
    real_create = _generation_files._create_private_copy

    def create_then_interrupt(
        source: Path,
        parent: Path,
        created: list[object] | None = None,
    ) -> object:
        real_create(source, parent, created)  # type: ignore[arg-type]
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_files,
        "_create_private_copy",
        create_then_interrupt,
    )

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert not list(target.glob(".qs-publish-*"))
    assert (backup / "original.txt").read_text() == "original\n"
    assert (target / "foreign.txt").read_text() == "foreign\n"


def test_f120_copy_left_by_failed_cleanup_is_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a stage that survives a failed cleanup does not block retry."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    (target / "quickscale.yml").write_text("version: '1'\n")
    (target / ".quickscale").mkdir()
    real_close = _generation_files.os.close
    real_remove = _generation_tree.remove_tree_at
    interrupted: list[int] = []

    def close_then_interrupt(descriptor: int) -> None:
        try:
            info = os.fstat(descriptor)
        except OSError:
            real_close(descriptor)
            raise
        if (
            stat.S_ISREG(info.st_mode)
            and list(target.glob(".qs-publish-*/copy"))
            and not interrupted
        ):
            interrupted.append(1)
            real_close(descriptor)
            raise KeyboardInterrupt
        real_close(descriptor)

    monkeypatch.setattr(_generation_files.os, "close", close_then_interrupt)
    monkeypatch.setattr(
        _generation_tree,
        "remove_tree_at",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            click.ClickException("simulated cleanup failure")
        ),
    )

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert interrupted
    assert "Could not remove apply's private restore copy stage" in (
        capsys.readouterr().err
    )
    leftovers = list(target.glob(".qs-discard-*"))
    assert len(leftovers) == 1
    assert _generation._target_is_publishable_empty(target, allow_config=True)
    assert _generation._check_output_directory(target, None, False) is None

    monkeypatch.setattr(_generation_tree, "remove_tree_at", real_remove)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-publish-*"))
    assert not list(target.glob(".qs-discard-*"))
    assert (target / "quickscale.yml").read_text() == "version: '1'\n"
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_copy_cleanup_inspection_failure_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: an inspection error is reported instead of treated as absence."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_lstat = _generation_copy.os.lstat
    interrupted: list[int] = []

    def fail_stage_lstat(path: object) -> os.stat_result:
        candidate = Path(path)  # type: ignore[arg-type]
        if (
            candidate.name.startswith(".qs-publish-")
            and (candidate / "copy").exists()
            and not interrupted
        ):
            interrupted.append(1)
            raise OSError(errno.EIO, "input/output error")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "lstat", fail_stage_lstat)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert interrupted
    assert "Could not remove apply's private restore copy stage" in (
        capsys.readouterr().err
    )
    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"
    assert list(target.glob(".qs-publish-*"))

    monkeypatch.setattr(_generation_copy.os, "lstat", real_lstat)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-publish-*"))


def test_f120_cancelled_copy_unlink_leaves_a_retryable_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation during the copy unlink leaves a retryable stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_unlink = _generation_files.os.unlink

    def interrupt_copy_unlink(path: object, *args: object, **kwargs: object) -> None:
        if Path(path).name == "copy":
            raise KeyboardInterrupt
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_files.os, "unlink", interrupt_copy_unlink)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert (target / "original.txt").read_text() == "original\n"
    leftovers = list(target.glob(".qs-discard-*"))
    assert len(leftovers) == 1
    assert _generation_private._stale_apply_entry(leftovers[0]) is not None
    assert _generation._check_output_directory(target, None, True) is None

    monkeypatch.setattr(_generation_files.os, "unlink", real_unlink)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-publish-*"))
    assert not list(target.glob(".qs-discard-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_copy_stage_foreign_payload_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: foreign payload added to the active stage survives disposal."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_link = _generation_files.os.link
    injected: list[Path] = []

    def link_then_add(
        source: object,
        destination: object,
        *args: object,
        **kwargs: object,
    ) -> None:
        real_link(source, destination, *args, **kwargs)  # type: ignore[arg-type]
        stage = Path(source).parent  # type: ignore[arg-type]
        (stage / "notes.txt").write_text("foreign\n")
        injected.append(stage)

    monkeypatch.setattr(_generation_files.os, "link", link_then_add)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert injected
    assert (injected[0] / "notes.txt").read_text() == "foreign\n"
    assert injected[0].exists()
    assert "Could not remove apply's private restore copy stage" in (
        capsys.readouterr().err
    )
    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"

    _generation_files._remove_stale_apply_staging(target)

    assert injected[0].exists()
    assert (injected[0] / "notes.txt").read_text() == "foreign\n"


def test_f120_copy_unlink_error_is_reported_and_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a real unlink error is reported and the retry removes the stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_unlink = _generation_files.os.unlink
    failed: list[int] = []

    def fail_copy_unlink(path: object, *args: object, **kwargs: object) -> None:
        if Path(path).name == "copy" and "dir_fd" in kwargs and not failed:
            failed.append(1)
            raise OSError(errno.EIO, "input/output error")
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_files.os, "unlink", fail_copy_unlink)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert failed
    error_output = capsys.readouterr().err
    assert "Could not remove apply's private restore copy stage" in error_output
    assert ".qs-discard-" in error_output
    leftovers = list(target.glob(".qs-discard-*"))
    assert len(leftovers) == 1
    assert _generation_private._stale_apply_entry(leftovers[0]) is not None
    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"

    monkeypatch.setattr(_generation_files.os, "unlink", real_unlink)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-discard-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_restrictive_umask_copy_stage_is_disposable(tmp_path: Path) -> None:
    """F-120: a copy stage made under a restrictive umask stays disposable."""
    if os.geteuid() == 0:
        pytest.skip("root can read a 0200 marker")
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    previous = os.umask(0o477)
    try:
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )
    finally:
        os.umask(previous)

    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"
    assert not list(target.glob(".qs-publish-*"))
    assert not list(target.glob(".qs-discard-*"))


def test_f120_post_quarantine_inspection_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a post-quarantine inspection error reports the retained stage."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_lstat = _generation_files.os.lstat
    failed: list[int] = []

    def fail_discard_lstat(path: object) -> os.stat_result:
        if Path(path).name.startswith(".qs-discard-") and not failed:
            failed.append(1)
            raise OSError(errno.EIO, "input/output error")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_files.os, "lstat", fail_discard_lstat)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert failed
    error_output = capsys.readouterr().err
    assert "Could not remove apply's private restore copy stage" in error_output
    assert ".qs-discard-" in error_output
    leftovers = list(target.glob(".qs-discard-*"))
    assert len(leftovers) == 1
    assert _generation_private._stale_apply_entry(leftovers[0]) is not None
    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"

    monkeypatch.setattr(_generation_files.os, "lstat", real_lstat)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-discard-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_interrupted_copy_replacement_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a replacement at the known copy name is preserved on failure."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()

    real_fchmod = _generation_copy.os.fchmod

    def replace_then_fail(descriptor: int, mode: int) -> None:
        stages = list(target.glob(".qs-publish-*"))
        assert stages
        copy = stages[0] / "copy"
        if not copy.exists():
            real_fchmod(descriptor, mode)
            return
        foreign = target / "foreign.txt"
        foreign.write_text("foreign\n")
        os.replace(foreign, copy)
        raise OSError(errno.EIO, "injected copy failure")

    monkeypatch.setattr(_generation_copy.os, "fchmod", replace_then_fail)

    with pytest.raises(OSError, match="injected copy failure"):
        _generation_copy._create_private_copy(source, target)

    stages = list(target.glob(".qs-publish-*"))
    assert len(stages) == 1
    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert not list(stages[0].glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(stages[0]) is None
    assert "the copy was replaced by another file" in capsys.readouterr().err
    assert source.read_text() == "original\n"


def test_f120_copy_cleanup_falls_back_without_dev_fd(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: the fallback binds to the cleanup consumer's admitted descriptor."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    identity = (output.stat().st_dev, output.stat().st_ino)
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda _descriptor: None,
    )
    real_open = _generation_stale_cleanup.os.open
    real_discard = _generation_private._discard_private_directory_at
    opened: list[int] = []
    consumed: list[tuple[int, tuple[int, int]]] = []

    def record_consumer_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path) == output and flags & os.O_DIRECTORY:
            opened.append(descriptor)
        return descriptor

    def record_discard(
        dir_fd: int,
        *args: object,
        **kwargs: object,
    ) -> _generation_stale._DiscardOutcome:
        info = os.fstat(dir_fd)
        consumed.append((dir_fd, (info.st_dev, info.st_ino)))
        return real_discard(dir_fd, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_stale_cleanup.os, "open", record_consumer_open)
    monkeypatch.setattr(
        _generation_private,
        "_discard_private_directory_at",
        record_discard,
    )

    _generation_files._remove_stale_apply_staging(output)

    assert not stage.exists()
    assert opened
    assert consumed
    assert consumed[0][0] == opened[0]
    assert consumed[0][1] == identity


def test_f120_copy_cleanup_fallback_refuses_a_replaced_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: the path fallback refuses a target replaced after admission."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    _write_copy_stage(output)
    identity = (output.stat().st_dev, output.stat().st_ino)
    output.rename(tmp_path / "moved")
    output.mkdir()
    (output / ".quickscale").mkdir()
    replacement = _write_copy_stage(output)
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda _descriptor: None,
    )

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._remove_stale_apply_staging(
            output,
            expected_identity=identity,
        )

    assert replacement.exists()


def test_f120_marker_read_error_reports_the_retained_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a marker read error names the retained stage and its cause."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_read = _generation_files.os.read
    failed: list[int] = []

    def fail_marker_read(descriptor: int, size: int) -> bytes:
        try:
            info = os.fstat(descriptor)
        except OSError:
            return real_read(descriptor, size)
        current = (info.st_dev, info.st_ino)
        for stage in target.glob(".qs-discard-*"):
            for marker in stage.glob(".qs-owner-*"):
                marker_info = marker.lstat()
                if (marker_info.st_dev, marker_info.st_ino) == current and not failed:
                    failed.append(1)
                    raise OSError(errno.EIO, "input/output error")
        return real_read(descriptor, size)

    monkeypatch.setattr(_generation_files.os, "read", fail_marker_read)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert failed
    error_output = capsys.readouterr().err
    assert "Could not read the ownership marker" in error_output
    assert "The retained stage is" in error_output
    leftovers = list(target.glob(".qs-publish-*"))
    assert len(leftovers) == 1
    assert _generation_private._stale_apply_entry(leftovers[0]) is not None

    monkeypatch.setattr(_generation_files.os, "read", real_read)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-publish-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_marker_close_fault_reports_the_retained_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a marker close fault keeps the stage and names it."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    private_copy = _generation_copy._create_private_copy(source, target)
    marker = next(private_copy.root.glob(".qs-owner-*"))
    marker_info = marker.lstat()
    real_close = _generation_copy.os.close

    def fail_marker_close(descriptor: int) -> None:
        try:
            info = os.fstat(descriptor)
        except OSError:
            return real_close(descriptor)
        real_close(descriptor)
        if (info.st_dev, info.st_ino) == (marker_info.st_dev, marker_info.st_ino):
            raise OSError(errno.EIO, "marker close failed")

    monkeypatch.setattr(_generation_copy.os, "close", fail_marker_close)

    assert not _generation_copy._discard_private_copy(private_copy)

    error_output = capsys.readouterr().err
    assert str(private_copy.root) in error_output
    assert "Manual inspection is required." in error_output
    assert private_copy.root.exists()
    assert (private_copy.root / "copy").read_text() == "original\n"

    monkeypatch.setattr(_generation_copy.os, "close", real_close)
    _generation_files._remove_stale_apply_staging(target)

    assert not private_copy.root.exists()


def test_marker_reader_closes_the_descriptor_on_cancellation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cancellation while reading a marker still closes its descriptor."""
    root = tmp_path / "target"
    root.mkdir()
    marker_name = ".qs-owner-bbbbbbbbbbbb"
    marker = root / marker_name
    marker.write_text(_VALID_TOKEN)
    real_open = _generation_stale.os.open
    real_read = _generation_stale.os.read
    opened: list[int] = []

    def record_marker_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path) == marker:
            opened.append(descriptor)
        return descriptor

    def cancel_marker_read(descriptor: int, size: int) -> bytes:
        if descriptor in opened:
            raise KeyboardInterrupt
        return real_read(descriptor, size)

    monkeypatch.setattr(_generation_stale.os, "open", record_marker_open)
    monkeypatch.setattr(_generation_stale.os, "read", cancel_marker_read)

    with pytest.raises(KeyboardInterrupt):
        _generation_stale._read_owner_marker_strict(root, marker_name)

    assert opened
    with pytest.raises(OSError):
        os.fstat(opened[0])


def test_f120_failed_marker_release_keeps_foreign_copy_out_of_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a failed marker unlink still keeps a known-foreign copy out."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_copy.os.fchmod
    real_unlink = _generation_copy.os.unlink
    denied: list[int] = []

    def replace_then_fail(descriptor: int, mode: int) -> None:
        stages = list(target.glob(".qs-publish-*"))
        assert stages
        copy = stages[0] / "copy"
        if not copy.exists():
            real_fchmod(descriptor, mode)
            return
        foreign = target / "foreign.txt"
        foreign.write_text("foreign\n")
        os.replace(foreign, copy)
        raise OSError(errno.EIO, "injected copy failure")

    def deny_marker_unlink(path: object, *args: object, **kwargs: object) -> None:
        if Path(path).name.startswith(".qs-owner-") and not denied:
            denied.append(1)
            raise OSError(errno.EIO, "marker unlink failed")
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "fchmod", replace_then_fail)
    monkeypatch.setattr(_generation_copy.os, "unlink", deny_marker_unlink)

    with pytest.raises(OSError, match="injected copy failure"):
        _generation_copy._create_private_copy(source, target)

    assert denied
    stages = list(target.glob(".qs-publish-*"))
    assert len(stages) == 1
    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert _generation_private._stale_apply_entry(stages[0]) is None

    monkeypatch.setattr(_generation_copy.os, "unlink", real_unlink)
    _generation_files._remove_stale_apply_staging(target)

    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert source.read_text() == "original\n"


@pytest.mark.parametrize("stage_listed_first", [False, True])
def test_f120_copy_cleanup_fallback_preserves_a_successor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    stage_listed_first: bool,
) -> None:
    """F-120: the fallback disposes only the opened target, never a successor.

    Directory listing order is filesystem-defined, so it is pinned here: when
    the stage is listed before ``.quickscale`` the per-entry identity check
    must fail closed after the replacement; when it is listed last the sweep
    completes.  Either way the successor's stage survives.
    """
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    _write_copy_stage(output)
    identity = (output.stat().st_dev, output.stat().st_ino)
    moved = tmp_path / "moved"
    real_classify = _generation_private._stale_apply_entry
    replaced: list[int] = []

    def classify_then_replace(entry: Path) -> object:
        recognised = real_classify(entry)
        if recognised is not None and not replaced:
            replaced.append(1)
            output.rename(moved)
            output.mkdir()
            (output / ".quickscale").mkdir()
            _write_copy_stage(output)
        return recognised

    monkeypatch.setattr(
        _generation_private,
        "_stale_apply_entry",
        classify_then_replace,
    )
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda _descriptor: None,
    )
    real_listdir = os.listdir

    def ordered_listdir(path: int | str | os.PathLike[str]) -> list[str]:
        names = real_listdir(path)
        return sorted(
            names,
            key=lambda name: name.startswith(".qs-publish-") != stage_listed_first,
        )

    monkeypatch.setattr(_generation_stale_cleanup.os, "listdir", ordered_listdir)

    if stage_listed_first:
        with pytest.raises(click.ClickException, match="apply target changed"):
            _generation_files._remove_stale_apply_staging(
                output,
                expected_identity=identity,
            )
    else:
        _generation_files._remove_stale_apply_staging(
            output,
            expected_identity=identity,
        )

    assert replaced
    assert not list(moved.glob(".qs-publish-*"))
    successor = list(output.glob(".qs-publish-*"))
    assert len(successor) == 1
    assert (successor[0] / "copy").read_text() == "original\n"
    assert moved.is_dir()


def test_f120_fallback_marker_close_fault_reports_the_retained_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a fallback marker close fault keeps the stage and names it."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    marker = next(stage.glob(".qs-owner-*"))
    real_open = _generation_stale.os.open
    real_close = _generation_stale.os.close
    relative_marker_fds: set[int] = set()
    failed: list[int] = []

    def record_marker_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if kwargs.get("dir_fd") is not None and Path(path).name == marker.name:
            relative_marker_fds.add(descriptor)
        return descriptor

    def fail_marker_close(descriptor: int) -> None:
        is_relative_marker = descriptor in relative_marker_fds
        relative_marker_fds.discard(descriptor)
        real_close(descriptor)
        if not failed and is_relative_marker:
            failed.append(1)
            raise OSError(errno.EIO, "marker close fault")

    monkeypatch.setattr(_generation_stale.os, "open", record_marker_open)
    monkeypatch.setattr(_generation_stale.os, "close", fail_marker_close)
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda _descriptor: None,
    )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert failed
    message = str(error.value)
    assert str(stage) in message
    assert "Re-run 'quickscale apply' to remove it." in message
    assert stage.exists()
    assert (stage / "copy").read_text() == "original\n"


def test_f120_foreign_copy_after_link_survives_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a copy replaced after the link is preserved after marker release."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_link = _generation_files.os.link
    replaced: list[Path] = []

    def link_then_replace(
        source: object,
        destination: object,
        *args: object,
        **kwargs: object,
    ) -> None:
        real_link(source, destination, *args, **kwargs)  # type: ignore[arg-type]
        stage = Path(source).parent  # type: ignore[arg-type]
        if not replaced:
            foreign = target / "foreign.txt"
            foreign.write_text("foreign\n")
            os.replace(foreign, stage / "copy")
            replaced.append(stage)

    monkeypatch.setattr(_generation_files.os, "link", link_then_replace)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert replaced
    stage = replaced[0]
    assert (stage / "copy").read_text() == "foreign\n"
    assert not list(stage.glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(stage) is None
    assert "Could not remove apply's private restore copy stage" in (
        capsys.readouterr().err
    )
    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"

    _generation_files._remove_stale_apply_staging(target)

    assert (stage / "copy").read_text() == "foreign\n"
    assert (backup / "original.txt").read_text() == "original\n"


@pytest.mark.skipif(
    _generation_descriptor._RENAMEAT2 is None
    and _generation_descriptor._RENAMEATX_NP is None,
    reason="no descriptor-relative no-replace rename on this host",
)
def test_f120_descriptor_rename_refuses_an_occupied_destination(
    tmp_path: Path,
) -> None:
    """F-120: the fallback rename refuses an occupied destination."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "ours.txt").write_text("ours\n")
    destination = tmp_path / "destination"
    destination.mkdir()
    (destination / "theirs.txt").write_text("theirs\n")
    dir_fd = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(FileExistsError):
            _generation_private._rename_no_replace_at(
                dir_fd,
                "source",
                dir_fd,
                "destination",
            )
        assert (source / "ours.txt").read_text() == "ours\n"
        assert (destination / "theirs.txt").read_text() == "theirs\n"
        _generation_private._rename_no_replace_at(
            dir_fd,
            "source",
            dir_fd,
            "moved",
        )
        assert (tmp_path / "moved" / "ours.txt").read_text() == "ours\n"
    finally:
        os.close(dir_fd)


def test_f120_fallback_put_back_preserves_an_occupied_name(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a refused put-back leaves the foreign entry and the quarantine."""
    output = tmp_path / "myapp"
    output.mkdir()
    stage = _write_copy_stage(output)
    marker = next(stage.glob(".qs-owner-*"))
    token = marker.read_text()
    identity = (stage.stat().st_dev, stage.stat().st_ino)
    dir_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
    real_open = _generation_private.os.open

    def fail_quarantine_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path).name.startswith(".qs-discard-"):
            (output / stage.name).mkdir()
            raise OSError(errno.EIO, "input/output error")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_private.os, "open", fail_quarantine_open)
    try:
        outcome = _generation_private._discard_private_directory_at(
            dir_fd,
            stage.name,
            "copy_stage",
            marker.name,
            token,
            identity,
        )
    finally:
        os.close(dir_fd)

    assert not outcome.removed
    assert outcome.owned
    assert outcome.uncertain
    assert outcome.retained is not None
    assert outcome.retained.name.startswith(".qs-discard-")
    assert "Could not put back" in (outcome.cause or "")
    assert (output / stage.name).is_dir()
    assert not list((output / stage.name).iterdir())
    quarantines = list(output.glob(".qs-discard-*"))
    assert len(quarantines) == 1
    assert (quarantines[0] / "copy").read_text() == "original\n"


def test_f120_quarantine_rename_error_reports_the_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a quarantine rename error names the stage and its cause."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_rename = _generation_rename._rename_no_replace

    def fail_quarantine(source: Path, destination: Path) -> None:
        if Path(source).name.startswith(".qs-publish-"):
            raise OSError(errno.EIO, "input/output error")
        real_rename(source, destination)

    monkeypatch.setattr(
        _generation_rename,
        "_rename_no_replace",
        fail_quarantine,
    )

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert (target / "original.txt").read_text() == "original\n"
    assert (backup / "original.txt").read_text() == "original\n"
    error_output = capsys.readouterr().err
    assert "Could not quarantine apply-owned staging" in error_output
    assert ".qs-publish-" in error_output
    assert "input/output error" in error_output
    assert list(target.glob(".qs-publish-*"))


def test_f120_occupied_copy_name_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: an occupied new-stage copy name is preserved, not deleted."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_create = _generation_copy._create_private_directory

    def create_with_occupant(parent: Path) -> tuple[Path, str, str]:
        root, marker, token = real_create(parent)
        (root / "copy").write_text("foreign\n")
        return root, marker, token

    monkeypatch.setattr(
        _generation_copy,
        "_create_private_directory",
        create_with_occupant,
    )

    with pytest.raises(FileExistsError):
        _generation_copy._create_private_copy(source, target)

    stages = list(target.glob(".qs-publish-*"))
    assert len(stages) == 1
    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert not list(stages[0].glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(stages[0]) is None

    _generation_files._remove_stale_apply_staging(target)

    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert source.read_text() == "original\n"


def test_f120_failed_creation_retained_quarantine_releases_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a refused put-back after failed creation releases the marker."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_copy.os.fchmod
    real_quarantine = _generation_discard._quarantine_stage
    retained: list[Path] = []

    def fail_copy_fchmod(descriptor: int, mode: int) -> None:
        if list(target.glob(".qs-publish-*/copy")):
            raise OSError(errno.EIO, "injected copy failure")
        real_fchmod(descriptor, mode)

    def quarantine_then_occupy(root: Path) -> Path:
        quarantine = real_quarantine(root)
        foreign = target / "foreign.txt"
        foreign.write_text("foreign\n")
        os.replace(foreign, quarantine / "copy")
        occupant = root
        occupant.mkdir()
        (occupant / "notes.txt").write_text("occupant\n")
        retained.append(quarantine)
        return quarantine

    monkeypatch.setattr(_generation_copy.os, "fchmod", fail_copy_fchmod)
    monkeypatch.setattr(
        _generation_discard,
        "_quarantine_stage",
        quarantine_then_occupy,
    )

    with pytest.raises(OSError, match="injected copy failure"):
        _generation_copy._create_private_copy(source, target)

    assert retained
    quarantine = retained[0]
    assert (quarantine / "copy").read_text() == "foreign\n"
    assert not list(quarantine.glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(quarantine) is None
    assert "the stage was retained" in capsys.readouterr().err
    assert (target / source.name).exists() is False

    _generation_files._remove_stale_apply_staging(target)

    assert (quarantine / "copy").read_text() == "foreign\n"
    assert source.read_text() == "original\n"


def test_f120_failed_creation_quarantine_open_error_reports_retained_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a failed creation names the quarantine and keeps its marker."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_copy.os.fchmod
    real_quarantine = _generation_discard._quarantine_stage
    real_open = _generation_private.os.open
    retained: list[Path] = []
    occupant: list[Path] = []

    def fail_copy_fchmod(descriptor: int, mode: int) -> None:
        if list(target.glob(".qs-publish-*/copy")):
            raise OSError(errno.EIO, "injected copy failure")
        real_fchmod(descriptor, mode)

    def quarantine_then_occupy(root: Path) -> Path:
        quarantine = real_quarantine(root)
        root.mkdir()
        (root / "notes.txt").write_text("occupant\n")
        retained.append(quarantine)
        occupant.append(root)
        return quarantine

    def fail_quarantine_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path).name.startswith(".qs-discard-"):
            raise OSError(errno.EIO, "input/output error")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "fchmod", fail_copy_fchmod)
    monkeypatch.setattr(
        _generation_discard,
        "_quarantine_stage",
        quarantine_then_occupy,
    )
    monkeypatch.setattr(_generation_private.os, "open", fail_quarantine_open)

    with pytest.raises(OSError, match="injected copy failure"):
        _generation_copy._create_private_copy(source, target)

    assert retained and occupant
    quarantine = retained[0]
    error_output = capsys.readouterr().err
    assert str(quarantine) in error_output
    assert "The retained stage is" in error_output
    assert "Re-run 'quickscale apply' to remove it." in error_output
    assert list(quarantine.glob(".qs-owner-*"))
    assert (occupant[0] / "notes.txt").read_text() == "occupant\n"

    monkeypatch.setattr(_generation_copy.os, "fchmod", real_fchmod)
    monkeypatch.setattr(_generation_discard, "_quarantine_stage", real_quarantine)
    monkeypatch.setattr(_generation_private.os, "open", real_open)

    _generation_files._remove_stale_apply_staging(target)

    assert not quarantine.exists()
    assert (occupant[0] / "notes.txt").read_text() == "occupant\n"
    assert source.read_text() == "original\n"


def test_f120_shape_proof_inspection_error_keeps_marker_for_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a one-shot shape-proof error keeps the marker for ordinary retry."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_lstat = _generation_files.os.lstat
    failed: list[int] = []

    def fail_copy_lstat(path: object) -> os.stat_result:
        candidate = Path(path)  # type: ignore[arg-type]
        if (
            candidate.name == "copy"
            and candidate.parent.name.startswith(".qs-discard-")
            and not failed
        ):
            failed.append(1)
            raise OSError(errno.EIO, "input/output error")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_files.os, "lstat", fail_copy_lstat)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert failed
    error_output = capsys.readouterr().err
    assert "Could not remove apply's private restore copy stage" in error_output
    assert "Could not inspect the staged entry at" in error_output
    stages = list(target.glob(".qs-publish-*")) + list(target.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert list(stages[0].glob(".qs-owner-*"))
    assert (target / "original.txt").read_text() == "original\n"

    monkeypatch.setattr(_generation_files.os, "lstat", real_lstat)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-publish-*"))
    assert not list(target.glob(".qs-discard-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_quarantine_open_error_after_foreign_replacement_revokes_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a replaced payload behind a failed quarantine open is excluded."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fchmod = _generation_copy.os.fchmod
    real_quarantine = _generation_discard._quarantine_stage
    real_open = _generation_private.os.open
    retained: list[Path] = []
    occupant: list[Path] = []

    def fail_copy_fchmod(descriptor: int, mode: int) -> None:
        if list(target.glob(".qs-publish-*/copy")):
            raise OSError(errno.EIO, "injected copy failure")
        real_fchmod(descriptor, mode)

    def quarantine_then_replace(root: Path) -> Path:
        quarantine = real_quarantine(root)
        foreign = target / "foreign.txt"
        foreign.write_text("foreign\n")
        os.replace(foreign, quarantine / "copy")
        root.mkdir()
        (root / "notes.txt").write_text("occupant\n")
        retained.append(quarantine)
        occupant.append(root)
        return quarantine

    def fail_quarantine_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path).name.startswith(".qs-discard-"):
            raise OSError(errno.EIO, "input/output error")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "fchmod", fail_copy_fchmod)
    monkeypatch.setattr(
        _generation_discard,
        "_quarantine_stage",
        quarantine_then_replace,
    )
    monkeypatch.setattr(_generation_private.os, "open", fail_quarantine_open)

    with pytest.raises(OSError, match="injected copy failure"):
        _generation_copy._create_private_copy(source, target)

    assert retained and occupant
    quarantine = retained[0]
    error_output = capsys.readouterr().err
    assert str(quarantine) in error_output
    assert "Manual inspection is required." in error_output
    assert not list(quarantine.glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(quarantine) is None
    assert (quarantine / "copy").read_text() == "foreign\n"
    assert (occupant[0] / "notes.txt").read_text() == "occupant\n"

    monkeypatch.setattr(_generation_copy.os, "fchmod", real_fchmod)
    monkeypatch.setattr(_generation_discard, "_quarantine_stage", real_quarantine)
    monkeypatch.setattr(_generation_private.os, "open", real_open)

    _generation_files._remove_stale_apply_staging(target)

    assert (quarantine / "copy").read_text() == "foreign\n"
    assert (occupant[0] / "notes.txt").read_text() == "occupant\n"
    assert source.read_text() == "original\n"


def test_f120_failed_creation_without_copy_identity_preserves_payload(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a copy whose inode is never established is never deleted."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_fstat = _generation_copy.os.fstat
    failed: list[int] = []

    def fail_copy_fstat(descriptor: int) -> os.stat_result:
        info = real_fstat(descriptor)
        stages = list(target.glob(".qs-publish-*"))
        if stat.S_ISREG(info.st_mode) and stages and not failed:
            failed.append(1)
            foreign = target / "foreign.txt"
            foreign.write_text("foreign\n")
            os.replace(foreign, stages[0] / "copy")
            raise OSError(errno.EIO, "injected fstat failure")
        return info

    monkeypatch.setattr(_generation_copy.os, "fstat", fail_copy_fstat)

    with pytest.raises(OSError, match="injected fstat failure"):
        _generation_copy._create_private_copy(source, target)

    assert failed
    stages = list(target.glob(".qs-publish-*"))
    assert len(stages) == 1
    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert not list(stages[0].glob(".qs-owner-*"))
    assert _generation_private._stale_apply_entry(stages[0]) is None
    assert "Manual inspection is required." in capsys.readouterr().err
    assert source.read_text() == "original\n"

    monkeypatch.setattr(_generation_copy.os, "fstat", real_fstat)
    _generation_files._remove_stale_apply_staging(target)

    assert (stages[0] / "copy").read_text() == "foreign\n"
    assert source.read_text() == "original\n"


def test_f120_marker_release_inspection_fault_is_not_reported_as_released(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a marker read fault excludes the stage instead of faking release."""
    stage = _write_copy_stage(tmp_path)
    marker = stage / ".qs-owner-bbbbbbbbbbbb"
    foreign = tmp_path / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, stage / "copy")
    real_lstat = _generation_copy.os.lstat
    real_unlink = _generation_copy.os.unlink
    real_rename = _generation_copy.os.rename
    real_open = _generation_copy.os.open
    real_chmod = _generation_copy.os.chmod

    def fail_marker_lstat(path: object) -> os.stat_result:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker lstat failed")
        return real_lstat(path)

    def fail_marker_unlink(path: object, *args: object, **kwargs: object) -> None:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker unlink failed")
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    def fail_marker_rename(source: object, destination: object) -> None:
        if Path(source).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker rename failed")
        real_rename(source, destination)

    def fail_marker_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker open failed")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    def fail_marker_chmod(path: object, mode: int) -> None:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker chmod failed")
        real_chmod(path, mode)

    monkeypatch.setattr(_generation_copy.os, "lstat", fail_marker_lstat)
    monkeypatch.setattr(_generation_copy.os, "unlink", fail_marker_unlink)
    monkeypatch.setattr(_generation_copy.os, "rename", fail_marker_rename)
    monkeypatch.setattr(_generation_copy.os, "open", fail_marker_open)
    monkeypatch.setattr(_generation_copy.os, "chmod", fail_marker_chmod)

    _generation_copy._report_stage_outcome(
        _generation_stale._DiscardOutcome(
            False,
            stage,
            owned=False,
            cause="the copy was foreign",
        ),
        marker_name=marker.name,
        token=_VALID_TOKEN,
    )
    error_output = capsys.readouterr().err
    assert "could not be revoked" in error_output
    assert "Could not inspect the ownership marker" in error_output
    assert "ownership marker was released" not in error_output
    assert marker.exists()
    assert not list(stage.glob(".qs-retained-*"))

    monkeypatch.setattr(_generation_copy.os, "lstat", real_lstat)
    monkeypatch.setattr(_generation_copy.os, "unlink", real_unlink)
    monkeypatch.setattr(_generation_copy.os, "rename", real_rename)
    monkeypatch.setattr(_generation_copy.os, "open", real_open)
    monkeypatch.setattr(_generation_copy.os, "chmod", real_chmod)

    with pytest.raises(click.ClickException, match="Manual inspection"):
        _generation_files._remove_stale_apply_staging(tmp_path)

    assert (stage / "copy").read_text() == "foreign\n"
    assert not list(stage.glob(".qs-owner-*"))


def test_f120_discard_root_inspection_fault_after_replacement_revokes_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a root inspection fault still excludes a replaced payload."""
    target = tmp_path / "target"
    target.mkdir()
    stage = _write_copy_stage(target)
    copy_path = stage / "copy"
    copy_info = copy_path.lstat()
    root_info = stage.lstat()
    private_copy = _generation_copy._PrivateCopy(
        stage,
        copy_path,
        (copy_info.st_dev, copy_info.st_ino),
        ".qs-owner-bbbbbbbbbbbb",
        _VALID_TOKEN,
        (root_info.st_dev, root_info.st_ino),
    )
    foreign = target / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, copy_path)
    real_lstat = _generation_copy.os.lstat
    failed: list[int] = []

    def fail_root_lstat(path: object) -> os.stat_result:
        candidate = Path(path)  # type: ignore[arg-type]
        if candidate == stage and not failed:
            failed.append(1)
            raise OSError(errno.EIO, "input/output error")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "lstat", fail_root_lstat)

    assert not _generation_copy._discard_private_copy(private_copy)

    assert failed
    error_output = capsys.readouterr().err
    assert "Manual inspection is required." in error_output
    assert not list(stage.glob(".qs-owner-*"))
    assert (stage / "copy").read_text() == "foreign\n"

    monkeypatch.setattr(_generation_copy.os, "lstat", real_lstat)
    _generation_files._remove_stale_apply_staging(target)

    assert (stage / "copy").read_text() == "foreign\n"


def test_f120_pre_quarantine_marker_fault_after_replacement_keeps_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: an unproven pre-quarantine fault keeps the stage for retry."""
    target = tmp_path / "target"
    target.mkdir()
    stage = _write_copy_stage(target)
    copy_path = stage / "copy"
    copy_info = copy_path.lstat()
    root_info = stage.lstat()
    private_copy = _generation_copy._PrivateCopy(
        stage,
        copy_path,
        (copy_info.st_dev, copy_info.st_ino),
        ".qs-owner-bbbbbbbbbbbb",
        _VALID_TOKEN,
        (root_info.st_dev, root_info.st_ino),
    )
    foreign = target / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, copy_path)
    real_lstat = _generation_copy.os.lstat

    def fail_marker_lstat(path: object) -> os.stat_result:
        if Path(path).name.startswith(".qs-owner-"):
            raise OSError(errno.EIO, "marker lstat failed")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "lstat", fail_marker_lstat)

    assert not _generation_copy._discard_private_copy(private_copy)

    error_output = capsys.readouterr().err
    assert "Manual inspection is required." in error_output
    assert list(stage.glob(".qs-owner-*"))
    assert (stage / "copy").read_text() == "foreign\n"

    monkeypatch.setattr(_generation_copy.os, "lstat", real_lstat)
    with pytest.raises(click.ClickException, match="Manual inspection"):
        _generation_files._remove_stale_apply_staging(target)

    assert (stage / "copy").read_text() == "foreign\n"


def test_f120_plain_retry_cleans_an_owned_stage_before_refusal(
    tmp_path: Path,
) -> None:
    """F-120: a plain retry removes an owned stage, then still refuses."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    (output / "original.txt").write_text("original\n")
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)

    with pytest.raises(click.Abort):
        _generation._check_output_directory(output, None, False)

    assert not stage.exists()
    assert (output / "original.txt").read_text() == "original\n"
    assert _generation._check_output_directory(output, None, True) is None


def test_f120_plain_retry_reports_a_stage_inspection_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a plain retry names a retained stage it cannot inspect."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    (output / "original.txt").write_text("original\n")
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    real_lstat = _generation_files.os.lstat
    failed: list[int] = []

    def fail_stage_lstat(path: object) -> os.stat_result:
        candidate = Path(path)  # type: ignore[arg-type]
        if candidate.name == stage.name and not failed:
            failed.append(1)
            raise OSError(errno.EIO, "input/output error")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_files.os, "lstat", fail_stage_lstat)

    with pytest.raises(
        click.ClickException,
        match="Could not inspect apply-owned staging",
    ):
        _generation._check_output_directory(output, None, False)

    assert failed
    assert stage.exists()
    assert (output / "original.txt").read_text() == "original\n"


def test_f120_descriptor_alias_is_not_reported(
    tmp_path: Path,
) -> None:
    """F-120: a retained stage is named by its operator path, not /dev/fd."""
    if not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    dir_fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
    bound_entry = Path(f"/dev/fd/{dir_fd}") / stage.name

    def alias_outcome(*_args: object, **_kwargs: object) -> object:
        return _generation_stale._DiscardOutcome(
            False,
            bound_entry,
            owned=True,
            cause=(
                "Could not inspect apply-owned staging at "
                f"{bound_entry}: input/output error"
            ),
        )

    try:
        with pytest.raises(click.ClickException) as error:
            _generation_stale_cleanup._remove_stale_entry(
                dir_fd,
                output,
                bound_entry,
                False,
                _generation_private._stale_apply_entry,
                alias_outcome,
                lambda *_args, **_kwargs: _generation_stale._DiscardOutcome(True),
                lambda *_args, **_kwargs: True,
                None,
                _generation_private._stale_shape_still_matches,
            )
    finally:
        os.close(dir_fd)

    message = str(error.value)
    assert str(output / stage.name) in message
    assert "/dev/fd/" not in message
    assert stage.exists()


def test_f120_same_shape_replacement_is_excluded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a same-shape copy replacement is preserved and excluded."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    real_classify = _generation_private._stale_apply_entry
    replaced: list[int] = []

    def classify_then_replace(entry: Path) -> object:
        recognised = real_classify(entry)
        if recognised is not None and not replaced:
            replaced.append(1)
            foreign = output / "foreign.txt"
            foreign.write_text("foreign\n")
            os.replace(foreign, stage / "copy")
        return recognised

    monkeypatch.setattr(
        _generation_private,
        "_stale_apply_entry",
        classify_then_replace,
    )

    with pytest.raises(click.ClickException, match="Manual inspection"):
        _generation_files._remove_stale_apply_staging(output)

    assert replaced
    assert (stage / "copy").read_text() == "foreign\n"
    assert not list(stage.glob(".qs-owner-*"))

    monkeypatch.setattr(_generation_private, "_stale_apply_entry", real_classify)
    _generation_files._remove_stale_apply_staging(output)

    assert (stage / "copy").read_text() == "foreign\n"
    assert stage.exists()


def test_f120_symlinked_target_is_refused_before_cleanup(tmp_path: Path) -> None:
    """F-120: a symlinked target is refused before any lock or probe write."""
    referent = tmp_path / "referent"
    referent.mkdir()
    (referent / "quickscale.yml").write_text("version: '1'\n")
    (referent / ".quickscale").mkdir()
    stage = _write_copy_stage(referent)
    link = tmp_path / "myapp"
    link.symlink_to(referent, target_is_directory=True)

    with pytest.raises(click.ClickException, match="symbolic link"):
        _generation._check_output_directory(link, None, False)

    assert stage.exists()
    assert list(referent.glob(".qs-publish-*"))
    assert not (referent / ".quickscale" / "state.lock").exists()


def test_stale_unrecorded_copy_stage_is_preserved(tmp_path: Path) -> None:
    """A copy stage without a recorded inode is not a removable stage."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)
    (stage / "copy").write_text("foreign\n")

    assert _generation_private._stale_apply_entry(stage) is None
    _generation_files._remove_stale_apply_staging(output)

    assert (stage / "copy").read_text() == "foreign\n"
    assert stage.exists()


def test_f120_quarantine_rename_error_after_replacement_requires_manual(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a rename fault proves a replaced payload before retry advice."""
    target = tmp_path / "target"
    target.mkdir()
    stage = _write_copy_stage(target)
    copy_info = (stage / "copy").lstat()
    root_info = stage.lstat()
    private_copy = _generation_copy._PrivateCopy(
        stage,
        stage / "copy",
        (copy_info.st_dev, copy_info.st_ino),
        ".qs-owner-bbbbbbbbbbbb",
        _VALID_TOKEN,
        (root_info.st_dev, root_info.st_ino),
    )
    real_quarantine = _generation_discard._quarantine_stage

    def replace_then_fail(root: Path) -> Path:
        foreign = target / "foreign.txt"
        foreign.write_text("foreign\n")
        os.replace(foreign, stage / "copy")
        raise click.ClickException("Could not quarantine apply-owned staging")

    monkeypatch.setattr(
        _generation_discard,
        "_quarantine_stage",
        replace_then_fail,
    )

    assert not _generation_copy._discard_private_copy(private_copy)

    error_output = capsys.readouterr().err
    assert "Could not quarantine apply-owned staging" in error_output
    assert "Manual inspection is required." in error_output
    assert not list(stage.glob(".qs-owner-*"))
    assert (stage / "copy").read_text() == "foreign\n"

    monkeypatch.setattr(_generation_discard, "_quarantine_stage", real_quarantine)
    _generation_files._remove_stale_apply_staging(target)

    assert (stage / "copy").read_text() == "foreign\n"


def test_f120_symlinked_state_directory_is_refused(tmp_path: Path) -> None:
    """F-120: a symlinked .quickscale is refused before any lock or probe write."""
    referent = tmp_path / "state"
    referent.mkdir()
    (referent / "canary.txt").write_text("canary\n")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    (output / "original.txt").write_text("original\n")
    (output / ".quickscale").symlink_to(referent, target_is_directory=True)
    stage = _write_copy_stage(output)

    with pytest.raises(
        click.ClickException,
        match="state directory is a symbolic link",
    ):
        _generation._check_output_directory(output, None, False)

    assert stage.exists()
    assert (referent / "canary.txt").read_text() == "canary\n"
    assert not (referent / "state.lock").exists()


def test_f120_retained_quarantine_revocation_targets_the_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: revocation follows the quarantine when put-back is refused."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    identity = (output.stat().st_dev, output.stat().st_ino)
    foreign = output / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, stage / "copy")
    real_quarantine = _generation_descriptor._quarantine_name_at
    real_open = _generation_stale_cleanup.os.open
    real_revoke = _generation_stale_cleanup._revoke_marker_at
    occupant: list[Path] = []
    opened: list[int] = []
    consumed: list[tuple[int, tuple[int, int]]] = []
    revoked: list[tuple[int, tuple[int, int]]] = []

    def record_consumer_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path) == output and flags & os.O_DIRECTORY:
            opened.append(descriptor)
        return descriptor

    def quarantine_and_occupy(dir_fd: int, name: str) -> str:
        info = os.fstat(dir_fd)
        consumed.append((dir_fd, (info.st_dev, info.st_ino)))
        quarantine = real_quarantine(dir_fd, name)
        os.mkdir(name, dir_fd=dir_fd)
        occupant_fd = os.open(
            name,
            os.O_RDONLY | os.O_DIRECTORY,
            dir_fd=dir_fd,
        )
        try:
            notes_fd = os.open(
                "notes.txt",
                os.O_CREAT | os.O_WRONLY,
                0o600,
                dir_fd=occupant_fd,
            )
            try:
                os.write(notes_fd, b"occupant\n")
            finally:
                os.close(notes_fd)
        finally:
            os.close(occupant_fd)
        occupant.append(output / name)
        return quarantine

    def record_revoke(
        dir_fd: int,
        *args: object,
        **kwargs: object,
    ) -> str | None:
        info = os.fstat(dir_fd)
        revoked.append((dir_fd, (info.st_dev, info.st_ino)))
        return real_revoke(dir_fd, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(
        _generation_descriptor,
        "_quarantine_name_at",
        quarantine_and_occupy,
    )
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda _descriptor: None,
    )
    monkeypatch.setattr(_generation_stale_cleanup.os, "open", record_consumer_open)
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_revoke_marker_at",
        record_revoke,
    )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert occupant
    assert opened
    assert consumed == [(opened[0], identity)]
    assert revoked == [(opened[0], identity)]
    message = str(error.value)
    quarantines = list(output.glob(".qs-discard-*"))
    assert len(quarantines) == 1
    assert str(quarantines[0]) in message
    assert "its ownership marker was released" in message
    assert not list(quarantines[0].glob(".qs-owner-*"))
    assert (quarantines[0] / "copy").read_text() == "foreign\n"
    assert (occupant[0] / "notes.txt").read_text() == "occupant\n"


def test_f120_alias_revocation_targets_the_opened_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: revocation follows the descriptor when the display path is replaced."""
    if not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    marker_name = next(stage.glob(".qs-owner-*")).name
    foreign = output / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, stage / "copy")
    real_quarantine = _generation_discard._quarantine_stage
    moved = tmp_path / "moved"
    quarantines: list[Path] = []

    def quarantine_then_replace_output(root: Path) -> Path:
        quarantine = real_quarantine(root)
        quarantines.append(quarantine)
        root.mkdir()
        (root / "notes.txt").write_text("occupant\n")
        output.rename(moved)
        output.mkdir()
        decoy = output / quarantine.name
        decoy.mkdir()
        (decoy / marker_name).write_text(_VALID_TOKEN)
        (decoy / "copy").write_text("decoy\n")
        return quarantine

    monkeypatch.setattr(
        _generation_discard,
        "_quarantine_stage",
        quarantine_then_replace_output,
    )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert quarantines
    message = str(error.value)
    assert str(output / quarantines[0].name) in message
    assert "its ownership marker was released" in message
    assert not list((moved / quarantines[0].name).glob(".qs-owner-*"))
    assert (moved / quarantines[0].name / "copy").read_text() == "foreign\n"
    assert (output / quarantines[0].name / marker_name).read_text() == _VALID_TOKEN
    assert (output / quarantines[0].name / "copy").read_text() == "decoy\n"
    assert (moved / stage.name / "notes.txt").read_text() == "occupant\n"


def test_f120_foreign_marker_stage_is_reported(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a vanished or foreign marker still names the retained stage."""
    target = tmp_path / "target"
    target.mkdir()
    stage = _write_copy_stage(target)
    copy_info = (stage / "copy").lstat()
    root_info = stage.lstat()
    private_copy = _generation_copy._PrivateCopy(
        stage,
        stage / "copy",
        (copy_info.st_dev, copy_info.st_ino),
        ".qs-owner-bbbbbbbbbbbb",
        _VALID_TOKEN,
        (root_info.st_dev, root_info.st_ino),
    )
    next(stage.glob(".qs-owner-*")).unlink()

    assert not _generation_copy._discard_private_copy(private_copy)

    error_output = capsys.readouterr().err
    assert str(stage) in error_output
    assert "Manual inspection is required." in error_output
    assert (stage / "copy").read_text() == "original\n"


def test_f120_short_identity_record_is_not_advertised_as_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a short but parseable inode record is not retry proof."""
    source = tmp_path / "original.txt"
    source.write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_write = _generation_copy.os.write

    def short_write(descriptor: int, data: bytes) -> int:
        if b"\n" in data and len(data) > 2:
            return real_write(descriptor, data[:-1])
        return real_write(descriptor, data)

    monkeypatch.setattr(_generation_copy.os, "write", short_write)
    private_copy = _generation_copy._create_private_copy(source, target)
    monkeypatch.setattr(_generation_copy.os, "write", real_write)

    assert not _generation_copy._copy_proof_persisted(
        private_copy.root,
        private_copy.marker_name,
    )
    _generation_copy._report_stage_outcome(
        _generation_stale._DiscardOutcome(
            False,
            private_copy.root,
            owned=True,
            cause="simulated cleanup failure",
        ),
        marker_name=private_copy.marker_name,
        token=private_copy.token,
    )

    error_output = capsys.readouterr().err
    assert "Manual inspection is required." in error_output
    assert "Re-run 'quickscale apply' to remove it." not in error_output


def test_f120_unrecorded_owned_stage_is_not_advertised_as_retryable(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a stage without a persisted inode proof is not called retryable."""
    stage = tmp_path / ".qs-publish-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(_VALID_TOKEN)
    (stage / "copy").write_text("original\n")

    _generation_copy._report_stage_outcome(
        _generation_stale._DiscardOutcome(
            False,
            stage,
            owned=True,
            cause="simulated cleanup failure",
        ),
        marker_name=".qs-owner-bbbbbbbbbbbb",
        token=_VALID_TOKEN,
    )

    error_output = capsys.readouterr().err
    assert "Manual inspection is required." in error_output
    assert "Re-run 'quickscale apply' to remove it." not in error_output
    assert stage.exists()


def test_f120_malformed_identity_record_is_not_advertised_as_retryable(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a malformed inode record is not retry proof."""
    stage = tmp_path / ".qs-publish-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    marker_name = ".qs-owner-bbbbbbbbbbbb"
    (stage / marker_name).write_text(f"{_VALID_TOKEN}\nnot-a-device")
    (stage / "copy").write_text("original\n")

    assert not _generation_copy._copy_proof_persisted(stage, marker_name)
    _generation_copy._report_stage_outcome(
        _generation_stale._DiscardOutcome(
            False,
            stage,
            owned=True,
            cause="simulated cleanup failure",
        ),
        marker_name=marker_name,
        token=_VALID_TOKEN,
    )

    error_output = capsys.readouterr().err
    assert "Manual inspection is required." in error_output
    assert "Re-run 'quickscale apply' to remove it." not in error_output
    assert stage.exists()


def test_f120_unopenable_target_refuses_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a target that cannot be opened refuses publication cleanup."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    real_open = _generation_stale_cleanup.os.open

    def fail_output_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path) == output and flags & os.O_DIRECTORY:
            raise OSError(errno.EIO, "input/output error")
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_stale_cleanup.os, "open", fail_output_open)

    with pytest.raises(
        click.ClickException, match="Could not inspect the apply target"
    ):
        _generation_files._remove_stale_apply_staging(output)

    assert stage.exists()


def test_f120_transient_marker_fault_keeps_stage_for_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: an unproven inspection fault keeps the stage for the next retry."""
    target = tmp_path / "target"
    target.mkdir()
    stage = _write_copy_stage(target)
    copy_info = (stage / "copy").lstat()
    root_info = stage.lstat()
    private_copy = _generation_copy._PrivateCopy(
        stage,
        stage / "copy",
        (copy_info.st_dev, copy_info.st_ino),
        ".qs-owner-bbbbbbbbbbbb",
        _VALID_TOKEN,
        (root_info.st_dev, root_info.st_ino),
    )
    real_lstat = _generation_copy.os.lstat
    failed: list[int] = []

    def fail_marker_lstat(path: object) -> os.stat_result:
        if Path(path).name.startswith(".qs-owner-") and len(failed) < 2:
            failed.append(1)
            raise OSError(errno.EIO, "marker lstat failed")
        return real_lstat(path)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_copy.os, "lstat", fail_marker_lstat)

    assert not _generation_copy._discard_private_copy(private_copy)

    assert len(failed) == 2
    error_output = capsys.readouterr().err
    assert "Could not inspect the ownership marker" in error_output
    assert "Manual inspection is required." in error_output
    assert list(stage.glob(".qs-owner-*"))

    monkeypatch.setattr(_generation_copy.os, "lstat", real_lstat)
    _generation_files._remove_stale_apply_staging(target)

    assert not stage.exists()


def test_f120_revocation_failure_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a refused marker revocation is reported, not hidden."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)
    foreign = output / "foreign.txt"
    foreign.write_text("foreign\n")
    os.replace(foreign, stage / "copy")
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_revoke_marker_path",
        lambda *_args, **_kwargs: "marker unlink failed",
    )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    message = str(error.value)
    assert "could not be revoked" in message
    assert "marker unlink failed" in message
    assert (stage / "copy").read_text() == "foreign\n"


def test_f120_stale_classification_error_names_the_retained_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a classification error names the staging entry and preserves it."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)

    def fail_classify(_entry: Path) -> object:
        raise click.ClickException(
            f"Could not inspect the staged entry at {stage}: input/output error"
        )

    monkeypatch.setattr(
        _generation_private,
        "_stale_apply_entry",
        fail_classify,
    )

    with pytest.raises(click.ClickException, match="The retained stage is"):
        _generation_files._remove_stale_apply_staging(output)

    assert stage.exists()
    assert (stage / "copy").read_text() == "original\n"


def test_f120_tree_enumeration_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a tree enumeration error names the retained quarantine."""
    backup = tmp_path / "backup"
    backup.mkdir()
    (backup / "original.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_listdir = _generation_tree.os.listdir
    failed: list[int] = []

    def fail_tree_listdir(descriptor: int) -> list[str]:
        if not failed:
            failed.append(1)
            raise OSError(errno.EIO, "readdir failed")
        return real_listdir(descriptor)

    monkeypatch.setattr(_generation_tree.os, "listdir", fail_tree_listdir)

    _generation_files._restore_backup_items(backup, target, no_overwrite=True)

    assert failed
    error_output = capsys.readouterr().err
    assert "Could not enumerate apply-owned staging" in error_output
    assert ".qs-discard-" in error_output
    leftovers = list(target.glob(".qs-discard-*"))
    assert len(leftovers) == 1
    assert _generation_private._stale_apply_entry(leftovers[0]) is not None

    monkeypatch.setattr(_generation_tree.os, "listdir", real_listdir)
    _generation_files._remove_stale_apply_staging(target)

    assert not list(target.glob(".qs-discard-*"))
    assert (backup / "original.txt").read_text() == "original\n"


def test_f120_stale_copy_stage_is_removed(tmp_path: Path) -> None:
    """F-120: a leftover copy stage is publishable-empty and removed by retry."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)

    assert _generation._target_is_publishable_empty(output)
    assert _generation._check_output_directory(output, None, False) is None
    _generation_files._remove_stale_apply_staging(output)

    assert not stage.exists()


def test_f120_stale_copy_stage_with_foreign_payload_is_preserved(
    tmp_path: Path,
) -> None:
    """F-120: a copy stage with extra payload is not apply-owned."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output, payload="notes.txt")

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert (stage / "notes.txt").read_text() == "foreign\n"
    assert stage.exists()


def test_f120_failed_stale_copy_stage_cleanup_refuses_publication(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a copy stage that survives cleanup blocks publication."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)

    failure = _generation_stale._DiscardOutcome(
        False,
        Path(".qs-publish-aaaaaaaaaaaaaaaa"),
        owned=True,
        cause="simulated cleanup failure",
    )
    monkeypatch.setattr(
        _generation_private,
        "_discard_private_directory_status",
        lambda *_args, **_kwargs: failure,
    )
    monkeypatch.setattr(
        _generation_private,
        "_discard_private_directory_at",
        lambda *_args, **_kwargs: failure,
    )

    with pytest.raises(click.ClickException, match="Could not remove"):
        _generation_files._remove_stale_apply_staging(output)

    assert stage.exists()


def test_f120_plain_admission_accepts_a_copy_stage(tmp_path: Path) -> None:
    """F-120: a config-only retry admits the target and cleans the copy stage."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    (output / ".quickscale").mkdir()
    stage = _write_copy_stage(output)

    assert _generation._check_output_directory(output, None, False) is None
    _generation_files._remove_stale_apply_staging(output)

    assert not stage.exists()
    assert (output / "quickscale.yml").read_text() == "version: '1'\n"


def test_f120_restored_target_keeps_the_force_requirement(tmp_path: Path) -> None:
    """F-120: a restored nonempty target still needs --force, preserving its files."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    (output / "original.txt").write_text("original\n")
    (output / ".quickscale").mkdir()
    _write_copy_stage(output)

    with pytest.raises(click.Abort):
        _generation._check_output_directory(output, None, False)

    assert (output / "original.txt").read_text() == "original\n"
    assert _generation._check_output_directory(output, None, True) is None


def test_f120_stale_marker_reader_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a missing, non-regular or unopenable marker reads as absent."""
    marker_name = ".qs-owner-bbbbbbbbbbbb"
    assert _generation_stale._read_owner_marker(tmp_path, marker_name) is None
    valid_target = tmp_path / "valid-token-target"
    valid_target.write_text(_VALID_TOKEN)
    (tmp_path / marker_name).symlink_to(valid_target)
    assert _generation_stale._read_owner_marker(tmp_path, marker_name) is None
    (tmp_path / marker_name).unlink()
    (tmp_path / marker_name).write_text(_VALID_TOKEN)
    real_open = _generation_stale.os.open

    def fail_open(*_args: object, **_kwargs: object) -> int:
        raise OSError(errno.EIO, "open failed")

    monkeypatch.setattr(_generation_stale.os, "open", fail_open)
    assert _generation_stale._read_owner_marker(tmp_path, marker_name) is None
    monkeypatch.setattr(_generation_stale.os, "open", real_open)


@pytest.mark.parametrize("strict", [False, True])
def test_f120_marker_replaced_after_lstat_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    strict: bool,
) -> None:
    """F-120: a marker swapped between the lstat and the open is refused."""
    marker_name = ".qs-owner-bbbbbbbbbbbb"
    marker = tmp_path / marker_name
    marker.write_text(_VALID_TOKEN)
    replacement = tmp_path / "same-shape-replacement"
    replacement.write_text(_VALID_TOKEN)
    real_open = _generation_stale.os.open
    replaced: list[int] = []

    def replace_before_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path) == marker and not replaced:
            replaced.append(1)
            os.replace(replacement, marker)
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_stale.os, "open", replace_before_open)

    if strict:
        with pytest.raises(click.ClickException, match="changed while it was read"):
            _generation_stale._read_owner_marker_strict(tmp_path, marker_name)
    else:
        assert _generation_stale._read_owner_marker(tmp_path, marker_name) is None

    assert replaced
    assert marker.read_text() == _VALID_TOKEN
    assert (
        _generation_stale._read_owner_marker_strict(tmp_path, ".qs-owner-aaaaaaaaaaaa")
        is None
    )


def test_f120_marker_revocation_reports_not_released(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a marker swapped during revocation is reported, never released."""
    stage = tmp_path / "stage"
    stage.mkdir()
    marker_name = ".qs-owner-bbbbbbbbbbbb"
    marker = stage / marker_name
    marker.write_text(_VALID_TOKEN)
    replacement = tmp_path / "same-shape-replacement"
    replacement.write_text(_VALID_TOKEN)
    real_open = _generation_stale.os.open
    replaced: list[int] = []

    def replace_before_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if Path(path) == marker and not replaced:
            replaced.append(1)
            os.replace(replacement, marker)
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_generation_stale.os, "open", replace_before_open)

    failure = _generation_stale_cleanup._revoke_marker_path(
        stage,
        marker_name,
        _VALID_TOKEN,
    )

    assert replaced
    assert failure is not None
    assert "not released" in failure
    assert marker.read_text() == _VALID_TOKEN


def test_f120_stage_children_keeps_inspection_errors_explicit(
    tmp_path: Path,
) -> None:
    """F-120: an unlistable stage raises instead of reading as empty."""
    entry = tmp_path / ".qs-publish-aaaaaaaaaaaaaaaa"
    entry.write_text("not a directory\n")

    with pytest.raises(
        click.ClickException, match="Could not inspect the staged entry"
    ):
        _generation_stale._stage_children(entry)

    assert _generation_stale._stage_children(tmp_path / "missing") == []


def test_f120_helper_shapes_reject_unprovable_inputs() -> None:
    """F-120: unprovable helper inputs stay conservative."""
    assert _generation_stale._marker_copy_identity(None) is None
    assert (
        _generation_stale._inspection_failure(
            FileNotFoundError(errno.ENOENT, "missing"), "the entry"
        )
        is False
    )
    with pytest.raises(click.ClickException, match="the entry"):
        _generation_stale._inspection_failure(OSError(errno.EIO, "io"), "the entry")
    assert _generation_stale._shape_matches_at(0, "unknown", None, None) is False
    assert _generation_stale._marker_matches_at(0, "marker", None, None) is False


def test_f120_unlink_stale_fifo_refuses_unproven_entries(tmp_path: Path) -> None:
    """F-120: FIFO cleanup deletes only a matching apply-owned FIFO."""
    missing = tmp_path / ".qs-fifo-aaaaaaaaaaaaaaaa"
    missing_outcome = _generation_stale_fifo._unlink_stale_fifo(missing, (0, 0))
    assert missing_outcome.removed is True
    assert missing_outcome.retained is None
    regular = tmp_path / ".qs-fifo-bbbbbbbbbbbbbbbb"
    regular.write_text("user\n")
    info = regular.stat()
    assert (
        _generation_stale_fifo._unlink_stale_fifo(
            regular, (info.st_dev, info.st_ino)
        ).removed
        is False
    )
    assert regular.read_text() == "user\n"
    fifo = tmp_path / ".qs-fifo-cccccccccccccccc"
    os.mkfifo(fifo)
    fifo_info = fifo.lstat()
    assert (
        _generation_stale_fifo._unlink_stale_fifo(
            fifo, (fifo_info.st_dev, fifo_info.st_ino + 1)
        ).removed
        is False
    )
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    assert (
        _generation_stale_fifo._unlink_stale_fifo(
            fifo, (fifo_info.st_dev, fifo_info.st_ino)
        ).removed
        is True
    )
    assert not list(tmp_path.glob(".qs-discard-*"))


def test_f120_fifo_stage_name_collision_is_retried(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: an occupied stage name is skipped and exhausts to a refusal."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    collision = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    collision.mkdir()
    monkeypatch.setattr(
        _generation_stale_fifo.secrets,
        "token_hex",
        lambda _size: "a" * 16,
    )

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "could not create a private FIFO quarantine" in (outcome.cause or "")
    assert collision.is_dir()
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)


def test_f120_fifo_inspection_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a FIFO lstat error is reported as an owned inspection failure."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    real_lstat = os.lstat

    def fail_fifo_lstat(path: object, *args: object, **kwargs: object) -> object:
        if Path(path) == fifo:
            raise OSError(errno.EIO, "injected lstat failure")
        return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", fail_fifo_lstat)

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not inspect the prepared FIFO" in (outcome.cause or "")
    assert "injected lstat failure" in (outcome.cause or "")


@pytest.mark.parametrize("stage_removed", [True, False])
def test_f120_fifo_disappearing_before_quarantine_is_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    stage_removed: bool,
) -> None:
    """F-120: a source that vanishes before the move leaves a retryable stage."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    real_unlink = os.unlink

    def disappear(source: object, _destination: object) -> None:
        real_unlink(source)  # type: ignore[arg-type]
        raise FileNotFoundError(errno.ENOENT, "injected disappearance")

    monkeypatch.setattr(_generation_rename, "_rename_no_replace", disappear)
    if not stage_removed:
        monkeypatch.setattr(
            _generation_stale_fifo,
            "_remove_empty_stage",
            lambda *_args: False,
        )

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    if stage_removed:
        assert outcome.removed is True
        assert not list(output.glob(".qs-discard-*"))
    else:
        assert outcome.removed is False
        assert "the FIFO disappeared before its quarantine" in (outcome.cause or "")
        assert len(list(output.glob(".qs-discard-*"))) == 1


@pytest.mark.parametrize("stage_removed", [True, False])
def test_f120_fifo_quarantine_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    stage_removed: bool,
) -> None:
    """F-120: a failed quarantine rename names the retained location."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()

    def fail_quarantine(_source: Path, _destination: Path) -> None:
        raise OSError(errno.EIO, "injected quarantine failure")

    monkeypatch.setattr(_generation_rename, "_rename_no_replace", fail_quarantine)
    if not stage_removed:
        monkeypatch.setattr(
            _generation_stale_fifo,
            "_remove_empty_stage",
            lambda *_args: False,
        )

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not quarantine the prepared FIFO" in (outcome.cause or "")
    assert "injected quarantine failure" in (outcome.cause or "")
    if stage_removed:
        assert outcome.retained == fifo
        assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    else:
        stages = list(output.glob(".qs-discard-*"))
        assert len(stages) == 1
        assert outcome.retained == stages[0]


def test_f120_quarantined_fifo_disappearing_before_proof_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a quarantined FIFO that vanishes before its proof is retained."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    real_lstat = os.lstat

    def fail_payload_lstat(path: object, *args: object, **kwargs: object) -> object:
        candidate = Path(path)  # type: ignore[arg-type]
        if candidate.name == "fifo" and candidate.parent.name.startswith(
            ".qs-discard-"
        ):
            raise FileNotFoundError(errno.ENOENT, "injected proof disappearance")
        return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", fail_payload_lstat)

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "the quarantined FIFO disappeared before its proof" in (outcome.cause or "")
    assert not os.path.lexists(fifo)
    assert list(output.glob(".qs-discard-*"))


def test_f120_quarantined_fifo_unlink_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a failed unlink of the quarantined FIFO keeps the stage."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    real_unlink = os.unlink

    def fail_payload_unlink(path: object, *args: object, **kwargs: object) -> None:
        candidate = Path(path)  # type: ignore[arg-type]
        if candidate.name == "fifo" and candidate.parent.name.startswith(
            ".qs-discard-"
        ):
            raise OSError(errno.EIO, "injected payload unlink failure")
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "unlink", fail_payload_unlink)

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not remove the quarantined FIFO" in (outcome.cause or "")
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert stat.S_ISFIFO(os.lstat(stages[0] / "fifo").st_mode)


def test_f120_fifo_stage_removal_error_is_reported(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: an empty stage that cannot be removed keeps its real location."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    monkeypatch.setattr(
        _generation_stale_fifo,
        "_remove_empty_stage",
        lambda *_args: False,
    )

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "Could not remove the private FIFO quarantine" in (outcome.cause or "")
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert not list(stages[0].glob("fifo"))


def test_f120_fifo_marker_close_retention_names_the_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a marker close error that cannot remove its stage retains it."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    info = fifo.lstat()
    real_open = os.open
    real_close = os.close
    marker_fds: set[int] = set()

    def record_marker_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path).name.startswith(".qs-owner-"):  # type: ignore[arg-type]
            marker_fds.add(descriptor)
        return descriptor

    def fail_marker_close(descriptor: int) -> None:
        is_marker = descriptor in marker_fds
        marker_fds.discard(descriptor)
        real_close(descriptor)
        if is_marker:
            raise OSError(errno.EIO, "injected marker close failure")

    monkeypatch.setattr(os, "open", record_marker_open)
    monkeypatch.setattr(os, "close", fail_marker_close)
    monkeypatch.setattr(
        _generation_stale_fifo,
        "_remove_empty_stage",
        lambda *_args: False,
    )

    outcome = _generation_stale_fifo._unlink_stale_fifo(
        fifo,
        (info.st_dev, info.st_ino),
    )

    assert outcome.removed is False
    assert outcome.owned is True
    assert "closing its marker failed" in (outcome.cause or "")
    assert len(list(output.glob(".qs-discard-*"))) == 1


_REAL_UNLINK = os.unlink


def _replace_fifo_with_regular_file(
    path: object,
    *,
    dir_fd: int | None = None,
) -> bool:
    """Replace a prepared FIFO under its apply name with a user file."""
    name = Path(path)  # type: ignore[arg-type]
    if not name.name.startswith(".qs-fifo-"):
        return False
    try:
        info = os.lstat(name, dir_fd=dir_fd)
    except OSError:
        return False
    if not stat.S_ISFIFO(info.st_mode):
        return False
    _REAL_UNLINK(name, dir_fd=dir_fd)
    descriptor = os.open(
        name,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY,
        0o600,
        dir_fd=dir_fd,
    )
    try:
        os.write(descriptor, b"user\n")
    finally:
        os.close(descriptor)
    return True


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_fifo_replaced_after_lstat_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a FIFO replaced after its lstat is quarantined and preserved."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    real_unlink = os.unlink
    real_rename = _generation_rename._rename_no_replace
    real_rename_at = _generation_descriptor._rename_no_replace_at
    replaced: list[int] = []

    def replace_at_rename(source: object, destination: object) -> None:
        if _replace_fifo_with_regular_file(source):
            replaced.append(1)
        real_rename(source, destination)  # type: ignore[arg-type]

    def replace_at_unlink(path: object, *args: object, **kwargs: object) -> None:
        if _replace_fifo_with_regular_file(
            path,
            dir_fd=kwargs.get("dir_fd"),
        ):
            replaced.append(1)
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    def replace_at_descriptor_rename(
        dir_fd: int,
        name: str,
        destination_fd: int,
        destination: str,
    ) -> None:
        if _replace_fifo_with_regular_file(
            name,
            dir_fd=dir_fd,
        ):
            replaced.append(1)
        real_rename_at(dir_fd, name, destination_fd, destination)

    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
        monkeypatch.setattr(
            _generation_descriptor,
            "_rename_no_replace_at",
            replace_at_descriptor_rename,
        )
    else:
        monkeypatch.setattr(_generation_rename, "_rename_no_replace", replace_at_rename)
    monkeypatch.setattr(os, "unlink", replace_at_unlink)

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert replaced
    assert "Manual inspection is required." in str(error.value)
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert (stages[0] / "fifo").read_text() == "user\n"
    assert str(stages[0]) in str(error.value)
    assert not os.path.lexists(fifo)


def _write_fifo_stage(
    parent: Path,
    *,
    recorded: tuple[int, int] | None = None,
) -> tuple[Path, Path]:
    """Create one quarantined FIFO stage for the retry tests."""
    stage = parent / ".qs-discard-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    fifo = stage / "fifo"
    os.mkfifo(fifo)
    info = fifo.lstat()
    identity = recorded if recorded is not None else (info.st_dev, info.st_ino)
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(
        f"{_VALID_TOKEN}\n{identity[0]}:{identity[1]}"
    )
    return stage, fifo


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_matching_fifo_stage_is_removed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a quarantined FIFO stage whose inode matches is removed."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage, fifo = _write_fifo_stage(output)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )

    _generation_files._remove_stale_apply_staging(output)

    assert not os.path.lexists(fifo)
    assert not stage.exists()
    assert not list(output.glob(".qs-discard-*"))


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_mismatched_fifo_stage_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a same-type FIFO stage whose inode differs survives a plain apply."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    other = tmp_path / ".qs-fifo-dddddddddddddddd"
    os.mkfifo(other)
    other_info = other.lstat()
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage, fifo = _write_fifo_stage(
        output,
        recorded=(other_info.st_dev, other_info.st_ino),
    )
    fifo_info = fifo.lstat()
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert str(stage) in str(error.value)
    assert "Manual inspection is required." in str(error.value)
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    assert (fifo.lstat().st_dev, fifo.lstat().st_ino) == (
        fifo_info.st_dev,
        fifo_info.st_ino,
    )
    assert stage.exists()
    assert not list(output.glob(".qs-fifo-*"))

    _generation_files._remove_stale_apply_staging(output)

    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    assert not list(output.glob(".qs-fifo-*"))


def test_install_fifo_copy_reports_a_retained_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a replaced FIFO restore copy is reported, then the original error."""
    source = tmp_path / "pipe"
    os.mkfifo(source)
    target = tmp_path / "target"
    target.mkdir()
    real_rename = _generation_rename._rename_no_replace
    replaced: list[Path] = []

    def rename_then_fail(source_path: Path, destination: Path) -> None:
        candidate = Path(source_path)
        if candidate.name.startswith(".qs-fifo-") and candidate.parent == target:
            os.unlink(candidate)
            candidate.write_text("user\n")
            replaced.append(candidate)
            raise OSError(errno.EIO, "injected rename failure")
        real_rename(source_path, destination)

    monkeypatch.setattr(_generation_rename, "_rename_no_replace", rename_then_fail)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_private._install_fifo_copy(
            source,
            target / "pipe",
            [],
            source.lstat(),
        )

    assert replaced
    assert replaced[0].read_text() == "user\n"
    error_output = capsys.readouterr().err
    assert "retained copy is at" in error_output
    assert str(replaced[0]) in error_output
    assert stat.S_ISFIFO(os.lstat(source).st_mode)


def test_install_fifo_copy_keeps_publication_refusal_on_cleanup_close_fault(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """F-120: a cleanup close fault never replaces the publication refusal."""
    source = tmp_path / "pipe"
    os.mkfifo(source)
    target = tmp_path / "target"
    target.mkdir()
    real_open = os.open
    real_close = os.close
    marker_fds: set[int] = set()
    failed: list[int] = []

    def record_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path).name.startswith(".qs-owner-"):  # type: ignore[arg-type]
            marker_fds.add(descriptor)
        return descriptor

    def fail_marker_close(descriptor: int) -> None:
        is_marker = descriptor in marker_fds
        marker_fds.discard(descriptor)
        real_close(descriptor)
        if is_marker and not failed:
            failed.append(1)
            raise OSError(errno.EIO, "injected marker close failure")

    def refuse_publication(source_path: Path, destination: Path) -> None:
        raise OSError(errno.EIO, "injected publication failure")

    monkeypatch.setattr(_generation_rename, "_rename_no_replace", refuse_publication)
    monkeypatch.setattr(os, "open", record_open)
    monkeypatch.setattr(os, "close", fail_marker_close)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_private._install_fifo_copy(
            source,
            target / "pipe",
            [],
            source.lstat(),
        )

    assert failed
    error_output = capsys.readouterr().err
    assert "retained copy is at" in error_output
    assert not list(target.glob(".qs-discard-*"))
    leftovers = list(target.glob(".qs-fifo-*"))
    assert len(leftovers) == 1


@pytest.mark.parametrize("cleanup", ["raise", "retain"])
def test_install_fifo_copy_preserves_the_original_failure_on_a_failed_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    cleanup: str,
) -> None:
    """F-120: an unwritable cleanup warning never replaces the original failure."""
    source = tmp_path / "pipe"
    os.mkfifo(source)
    target = tmp_path / "target"
    target.mkdir()

    def refuse_publication(_source: Path, _destination: Path) -> None:
        raise OSError(errno.EIO, "injected publication failure")

    if cleanup == "raise":

        def raise_cleanup(_path: Path, _identity: tuple[int, int]) -> object:
            raise OSError(errno.EIO, "injected cleanup failure")

        monkeypatch.setattr(_generation_private, "_unlink_stale_fifo", raise_cleanup)
    else:

        def retain_cleanup(_path: Path, _identity: tuple[int, int]) -> object:
            return _generation_stale._DiscardOutcome(
                False,
                _path,
                owned=True,
                cause="simulated cleanup failure",
            )

        monkeypatch.setattr(_generation_private, "_unlink_stale_fifo", retain_cleanup)

    def reject_report(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "diagnostic sink full")

    monkeypatch.setattr(_generation_private.click, "echo", reject_report)
    monkeypatch.setattr(_generation_rename, "_rename_no_replace", refuse_publication)

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_private._install_fifo_copy(
            source,
            target / "pipe",
            [],
            source.lstat(),
        )


def test_f120_fifo_stage_survives_vacant_and_occupied_sources(
    tmp_path: Path,
) -> None:
    """F-120: after a quarantine mismatch, a vacant or occupied source keeps both."""
    other = tmp_path / ".qs-fifo-dddddddddddddddd"
    os.mkfifo(other)
    other_info = other.lstat()
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage, fifo = _write_fifo_stage(
        output,
        recorded=(other_info.st_dev, other_info.st_ino),
    )
    fifo_info = fifo.lstat()

    with pytest.raises(click.ClickException):
        _generation_files._remove_stale_apply_staging(output)

    assert not list(output.glob(".qs-fifo-*"))
    assert (fifo.lstat().st_dev, fifo.lstat().st_ino) == (
        fifo_info.st_dev,
        fifo_info.st_ino,
    )

    occupant = output / ".qs-fifo-bbbbbbbbbbbbbbbb"
    occupant.write_text("user\n")
    _generation_files._remove_stale_apply_staging(output)

    assert occupant.read_text() == "user\n"
    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    assert (fifo.lstat().st_dev, fifo.lstat().st_ino) == (
        fifo_info.st_dev,
        fifo_info.st_ino,
    )
    assert stage.exists()


def test_f120_padded_fifo_marker_is_preserved(tmp_path: Path) -> None:
    """F-120: a FIFO marker with content beyond its record is not accepted."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage, fifo = _write_fifo_stage(output)
    recorded = fifo.lstat()
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(
        f"{_VALID_TOKEN}\n{recorded.st_dev}:{recorded.st_ino}" + " " * 300
    )

    _generation_files._remove_stale_apply_staging(output)

    assert stat.S_ISFIFO(os.lstat(fifo).st_mode)
    assert stage.exists()
    assert not _generation._target_is_publishable_empty(output)


def test_f120_fifo_cleanup_survives_restrictive_umask(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: the no-alias FIFO quarantine is traversable under a restrictive umask."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    previous = os.umask(0o477)
    try:
        _generation_files._remove_stale_apply_staging(output)
    finally:
        os.umask(previous)

    assert not os.path.lexists(fifo)
    assert not list(output.glob(".qs-discard-*"))


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_fifo_marker_write_failure_leaves_no_stranded_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a failed marker write leaves the FIFO retryable, not a stray stage."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_write = os.write
    shortened: list[int] = []

    def short_write(descriptor: int, data: bytes) -> int:
        if not shortened:
            shortened.append(1)
            return real_write(descriptor, data[:10])
        return real_write(descriptor, data)

    monkeypatch.setattr(os, "write", short_write)

    with pytest.raises(click.ClickException, match="Re-run 'quickscale apply'"):
        _generation_files._remove_stale_apply_staging(output)

    assert shortened
    assert os.path.lexists(fifo)
    assert not list(output.glob(".qs-discard-*"))

    monkeypatch.undo()
    _generation_files._remove_stale_apply_staging(output)

    assert not os.path.lexists(fifo)


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_failed_stage_rollback_reports_the_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a setup failure that cannot remove its stage reports the real path."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_write = os.write
    real_unlink = os.unlink
    shortened: list[int] = []
    denied: list[int] = []

    def short_write(descriptor: int, data: bytes) -> int:
        if not shortened:
            shortened.append(1)
            return real_write(descriptor, data[:10])
        return real_write(descriptor, data)

    def deny_marker_unlink(path: object, *args: object, **kwargs: object) -> None:
        if Path(path).name.startswith(".qs-owner-"):  # type: ignore[arg-type]
            denied.append(1)
            raise OSError(errno.EIO, "injected marker unlink failure")
        real_unlink(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "write", short_write)
    monkeypatch.setattr(os, "unlink", deny_marker_unlink)

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.setattr(os, "write", real_write)
    monkeypatch.setattr(os, "unlink", real_unlink)
    assert shortened
    assert denied
    assert "Inspect the retained stage before running apply again." in str(error.value)
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert str(stages[0]) in str(error.value)
    assert os.path.lexists(fifo)


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_interrupted_stage_creation_leaves_a_retryable_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a stage interrupted after mkdir stays readable under a strict umask."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_mkdir = os.mkdir
    interrupted: list[Path] = []

    def mkdir_then_interrupt(
        path: object,
        mode: int = 0o777,
        *args: object,
        **kwargs: object,
    ) -> None:
        real_mkdir(path, mode, *args, **kwargs)  # type: ignore[arg-type]
        candidate = output / Path(path).name
        if candidate.name.startswith(".qs-discard-") and not interrupted:
            interrupted.append(candidate)
            raise KeyboardInterrupt

    monkeypatch.setattr(os, "mkdir", mkdir_then_interrupt)
    previous = os.umask(0o477)
    try:
        with pytest.raises(KeyboardInterrupt):
            _generation_files._remove_stale_apply_staging(output)
    finally:
        os.umask(previous)

    monkeypatch.setattr(os, "mkdir", real_mkdir)
    assert interrupted
    stage = interrupted[0]
    assert stat.S_IMODE(stage.lstat().st_mode) & stat.S_IRUSR
    _generation_files._remove_stale_apply_staging(output)

    assert not stage.exists()
    assert not os.path.lexists(fifo)


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_interrupted_marker_creation_leaves_a_readable_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a marker interrupted right after creation is readable on retry."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_open = os.open
    real_close = os.close
    interrupted: list[int] = []

    def open_then_interrupt(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if Path(path).name.startswith(".qs-owner-") and not interrupted:  # type: ignore[arg-type]
            interrupted.append(1)
            real_close(descriptor)
            raise KeyboardInterrupt
        return descriptor

    monkeypatch.setattr(os, "open", open_then_interrupt)
    previous = os.umask(0o477)
    try:
        with pytest.raises(KeyboardInterrupt):
            _generation_files._remove_stale_apply_staging(output)
    finally:
        os.umask(previous)

    monkeypatch.setattr(os, "open", real_open)
    assert interrupted
    stages = list(output.glob(".qs-discard-*"))
    if fallback:
        # The descriptor binding cannot remove the stage while the marker path
        # exists; it stays readable for the retry.
        assert len(stages) == 1
        marker = next(stages[0].glob(".qs-owner-*"))
        assert stat.S_IMODE(marker.lstat().st_mode) & stat.S_IRUSR
    else:
        assert stages == []
    _generation_files._remove_stale_apply_staging(output)

    assert not list(output.glob(".qs-discard-*"))
    assert not os.path.lexists(fifo)


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_stage_setup_cancellation_keeps_the_interruption(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a cancellation before the marker write remains an interruption."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_chmod = os.chmod
    interrupted: list[int] = []

    def chmod_then_interrupt(
        path: object,
        mode: int,
        *args: object,
        **kwargs: object,
    ) -> None:
        if Path(path).name.startswith(".qs-discard-") and not interrupted:
            interrupted.append(1)
            raise KeyboardInterrupt
        real_chmod(path, mode, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "chmod", chmod_then_interrupt)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.setattr(os, "chmod", real_chmod)
    assert interrupted
    assert os.path.lexists(fifo)

    _generation_files._remove_stale_apply_staging(output)

    assert not os.path.lexists(fifo)
    assert not list(output.glob(".qs-discard-*"))


def test_f120_descriptor_cancellation_closes_the_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation at the descriptor quarantine move closes its FD."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    captured: list[int] = []

    def interrupt(
        dir_fd: int,
        name: str,
        destination_fd: int,
        destination: str,
    ) -> None:
        captured.append(destination_fd)
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_descriptor,
        "_rename_no_replace_at",
        interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_stale_apply_staging(output)

    assert captured
    with pytest.raises(OSError):
        os.fstat(captured[0])


def test_f120_unreadable_nonempty_marker_keeps_its_mode(tmp_path: Path) -> None:
    """F-120: a nonempty unreadable lookalike keeps its mode and content."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    marker = stage / ".qs-owner-bbbbbbbbbbbb"
    previous = os.umask(0o477)
    try:
        descriptor = os.open(
            marker,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    finally:
        os.umask(previous)
    os.write(descriptor, b"operator notes\n")
    os.close(descriptor)
    before = marker.lstat()
    assert stat.S_IMODE(before.st_mode) == 0o200

    with pytest.raises(click.ClickException):
        _generation_files._remove_stale_apply_staging(output)

    after = marker.lstat()
    assert stat.S_IMODE(after.st_mode) == 0o200
    assert (after.st_dev, after.st_ino) == (before.st_dev, before.st_ino)
    assert after.st_size == before.st_size == len(b"operator notes\n")
    assert stage.exists()


def test_f120_unreadable_replacement_keeps_its_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: an unreadable marker replacement keeps its mode and content."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    marker = stage / ".qs-owner-bbbbbbbbbbbb"
    marker.write_text(_VALID_TOKEN)
    replacement = tmp_path / "replacement"
    previous = os.umask(0o477)
    try:
        descriptor = os.open(
            replacement,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
    finally:
        os.umask(previous)
    os.write(descriptor, b"operator notes\n")
    os.close(descriptor)
    replacement_info = replacement.lstat()
    assert stat.S_IMODE(replacement_info.st_mode) == 0o200
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    real_open = os.open
    swapped: list[int] = []

    def swap_before_read_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        if (
            Path(path) == marker  # type: ignore[arg-type]
            and flags & os.O_ACCMODE == os.O_RDONLY
            and not swapped
        ):
            swapped.append(1)
            os.replace(replacement, marker)
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", swap_before_read_open)

    with pytest.raises(click.ClickException):
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.setattr(os, "open", real_open)
    assert swapped
    after = marker.lstat()
    assert (after.st_dev, after.st_ino) == (
        replacement_info.st_dev,
        replacement_info.st_ino,
    )
    assert stat.S_IMODE(after.st_mode) == 0o200
    assert after.st_size == replacement_info.st_size
    assert stage.exists()


def test_f120_stage_close_fault_rollback_reports_the_quarantine(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a rollback directory-close fault still names the retained stage."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    real_open = os.open
    real_close = os.close
    stage_fds: set[int] = set()

    def record_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if (
            isinstance(path, str)
            and path.startswith(".qs-discard-")
            and flags & os.O_DIRECTORY
        ):
            stage_fds.add(descriptor)
        return descriptor

    def fail_stage_close(descriptor: int) -> None:
        is_stage = descriptor in stage_fds
        stage_fds.discard(descriptor)
        real_close(descriptor)
        if is_stage:
            raise OSError(errno.EIO, "injected stage close failure")

    monkeypatch.setattr(os, "open", record_open)
    monkeypatch.setattr(os, "close", fail_stage_close)
    real_write = os.write
    shortened: list[int] = []

    def short_write(descriptor: int, data: bytes) -> int:
        if not shortened:
            shortened.append(1)
            return real_write(descriptor, data[:10])
        return real_write(descriptor, data)

    monkeypatch.setattr(os, "write", short_write)

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.setattr(os, "open", real_open)
    monkeypatch.setattr(os, "close", real_close)
    monkeypatch.setattr(os, "write", real_write)
    assert shortened
    assert "Inspect the retained stage before running apply again." in str(error.value)
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert str(stages[0]) in str(error.value)
    assert os.path.lexists(fifo)


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_unprovable_moved_fifo_reports_uncertainty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: an unprovable moved FIFO asks for inspection, not a retry promise."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
    real_lstat = os.lstat
    real_stat = os.stat

    def fail_payload_lstat(path: object, *args: object, **kwargs: object) -> object:
        candidate = Path(path)  # type: ignore[arg-type]
        if candidate.name == "fifo" and candidate.parent.name.startswith(
            ".qs-discard-"
        ):
            raise OSError(errno.EIO, "injected payload fault")
        return real_lstat(path, *args, **kwargs)  # type: ignore[arg-type]

    def fail_payload_stat(path: object, *args: object, **kwargs: object) -> object:
        if Path(path).name == "fifo" and kwargs.get("dir_fd") is not None:
            raise OSError(errno.EIO, "injected payload fault")
        return real_stat(path, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "lstat", fail_payload_lstat)
    monkeypatch.setattr(os, "stat", fail_payload_stat)

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.setattr(os, "lstat", real_lstat)
    monkeypatch.setattr(os, "stat", real_stat)
    assert "Inspect the retained stage before running apply again." in str(error.value)
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    assert stat.S_ISFIFO(os.lstat(stages[0] / "fifo").st_mode)

    _generation_files._remove_stale_apply_staging(output)

    assert not list(output.glob(".qs-discard-*"))


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_unreadable_quarantine_is_recovered_under_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: the admitted cleanup restores traversal on its own quarantine."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    stage = output / ".qs-discard-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    os.chmod(stage, 0o300)
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )

    _generation_files._remove_stale_apply_staging(output)

    assert not stage.exists()


def test_f120_descriptor_handoff_cancellation_closes_the_stage(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation after the descriptor handoff closes the stage FD."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    captured: list[int] = []

    def interrupt(
        dir_fd: int,
        name: str,
        stage_name: str,
        marker_name: str,
        token: str,
        handle: object,
    ) -> object:
        captured.append(handle.descriptor)  # type: ignore[attr-defined]
        raise KeyboardInterrupt

    monkeypatch.setattr(
        _generation_descriptor,
        "_quarantine_fifo_at",
        interrupt,
    )

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_stale_apply_staging(output)

    assert captured
    with pytest.raises(OSError):
        os.fstat(captured[0])


def test_f120_marker_restore_cancellation_closes_the_marker(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-120: a cancellation during umask restoration closes the marker once."""
    real_open = os.open
    real_umask = os.umask
    real_close = os.close
    previous_umask = real_umask(0o022)
    marker_fds: list[int] = []
    marker_closes: list[int] = []
    umask_calls: list[int] = []
    try:
        output = tmp_path / "myapp"
        output.mkdir()
        (output / ".quickscale").mkdir()
        fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
        os.mkfifo(fifo)
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )

        def record_marker_open(
            path: object,
            flags: int,
            *args: object,
            **kwargs: object,
        ) -> int:
            descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
            if Path(path).name.startswith(".qs-owner-"):  # type: ignore[arg-type]
                marker_fds.append(descriptor)
            return descriptor

        def record_marker_close(descriptor: int) -> None:
            if descriptor in marker_fds:
                marker_closes.append(descriptor)
            real_close(descriptor)

        def umask_then_interrupt(value: int) -> int:
            previous = real_umask(value)
            umask_calls.append(value)
            if len(umask_calls) == 4:
                raise KeyboardInterrupt
            return previous

        monkeypatch.setattr(os, "open", record_marker_open)
        monkeypatch.setattr(os, "umask", umask_then_interrupt)
        monkeypatch.setattr(os, "close", record_marker_close)
        with pytest.raises(KeyboardInterrupt):
            _generation_files._remove_stale_apply_staging(output)
    finally:
        monkeypatch.setattr(os, "open", real_open)
        monkeypatch.setattr(os, "umask", real_umask)
        monkeypatch.setattr(os, "close", real_close)
        real_umask(previous_umask)

    assert len(marker_fds) == 1
    assert marker_closes == marker_fds
    with pytest.raises(OSError):
        os.fstat(marker_fds[0])


@pytest.mark.parametrize("seam", ["rename", "handoff"])
@pytest.mark.parametrize("sink", ["writable", "unwritable"])
def test_f120_cancelled_fifo_cleanup_reports_a_stage_close_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    *,
    seam: str,
    sink: str,
) -> None:
    """F-120: a cancelled cleanup reports a close fault, or keeps unwinding."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    monkeypatch.setattr(_generation_stale_cleanup, "_bound_directory", lambda _fd: None)
    real_open = os.open
    real_close = os.close
    stage_fds: set[int] = set()
    closed: list[int] = []

    def record_stage_open(
        path: object,
        flags: int,
        *args: object,
        **kwargs: object,
    ) -> int:
        descriptor = real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]
        if (
            isinstance(path, str)
            and path.startswith(".qs-discard-")
            and flags & os.O_DIRECTORY
        ):
            stage_fds.add(descriptor)
        return descriptor

    def fail_stage_close(descriptor: int) -> None:
        is_stage = descriptor in stage_fds
        stage_fds.discard(descriptor)
        real_close(descriptor)
        if is_stage:
            closed.append(descriptor)
            raise OSError(errno.EIO, "injected stage close failure")

    if seam == "rename":

        def interrupt_rename(*_args: object) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(
            _generation_descriptor,
            "_rename_no_replace_at",
            interrupt_rename,
        )
    else:

        def interrupt_handoff(*_args: object, **_kwargs: object) -> None:
            raise KeyboardInterrupt

        monkeypatch.setattr(
            _generation_descriptor,
            "_quarantine_fifo_at",
            interrupt_handoff,
        )

    monkeypatch.setattr(os, "open", record_stage_open)
    monkeypatch.setattr(os, "close", fail_stage_close)
    if sink == "unwritable":

        def reject_report(*_args: object, **_kwargs: object) -> None:
            raise OSError(errno.ENOSPC, "diagnostic sink full")

        monkeypatch.setattr(_generation_stale_fifo.click, "echo", reject_report)

    with pytest.raises(KeyboardInterrupt):
        _generation_files._remove_stale_apply_staging(output)

    monkeypatch.undo()
    assert closed
    error_output = capsys.readouterr().err
    if sink == "writable":
        assert "Could not close the private FIFO quarantine" in error_output
        assert "injected stage close failure" in error_output
        assert "The original failure is preserved" in error_output
    assert os.path.lexists(fifo)

    _generation_files._remove_stale_apply_staging(output)

    assert not os.path.lexists(fifo)
    assert not list(output.glob(".qs-discard-*"))


@pytest.mark.parametrize("fallback", [False, True])
def test_f120_same_type_fifo_replacement_survives_plain_apply(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    fallback: bool,
) -> None:
    """F-120: a same-type FIFO that wins the window survives later plain applies."""
    if not fallback and not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    other = tmp_path / "same-type-replacement"
    os.mkfifo(other)
    other_info = other.lstat()
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    (output / "quickscale.yml").write_text("version: '1'\n")
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)
    swapped: list[int] = []
    if fallback:
        monkeypatch.setattr(
            _generation_stale_cleanup, "_bound_directory", lambda _fd: None
        )
        real_rename_at = _generation_descriptor._rename_no_replace_at

        def swap_then_rename(
            dir_fd: int,
            name: str,
            destination_fd: int,
            destination: str,
        ) -> None:
            if name == fifo.name and not swapped:
                swapped.append(1)
                os.unlink(name, dir_fd=dir_fd)
                os.rename(other, name, dst_dir_fd=dir_fd)
            real_rename_at(dir_fd, name, destination_fd, destination)

        monkeypatch.setattr(
            _generation_descriptor,
            "_rename_no_replace_at",
            swap_then_rename,
        )
    else:
        real_rename = _generation_rename._rename_no_replace

        def swap_then_rename_path(source: Path, destination: Path) -> None:
            if Path(source).name == fifo.name and not swapped:
                swapped.append(1)
                os.unlink(source)
                os.rename(other, source)
            real_rename(source, destination)

        monkeypatch.setattr(
            _generation_rename,
            "_rename_no_replace",
            swap_then_rename_path,
        )

    with pytest.raises(click.ClickException) as error:
        _generation_files._remove_stale_apply_staging(output)

    assert swapped
    assert "Manual inspection is required." in str(error.value)
    stages = list(output.glob(".qs-discard-*"))
    assert len(stages) == 1
    retained = stages[0] / "fifo"
    assert str(stages[0]) in str(error.value)
    assert stat.S_ISFIFO(os.lstat(retained).st_mode)
    assert (retained.lstat().st_dev, retained.lstat().st_ino) == (
        other_info.st_dev,
        other_info.st_ino,
    )
    assert not os.path.lexists(fifo)

    if fallback:
        monkeypatch.setattr(
            _generation_descriptor,
            "_rename_no_replace_at",
            real_rename_at,
        )
    else:
        monkeypatch.setattr(_generation_rename, "_rename_no_replace", real_rename)
    assert _generation._check_output_directory(output, None, False) is None
    with pytest.raises(click.ClickException, match="Manual inspection"):
        _generation_files._remove_stale_apply_staging(output)

    occupant = output / fifo.name
    occupant.write_text("user\n")
    with pytest.raises(click.ClickException, match="could not be proven apply-owned"):
        _generation._check_output_directory(output, None, False)

    assert occupant.read_text() == "user\n"
    assert stat.S_ISFIFO(os.lstat(retained).st_mode)
    assert (retained.lstat().st_dev, retained.lstat().st_ino) == (
        other_info.st_dev,
        other_info.st_ino,
    )


def _write_copy_stage(parent: Path, *, payload: str | None = None) -> Path:
    """Create one exact copy stage for the stale-entry tests."""
    stage = parent / ".qs-publish-aaaaaaaaaaaaaaaa"
    stage.mkdir()
    copy = stage / "copy"
    copy.write_text("original\n")
    info = copy.stat()
    (stage / ".qs-owner-bbbbbbbbbbbb").write_text(
        f"{_VALID_TOKEN}\n{info.st_dev}:{info.st_ino}"
    )
    if payload is not None:
        (stage / payload).write_text("foreign\n")
    return stage


def test_f120_private_copy_parent_stays_visible(tmp_path: Path) -> None:
    """F-120: a copy staged for a private directory is classified at the target."""
    private = tmp_path / ".qs-publish-aaaaaaaaaaaaaaaa"
    private.mkdir()
    discard = tmp_path / ".qs-discard-aaaaaaaaaaaaaaaa"
    discard.mkdir()

    assert _generation_private._private_temp_parent(private) == tmp_path
    assert _generation_private._private_temp_parent(discard) == tmp_path
    assert (
        _generation_private._private_temp_parent(tmp_path / ".quickscale") == tmp_path
    )
    assert (
        _generation_private._private_temp_parent(tmp_path / "pkg") == tmp_path / "pkg"
    )


def test_f117_cancelled_directory_staging_is_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-117: a cancelled .quickscale directory stage is retryable."""
    backup = tmp_path / "backup"
    (backup / ".quickscale" / "pkg").mkdir(parents=True)
    (backup / ".quickscale" / "pkg" / "file.txt").write_text("original\n")
    target = tmp_path / "target"
    target.mkdir()
    real_open = _generation_private.os.open

    def open_marker_then_interrupt(
        path: object, flags: int, *args: object, **kwargs: object
    ) -> int:
        if Path(path).name.startswith(".qs-owner-"):
            raise KeyboardInterrupt
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(_generation_private.os, "open", open_marker_then_interrupt)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert not (target / ".quickscale" / "pkg").exists()
    leftovers = list(target.glob(".qs-publish-*"))
    assert len(leftovers) == 1
    assert leftovers[0].is_dir()
    _generation_files._remove_stale_apply_staging(target)
    assert not list(target.glob(".qs-publish-*"))
    assert (backup / ".quickscale" / "pkg" / "file.txt").read_text() == "original\n"


def test_f113_quickscale_child_fifo_cancellation_is_retryable(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-113: a cancelled .quickscale child restore leaves a retryable temp."""
    backup = tmp_path / "backup"
    (backup / ".quickscale").mkdir(parents=True)
    os.mkfifo(backup / ".quickscale" / "pipe")
    (backup / ".quickscale" / "pipe").chmod(0o660)
    target = tmp_path / "target"
    target.mkdir()
    real_mkfifo = _generation_private.os.mkfifo

    def mkfifo_then_cancel(path: object, mode: int) -> None:
        real_mkfifo(path, mode)
        raise KeyboardInterrupt

    monkeypatch.setattr(_generation_private.os, "mkfifo", mkfifo_then_cancel)

    with pytest.raises(click.ClickException, match="original files remain"):
        _generation_files._restore_backup_after_failure(
            backup,
            target,
            no_overwrite=True,
        )

    assert not (target / ".quickscale" / "pipe").exists()
    assert stat.S_ISFIFO(os.lstat(backup / ".quickscale" / "pipe").st_mode)
    leftovers = list(target.glob(".qs-fifo-*"))
    assert len(leftovers) == 1
    _generation_files._remove_stale_apply_staging(target)
    assert not list(target.glob(".qs-fifo-*"))


def test_f003_readable_source_is_not_chmodded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-003: a readable source is copied without a permission write."""
    source = tmp_path / "private.txt"
    source.write_text("secret\n")
    source.chmod(0o040)
    output = io.BytesIO()
    real_open = open

    def fake_open(path: object, mode: str = "r", *args: object, **kwargs: object):
        if Path(path) == source and mode == "rb":
            return io.BytesIO(b"secret\n")
        return real_open(path, mode, *args, **kwargs)  # type: ignore[arg-type]

    chmods: list[tuple[object, ...]] = []
    monkeypatch.setattr("builtins.open", fake_open)
    monkeypatch.setattr(
        _generation_files.os,
        "chmod",
        lambda *args: chmods.append(args),
    )

    _generation_files._copy_regular_source(source, output, 0o040)

    assert output.getvalue() == b"secret\n"
    assert chmods == []


def test_stale_fifo_restore_copy_is_removed(tmp_path: Path) -> None:
    """A leftover private FIFO restore copy is recognized and removed."""
    output = tmp_path / "myapp"
    output.mkdir()
    fifo = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    os.mkfifo(fifo)

    assert _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert not fifo.exists()


def test_stale_fifo_name_regular_file_is_preserved(tmp_path: Path) -> None:
    """A regular file with the private FIFO name is not apply-owned."""
    output = tmp_path / "myapp"
    output.mkdir()
    user_file = output / ".qs-fifo-aaaaaaaaaaaaaaaa"
    user_file.write_text("user notes\n")

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert user_file.read_text() == "user notes\n"


def _alias_usable(directory: Path) -> bool:
    """Return whether an opened directory has a traversable /dev/fd alias."""
    descriptor = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return Path(f"/dev/fd/{descriptor}").is_dir()
    finally:
        os.close(descriptor)


def test_stale_cleanup_is_bound_to_the_opened_target(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """F-111: a replaced pathname never redirects cleanup into a successor."""
    if not _alias_usable(tmp_path):
        pytest.skip("no traversable /dev/fd alias on this host")
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()
    identity = (output.stat().st_dev, output.stat().st_ino)
    moved = tmp_path / "moved"
    monkeypatch.setattr(
        _generation_stale_cleanup,
        "_bound_directory",
        lambda descriptor: Path(f"/dev/fd/{descriptor}"),
    )

    def replace_target() -> None:
        output.rename(moved)
        output.mkdir()
        (output / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()

    _generation_files._remove_stale_apply_staging(
        output,
        verify=replace_target,
        expected_identity=identity,
    )

    assert (output / ".qs-probe-aaaaaaaaaaaaaaaa").is_dir()
    assert not (moved / ".qs-probe-aaaaaaaaaaaaaaaa").exists()


def test_stale_cleanup_refuses_a_replaced_target(tmp_path: Path) -> None:
    """F-111: a replaced target is refused before cleanup."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()
    identity = (output.stat().st_dev, output.stat().st_ino)
    moved = tmp_path / "moved"
    output.rename(moved)
    output.mkdir()
    (output / ".qs-probe-aaaaaaaaaaaaaaaa").mkdir()

    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _generation_files._remove_stale_apply_staging(
            output,
            expected_identity=identity,
        )

    assert (output / ".qs-probe-aaaaaaaaaaaaaaaa").is_dir()


def test_stale_marker_with_operator_notes_is_preserved(tmp_path: Path) -> None:
    """A marker-named file with ordinary text is not ownership evidence."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / ".qs-owner-bbbbbbbbbbbb").write_text("operator notes\n")

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert (staged / ".qs-owner-bbbbbbbbbbbb").read_text() == "operator notes\n"
    assert staged.exists()


def test_stale_publish_with_probe_children_is_preserved(tmp_path: Path) -> None:
    """A publish-named directory holding probe children is not apply-owned."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / ".quickscale").mkdir()
    staged = output / ".qs-publish-aaaaaaaaaaaaaaaa"
    staged.mkdir()
    (staged / "source").mkdir()

    assert not _generation._target_is_publishable_empty(output)
    _generation_files._remove_stale_apply_staging(output)

    assert (staged / "source").is_dir()
    assert staged.exists()


def test_stale_payload_added_after_classification_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A payload added after classification is put back, never deleted."""
    output = tmp_path / "myapp"
    output.mkdir()
    probe = output / ".qs-probe-aaaaaaaaaaaaaaaa"
    probe.mkdir()
    real_classify = _generation_private._stale_apply_entry

    def classify_then_add(entry: Path) -> tuple[str, str | None, str | None] | None:
        recognised = real_classify(entry)
        (entry / "notes.txt").write_text("late\n")
        return recognised

    monkeypatch.setattr(
        _generation_private,
        "_stale_apply_entry",
        classify_then_add,
    )

    with pytest.raises(click.ClickException, match="Could not remove"):
        _generation_files._remove_stale_apply_staging(output)

    assert (probe / "notes.txt").read_text() == "late\n"
    assert probe.exists()
