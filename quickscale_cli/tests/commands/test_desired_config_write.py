"""The desired-config writer's atomic replacement contract and its callers.

A failed write or replacement must leave the previous ``quickscale.yml`` bytes
in place: the new text is staged in a sibling temporary file, reopened through
the same validator, and moved over the destination in one step.  Every plan
flow and apply normalization write goes through that one owner.
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace

import click
import pytest
import yaml
from click.testing import CliRunner

import quickscale_cli.commands._config as _config
import quickscale_cli.commands._context as _context
import quickscale_cli.commands._config_write as _config_write
import quickscale_cli.commands._plan_shared as _plan_shared
import quickscale_cli.commands._plan_validation as _plan_validation
import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.commands._plan_add as _plan_add
import quickscale_cli.commands._plan_new_project as _plan_new_project
import quickscale_cli.commands._plan_reconfigure as _plan_reconfigure
import quickscale_core.utils.theme_validation as _theme_validation
from quickscale_cli.commands import _generation, _generation_files
from quickscale_cli.commands import _generation_snapshot as _snapshot
from quickscale_cli.commands.apply_command import apply
from quickscale_cli.commands.plan_command import plan
from quickscale_core.schema.config_schema import validate_config

_ORIGINAL = (
    'version: "1"\n'
    "project:\n"
    "  slug: myapp\n"
    "  package: myapp\n"
    "  theme: showcase_react\n"
    "docker:\n"
    "  start: false\n"
)

_UPDATED = _ORIGINAL.replace("start: false", "start: true")

_REAL_FDOPEN = os.fdopen


def _interrupted_replace(source: Path, destination: Path) -> None:
    raise OSError("interrupted before the atomic replace")


def _failing_handle_write(descriptor: int, *args: object, **kwargs: object):
    class _InterruptingHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def write(self, data: str) -> int:
            self._handle.write(data[:1])
            raise OSError("interrupted mid-write")

    return _InterruptingHandle(_REAL_FDOPEN(descriptor, *args, **kwargs))


def test_write_uses_a_sibling_temp_file_and_replaces(tmp_path, monkeypatch) -> None:
    """The validated text moves from a sibling temp file over the target."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    replacements = []
    real_replace = _config_write.os.replace

    def _record_replace(source, destination):
        replacements.append((Path(source), Path(destination)))
        real_replace(source, destination)

    monkeypatch.setattr(_config_write.os, "replace", _record_replace)

    _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _UPDATED
    assert len(replacements) == 1
    source, destination = replacements[0]
    assert destination == target
    assert source.parent == target.parent
    assert source != target
    assert not source.exists()


def test_interrupted_replace_leaves_the_original_intact(tmp_path, monkeypatch) -> None:
    """An interruption before the replace leaves the original and no litter."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(OSError, match="interrupted"):
        _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_interrupted_handle_write_leaves_the_original_intact(
    tmp_path, monkeypatch
) -> None:
    """An interruption mid-write leaves the original and no partial temp file."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    monkeypatch.setattr(_config_write.os, "fdopen", _failing_handle_write)

    with pytest.raises(OSError, match="interrupted mid-write"):
        _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("mode", [0o600, 0o640, 0o664, 0o2750])
def test_rewrite_preserves_the_targets_permission_bits(tmp_path, mode) -> None:
    """A successful rewrite leaves the target's permission bits unchanged."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(mode)

    _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _UPDATED
    assert stat.S_IMODE(target.stat().st_mode) == mode


def test_new_file_follows_the_process_umask(tmp_path) -> None:
    """A new destination gets the mode an ordinary create would give it."""
    current_umask = os.umask(0)
    os.umask(current_umask)
    target = tmp_path / "quickscale.yml"

    _config_write._write_desired_config(target, _UPDATED)

    assert stat.S_IMODE(target.stat().st_mode) == 0o666 & ~current_umask


def test_invalid_yaml_is_refused_before_the_destination_changes(
    tmp_path, monkeypatch
) -> None:
    """Content the same parser rejects never reaches the destination."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(click.ClickException, match="invalid desired configuration"):
        _config_write._write_desired_config(target, "project: [not, a, mapping]\n")

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_symlinked_destination_keeps_its_link(tmp_path) -> None:
    """A symlinked quickscale.yml keeps the link and updates its target."""
    real_directory = tmp_path / "shared"
    real_directory.mkdir()
    real_target = real_directory / "desired.yml"
    real_target.write_text(_ORIGINAL)
    real_target.chmod(0o640)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(real_target)

    _config_write._write_desired_config(link, _UPDATED)

    assert link.is_symlink()
    assert link.read_text() == _UPDATED
    assert real_target.read_text() == _UPDATED
    assert stat.S_IMODE(real_target.stat().st_mode) == 0o640
    assert list(real_directory.iterdir()) == [real_target]


def test_written_config_reopens_through_the_same_parser(tmp_path) -> None:
    """A successful write leaves a file the config validator accepts."""
    target = tmp_path / "quickscale.yml"

    _config_write._write_desired_config(target, _UPDATED)

    reopened = validate_config(target.read_text())
    assert reopened.project.slug == "myapp"
    assert reopened.docker.start is True


def test_new_project_save_keeps_prior_bytes_when_replacement_fails(
    tmp_path, monkeypatch
) -> None:
    """The new-project save cannot truncate an existing configuration."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(OSError, match="interrupted"):
        _plan_new_project._save_config_with_validation(_UPDATED, target)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_add_save_keeps_prior_bytes_when_replacement_fails(
    tmp_path, monkeypatch
) -> None:
    """Adding modules cannot truncate the previous configuration."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    monkeypatch.setattr(
        _plan_add._interaction, "confirm_or_cancel", lambda *args, **kwargs: None
    )
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(OSError, match="interrupted"):
        _plan_add._preview_and_save_added_config(
            tmp_path, _UPDATED, ["blog"], non_interactive=True
        )

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_reconfigure_save_keeps_prior_bytes_when_replacement_fails(
    tmp_path, monkeypatch
) -> None:
    """Reconfiguring cannot truncate the previous configuration."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    existing_config = validate_config(_ORIGINAL)
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(OSError, match="interrupted"):
        _plan_reconfigure._handle_reconfigure(
            tmp_path,
            existing_config,
            non_interactive=True,
        )

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_normalization_failure_keeps_prior_bytes(tmp_path, monkeypatch) -> None:
    """A normalized module block is not published when the replace fails."""
    target = tmp_path / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    target.write_text(original)
    qs_config = _config._load_and_validate_config(
        target, write_normalized=False, source_text=original
    )
    monkeypatch.setattr(_config_write.os, "replace", _interrupted_replace)

    with pytest.raises(click.ClickException, match="Failed to normalize"):
        _config._persist_normalized_desired_config(
            target, qs_config, expected_source=original
        )

    assert target.read_text() == original
    assert list(tmp_path.iterdir()) == [target]


def test_generation_snapshot_admits_the_config_owners_replacement(tmp_path) -> None:
    """The fresh-target snapshot accepts its own one-file config replacement."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    (tmp_path / "README.md").write_text("generated\n")
    admitted = _snapshot._target_entry_snapshot(tmp_path)

    written = _config_write._write_desired_config(target, _UPDATED)
    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path, admitted, target, written.text, written.identity
    )

    assert refreshed != admitted
    _snapshot._verify_target_entry_snapshot(tmp_path, refreshed)


def test_generation_snapshot_refuses_another_entries_change(tmp_path) -> None:
    """Only the preserved configuration may change identity before publication."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    other = tmp_path / "README.md"
    other.write_text("generated\n")
    admitted = _snapshot._target_entry_snapshot(tmp_path)

    written = _config_write._write_desired_config(target, _UPDATED)
    replacement = tmp_path / ".README.replacement"
    replacement.write_text("replaced\n")
    previous_inode = other.stat().st_ino
    os.replace(replacement, other)
    assert other.stat().st_ino != previous_inode
    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path, admitted, target, written.text, written.identity
    )

    assert refreshed == admitted
    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _snapshot._verify_target_entry_snapshot(tmp_path, refreshed)


def test_generation_snapshot_refuses_unreported_config_text(tmp_path) -> None:
    """A config replacement is admitted only for the text this run wrote."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    admitted = _snapshot._target_entry_snapshot(tmp_path)

    written = _config_write._write_desired_config(target, _UPDATED)
    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path, admitted, target, _ORIGINAL, written.identity
    )

    assert refreshed == admitted
    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _snapshot._verify_target_entry_snapshot(tmp_path, refreshed)


def test_generation_snapshot_refuses_a_same_text_replacement(tmp_path) -> None:
    """A byte-identical replacement under a new inode is not this run's write."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    admitted = _snapshot._target_entry_snapshot(tmp_path)
    admitted_inode = {name: inode for name, device, inode in admitted}["quickscale.yml"]

    # Keep the replacement alive across the writer's own replace so its inode
    # differs from both the admitted and the written identities.
    replacement = tmp_path / ".quickscale.replacement"
    replacement.write_text(_UPDATED)
    written = _config_write._write_desired_config(target, _UPDATED)
    os.replace(replacement, target)
    assert target.stat().st_ino not in {admitted_inode, written.identity[1]}

    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path, admitted, target, written.text, written.identity
    )

    assert refreshed == admitted
    with pytest.raises(click.ClickException, match="changed while apply prepared"):
        _snapshot._verify_target_entry_snapshot(tmp_path, refreshed)


def test_edit_saved_during_staging_is_refused(tmp_path, monkeypatch) -> None:
    """A destination changed after the caller read it is never overwritten."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_fsync = os.fsync

    def _edit_then_fsync(descriptor: int) -> None:
        target.write_text(edited)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _edit_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited
    assert list(tmp_path.iterdir()) == [target]


def test_normalization_does_not_overwrite_a_later_edit(tmp_path, monkeypatch) -> None:
    """The normalized write rechecks the source at its publication boundary."""
    target = tmp_path / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    target.write_text(original)
    qs_config = _config._load_and_validate_config(
        target, write_normalized=False, source_text=original
    )
    edited = original + "# user edit\n"
    real_fsync = os.fsync

    def _edit_then_fsync(descriptor: int) -> None:
        target.write_text(edited)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _edit_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config._persist_normalized_desired_config(
            target, qs_config, expected_source=original
        )

    assert target.read_text() == edited
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.skipif(
    os.geteuid() == 0, reason="root bypasses the destination write check"
)
def test_read_only_destination_is_refused(tmp_path) -> None:
    """A destination the prior writer could not open stays unwritten."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o444)

    with pytest.raises(click.ClickException, match="read-only desired configuration"):
        _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_rewrite_preserves_the_targets_owner_and_group(tmp_path, monkeypatch) -> None:
    """The stage takes the destination's owner and group before the replace."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    before = target.stat()
    chown_calls = []
    real_chown = os.chown

    def _record_chown(path, uid, gid) -> None:
        chown_calls.append((uid, gid))
        real_chown(path, uid, gid)

    monkeypatch.setattr(_config_write.os, "chown", _record_chown)

    _config_write._write_desired_config(target, _UPDATED)

    assert chown_calls == [(before.st_uid, before.st_gid)]
    after = target.stat()
    assert (after.st_uid, after.st_gid) == (before.st_uid, before.st_gid)


def test_unpreservable_ownership_is_refused(tmp_path, monkeypatch) -> None:
    """A destination whose ownership cannot be kept is not replaced."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)

    def _refuse_chown(*args: object, **kwargs: object) -> None:
        raise PermissionError("chown refused")

    monkeypatch.setattr(_config_write.os, "chown", _refuse_chown)

    with pytest.raises(click.ClickException, match="ownership cannot be preserved"):
        _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_staging_is_readable_under_a_restrictive_umask(tmp_path) -> None:
    """A write-only stage from the umask is made readable for its parse check."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    previous_umask = os.umask(0o400)
    try:
        _config_write._write_desired_config(target, _UPDATED)
    finally:
        os.umask(previous_umask)

    assert target.read_text() == _UPDATED


def test_edit_saved_during_metadata_preparation_is_refused(
    tmp_path, monkeypatch
) -> None:
    """The final live-source check follows every stage-metadata operation."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_chown = os.chown

    def _edit_then_chown(path, uid, gid) -> None:
        target.write_text(edited)
        real_chown(path, uid, gid)

    monkeypatch.setattr(_config_write.os, "chown", _edit_then_chown)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited
    assert list(tmp_path.iterdir()) == [target]


def test_access_acl_is_preserved(tmp_path) -> None:
    """A named POSIX ACL survives the atomic replacement."""
    if not hasattr(os, "getxattr") or not shutil.which("setfacl"):
        pytest.skip("POSIX ACL tooling is unavailable")
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    try:
        subprocess.run(
            ["setfacl", "-m", "g:1234:r", str(target)],
            check=True,
            capture_output=True,
        )
        before = os.getxattr(target, "system.posix_acl_access")
        before_mode = stat.S_IMODE(target.stat().st_mode)
    except OSError, subprocess.CalledProcessError:
        pytest.skip("the filesystem does not support POSIX ACLs")

    _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _UPDATED
    assert os.getxattr(target, "system.posix_acl_access") == before
    assert stat.S_IMODE(target.stat().st_mode) == before_mode


def test_non_regular_destination_is_refused(tmp_path) -> None:
    """A FIFO at the desired-config path is not replaced by a regular file."""
    target = tmp_path / "quickscale.yml"
    os.mkfifo(target)

    with pytest.raises(click.ClickException, match="non-regular desired"):
        _config_write._write_desired_config(target, _UPDATED)

    assert stat.S_ISFIFO(target.stat().st_mode)
    assert list(tmp_path.iterdir()) == [target]


def test_backup_verification_refuses_a_same_text_config_replacement(
    tmp_path,
) -> None:
    """A preserved config replaced during backup refuses before publication."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    other = tmp_path / "README.md"
    other.write_text("generated\n")
    admitted = _snapshot._target_entry_snapshot(tmp_path)
    backup = tmp_path.with_name(f"{tmp_path.name}-backup")
    backup.mkdir()
    os.replace(other, backup / other.name)

    replacement = tmp_path / ".quickscale.replacement"
    replacement.write_text(_ORIGINAL)
    os.replace(replacement, target)

    with pytest.raises(click.ClickException, match="changed while apply backed it up"):
        _snapshot._verify_backup_paths(
            backup, tmp_path, admitted, frozenset({target.name})
        )

    assert target.read_text() == _ORIGINAL


def test_render_time_same_text_replacement_is_refused(tmp_path) -> None:
    """A same-text replacement before normalization is not the source read."""
    target = tmp_path / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    target.write_text(original)
    qs_config = _config._load_and_validate_config(
        target, write_normalized=False, source_text=original
    )
    original_identity = (target.stat().st_dev, target.stat().st_ino)

    replacement = tmp_path / ".quickscale.replacement"
    replacement.write_text(original)
    os.replace(replacement, target)
    editor_identity = (target.stat().st_dev, target.stat().st_ino)
    assert editor_identity != original_identity

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _config._persist_normalized_desired_config(
            target,
            qs_config,
            expected_source=original,
            expected_identity=original_identity,
        )

    assert target.read_text() == original
    assert (target.stat().st_dev, target.stat().st_ino) == editor_identity


def test_acl_absence_is_preserved_under_a_default_acl_directory(tmp_path) -> None:
    """A stage never keeps an access ACL the original file did not have."""
    if not hasattr(os, "getxattr") or not shutil.which("setfacl"):
        pytest.skip("POSIX ACL tooling is unavailable")
    directory = tmp_path / "project"
    directory.mkdir()
    try:
        subprocess.run(
            ["setfacl", "-d", "-m", "g:1234:r", str(directory)],
            check=True,
            capture_output=True,
        )
    except OSError, subprocess.CalledProcessError:
        pytest.skip("the filesystem does not support POSIX ACLs")
    target = directory / "quickscale.yml"
    target.write_text(_ORIGINAL)
    try:
        os.removexattr(target, "system.posix_acl_access")
    except OSError:
        pytest.skip("the destination did not inherit an access ACL")
    with pytest.raises(OSError):
        os.getxattr(target, "system.posix_acl_access")

    _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _UPDATED
    with pytest.raises(OSError):
        os.getxattr(target, "system.posix_acl_access")


def test_non_regular_destination_appearing_during_staging_is_refused(
    tmp_path, monkeypatch
) -> None:
    """A FIFO that arrives during the stage is not replaced by regular YAML."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    real_fsync = os.fsync

    def _fifo_then_fsync(descriptor: int) -> None:
        target.unlink()
        os.mkfifo(target)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _fifo_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED)

    assert stat.S_ISFIFO(target.stat().st_mode)


def test_new_project_save_refuses_a_source_changed_after_the_preview(
    tmp_path,
) -> None:
    """The new-project save defends the file the overwrite prompt inspected."""
    target = tmp_path / "quickscale.yml"
    later = _ORIGINAL + "# later edit\n"
    target.write_text(later)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _plan_new_project._save_config_with_validation(
            _UPDATED, target, expected_source=_ORIGINAL
        )

    assert target.read_text() == later


def test_add_save_refuses_a_source_changed_after_the_preview(
    tmp_path, monkeypatch
) -> None:
    """The add-modules save defends the file the preview was built from."""
    target = tmp_path / "quickscale.yml"
    later = _ORIGINAL + "# later edit\n"
    target.write_text(later)
    monkeypatch.setattr(
        _plan_add._interaction, "confirm_or_cancel", lambda *args, **kwargs: None
    )

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _plan_add._preview_and_save_added_config(
            tmp_path,
            _UPDATED,
            ["blog"],
            non_interactive=True,
            expected_source=_ORIGINAL,
        )

    assert target.read_text() == later


def test_reconfigure_save_refuses_a_source_changed_after_the_preview(
    tmp_path,
) -> None:
    """The reconfigure save defends the file the preview was built from."""
    target = tmp_path / "quickscale.yml"
    later = _ORIGINAL + "# later edit\n"
    target.write_text(later)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _plan_reconfigure._handle_reconfigure(
            tmp_path,
            validate_config(_ORIGINAL),
            non_interactive=True,
            expected_source=_ORIGINAL,
        )

    assert target.read_text() == later


def test_swap_refuses_a_config_replacement_during_backup_verification(
    tmp_path, monkeypatch
) -> None:
    """The swap rechecks the preserved config's identity before its final move."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text(_ORIGINAL)
    readme = output / "README.md"
    readme.write_text("original\n")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_verify = _generation_files._verify_backup_paths
    editor_identities: list[tuple[int, int]] = []

    def _replace_during_verification(backup, target, snapshot, preserved) -> None:
        real_verify(backup, target, snapshot, preserved)
        replacement = target / ".quickscale.replacement"
        replacement.write_text((target / "quickscale.yml").read_text())
        os.replace(replacement, target / "quickscale.yml")
        editor_identities.append(
            (
                (target / "quickscale.yml").stat().st_dev,
                (target / "quickscale.yml").stat().st_ino,
            )
        )

    monkeypatch.setattr(
        _generation_files, "_verify_backup_paths", _replace_during_verification
    )
    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))

    with pytest.raises(click.ClickException, match="changed while apply backed it up"):
        _generation._swap_generated_project(
            qs_config,
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert editor_identities
    assert config.read_text() == _ORIGINAL
    assert (config.stat().st_dev, config.stat().st_ino) == editor_identities[0]
    assert readme.read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_edit_saved_during_the_final_read_is_refused(tmp_path, monkeypatch) -> None:
    """A save landing during the final read is caught by the post-read lstat."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_fdopen = _config_write.os.fdopen

    class _ReplacingHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def fileno(self) -> int:
            return self._handle.fileno()

        def read(self) -> str:
            data = self._handle.read()
            replacement = tmp_path / ".quickscale.replacement"
            replacement.write_text(edited)
            os.replace(replacement, target)
            return data

    def _replacing_fdopen(descriptor, *args, **kwargs):
        handle = real_fdopen(descriptor, *args, **kwargs)
        if args and args[0] == "r":
            return _ReplacingHandle(handle)
        return handle

    monkeypatch.setattr(_config_write.os, "fdopen", _replacing_fdopen)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited
    assert list(tmp_path.iterdir()) == [target]


def test_force_apply_refuses_a_render_time_config_replacement(
    tmp_path, monkeypatch
) -> None:
    """The public force-apply path refuses a same-text editor save while rendering."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    config.write_text(original)
    editor_identities: list[tuple[int, int]] = []

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        replacement = project / ".quickscale.replacement"
        replacement.write_text(original)
        os.replace(replacement, config)
        info = config.stat()
        editor_identities.append((info.st_dev, info.st_ino))
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "changed while apply waited for the project lock" in result.output
    assert editor_identities
    assert config.read_text() == original
    assert (config.stat().st_dev, config.stat().st_ino) == editor_identities[0]
    assert not (project / "manage.py").exists()


def test_force_apply_refuses_a_render_time_line_ending_save(
    tmp_path, monkeypatch
) -> None:
    """An in-place CRLF save during rendering refuses instead of matching text."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    config.write_text(original)
    saved = original.replace("\n", "\r\n").encode("utf-8")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        # An editor saves the same YAML in place with CRLF line endings.
        config.write_bytes(saved)
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "changed while apply waited for the project lock" in result.output
    assert config.read_bytes() == saved
    assert not (project / "manage.py").exists()


def test_new_project_plan_keeps_an_edit_saved_at_the_overwrite_prompt(
    tmp_path, monkeypatch
) -> None:
    """The overwrite prompt inspects the file before asking, so a save survives."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    config.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _edit_then_confirm(prompt, **kwargs) -> None:
        if "Overwrite?" in prompt:
            config.write_text(edited)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _edit_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert config.read_text() == edited


def test_new_file_matches_ordinary_creation_under_a_default_acl(tmp_path) -> None:
    """A new file keeps the mode and ACL ordinary creation would produce."""
    if not hasattr(os, "getxattr") or not shutil.which("setfacl"):
        pytest.skip("POSIX ACL tooling is unavailable")
    directory = tmp_path / "project"
    directory.mkdir()
    try:
        subprocess.run(
            ["setfacl", "-d", "-m", "u::rw-,g::r--,o::---", str(directory)],
            check=True,
            capture_output=True,
        )
    except OSError, subprocess.CalledProcessError:
        pytest.skip("the filesystem does not support POSIX ACLs")
    ordinary = directory / "ordinary.yml"
    ordinary.write_text(_ORIGINAL)
    target = directory / "quickscale.yml"

    _config_write._write_desired_config(target, _UPDATED)

    assert stat.S_IMODE(target.stat().st_mode) == stat.S_IMODE(ordinary.stat().st_mode)


def test_symlink_retarget_during_staging_is_refused(tmp_path, monkeypatch) -> None:
    """Retargeting the requested link during staging refuses before replacement."""
    first = tmp_path / "first.yml"
    first.write_text(_ORIGINAL)
    second = tmp_path / "second.yml"
    second.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(first)
    real_fsync = os.fsync

    def _retarget_then_fsync(descriptor: int) -> None:
        link.unlink()
        link.symlink_to(second)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _retarget_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(link, _UPDATED, expected_source=_ORIGINAL)

    assert first.read_text() == _ORIGINAL
    assert second.read_text() == _ORIGINAL
    assert link.is_symlink()


def test_in_place_edit_before_the_closing_lstat_is_refused(
    tmp_path, monkeypatch
) -> None:
    """An in-place save between the read and the closing lstat refuses."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_open = Path.open
    real_fdopen = _config_write.os.fdopen

    class _EditingHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def fileno(self) -> int:
            return self._handle.fileno()

        def read(self) -> str:
            data = self._handle.read()
            with real_open(target, "w", encoding="utf-8") as in_place:
                in_place.write(edited)
            return data

    def _editing_fdopen(descriptor, *args, **kwargs):
        handle = real_fdopen(descriptor, *args, **kwargs)
        if args and args[0] == "r":
            return _EditingHandle(handle)
        return handle

    monkeypatch.setattr(_config_write.os, "fdopen", _editing_fdopen)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited


def test_new_project_plan_refuses_a_file_created_during_the_wizard(
    tmp_path, monkeypatch
) -> None:
    """A configuration that appears during the wizard is never clobbered."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    created = _ORIGINAL
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _create_then_confirm(prompt, **kwargs) -> None:
        if "Save configuration?" in prompt:
            config.write_text(created)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _create_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(plan, ["myapp"], input="\n1\n\ny\ny\nn\ny\n")

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert config.read_text() == created


def test_plan_snapshot_does_not_read_a_non_regular_output(
    tmp_path, monkeypatch
) -> None:
    """A FIFO at a custom output path is refused without a blocking read."""
    fifo = tmp_path / "out.yml"
    os.mkfifo(fifo)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "non-regular desired configuration" in result.output
    assert stat.S_ISFIFO(fifo.stat().st_mode)


def test_in_place_edit_at_backup_verification_refuses_and_rolls_back(
    tmp_path, monkeypatch
) -> None:
    """A text edit at the backup boundary refuses inside the rollback scope."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text(_ORIGINAL)
    readme = output / "README.md"
    readme.write_text("original\n")
    edited = _ORIGINAL + "# user edit\n"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _check_desired() -> None:
        if config.read_text() != _ORIGINAL:
            raise click.ClickException("desired configuration changed")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_verify = _generation_files._verify_backup_paths

    def _edit_at_verification(backup, target, snapshot, preserved) -> None:
        real_verify(backup, target, snapshot, preserved)
        (target / "quickscale.yml").write_text(edited)

    monkeypatch.setattr(
        _generation_files, "_verify_backup_paths", _edit_at_verification
    )
    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))

    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _generation._swap_generated_project(
            qs_config,
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=_check_desired,
        )

    assert config.read_text() == edited
    assert readme.read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_rewrite_stage_is_private_before_publication(tmp_path, monkeypatch) -> None:
    """A rewrite never exposes new config bytes at the old file's mode."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o600)
    observed: list[int] = []
    real_fsync = os.fsync

    def _inspect_stage(descriptor: int) -> None:
        observed.extend(
            stat.S_IMODE(path.stat().st_mode) for path in tmp_path.glob(".*.tmp")
        )
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _inspect_stage)

    _config_write._write_desired_config(target, _UPDATED)

    assert observed == [0o600]
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_symlink_retarget_during_the_final_read_is_refused(
    tmp_path, monkeypatch
) -> None:
    """Retargeting the link after the read refuses before the replacement."""
    first = tmp_path / "first.yml"
    first.write_text(_ORIGINAL)
    second = tmp_path / "second.yml"
    second.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(first)
    real_fdopen = _config_write.os.fdopen

    class _RetargetHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def fileno(self) -> int:
            return self._handle.fileno()

        def read(self) -> str:
            data = self._handle.read()
            link.unlink()
            link.symlink_to(second)
            return data

    def _retargeting_fdopen(descriptor, *args, **kwargs):
        handle = real_fdopen(descriptor, *args, **kwargs)
        if args and args[0] == "r":
            return _RetargetHandle(handle)
        return handle

    monkeypatch.setattr(_config_write.os, "fdopen", _retargeting_fdopen)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(link, _UPDATED, expected_source=_ORIGINAL)

    assert first.read_text() == _ORIGINAL
    assert second.read_text() == _ORIGINAL
    assert link.is_symlink()


def test_permission_change_during_the_final_read_is_refused(
    tmp_path, monkeypatch
) -> None:
    """A chmod after the read is not overwritten by the writer's old mode."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o664)
    edited_mode = 0o600
    real_fdopen = _config_write.os.fdopen

    class _ChmodHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def fileno(self) -> int:
            return self._handle.fileno()

        def read(self) -> str:
            data = self._handle.read()
            target.chmod(edited_mode)
            return data

    def _chmod_fdopen(descriptor, *args, **kwargs):
        handle = real_fdopen(descriptor, *args, **kwargs)
        if args and args[0] == "r":
            return _ChmodHandle(handle)
        return handle

    monkeypatch.setattr(_config_write.os, "fdopen", _chmod_fdopen)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert stat.S_IMODE(target.stat().st_mode) == edited_mode


def test_plan_snapshot_reports_a_fifo_without_reading(tmp_path) -> None:
    """The snapshot never blocks on a non-regular output path."""
    fifo = tmp_path / "quickscale.yml"
    os.mkfifo(fifo)

    snapshot = _plan_shared._snapshot_config_source(fifo)

    assert snapshot.absent is False
    assert snapshot.source is None


def test_in_place_edit_after_the_move_is_rolled_back(tmp_path, monkeypatch) -> None:
    """An edit after the move refuses and rolls the installed project back."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text(_ORIGINAL)
    readme = output / "README.md"
    readme.write_text("original\n")
    edited = _ORIGINAL + "# user edit\n"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _check_desired() -> None:
        if config.read_text() != _ORIGINAL:
            raise click.ClickException("desired configuration changed")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_move = _generation_files._move_staged_project_items

    def _move_then_edit(temp, target, preserved, **kwargs):
        installed = real_move(temp, target, preserved, **kwargs)
        (target / "quickscale.yml").write_text(edited)
        return installed

    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", _move_then_edit
    )
    qs_config = SimpleNamespace(project=SimpleNamespace(slug="myapp"))

    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _generation._swap_generated_project(
            qs_config,
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=_check_desired,
        )

    assert config.read_text() == edited
    assert readme.read_text() == "original\n"
    assert not (output / "manage.py").exists()


def test_force_apply_rolls_back_an_edit_after_the_move(tmp_path, monkeypatch) -> None:
    """The real apply path rolls back when the post-move text check fails."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    config.write_text(original)
    edited = original + "# user edit\n"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_move = _generation_files._move_staged_project_items

    def _move_then_edit(temp, target, preserved, **kwargs):
        installed = real_move(temp, target, preserved, **kwargs)
        (target / "quickscale.yml").write_text(edited)
        return installed

    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", _move_then_edit
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert config.read_text() == edited
    assert not (project / "manage.py").exists()
    assert not (project / ".git").exists()


def test_plan_overwrites_an_undecodable_output_after_confirmation(
    tmp_path, monkeypatch
) -> None:
    """A confirmed overwrite still works when the old bytes are not UTF-8."""
    target = tmp_path / "out.yml"
    target.write_bytes(b"\xff\xfe")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code == 0
    assert "myapp" in target.read_text()


def test_permission_change_before_the_final_read_is_refused(
    tmp_path, monkeypatch
) -> None:
    """A chmod before the proof's read is not overwritten by the old mode."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o664)
    edited_mode = 0o600
    real_fdopen = _config_write.os.fdopen

    def _chmod_fdopen(descriptor, *args, **kwargs):
        handle = real_fdopen(descriptor, *args, **kwargs)
        if args and args[0] == "r":
            target.chmod(edited_mode)
        return handle

    monkeypatch.setattr(_config_write.os, "fdopen", _chmod_fdopen)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert stat.S_IMODE(target.stat().st_mode) == edited_mode


def test_symlink_replaced_by_regular_file_during_staging_is_refused(
    tmp_path, monkeypatch
) -> None:
    """Replacing the requested link with a regular file refuses."""
    first = tmp_path / "first.yml"
    first.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(first)
    replacement_text = _ORIGINAL + "# editor\n"
    real_fsync = os.fsync

    def _regular_then_fsync(descriptor: int) -> None:
        link.unlink()
        link.write_text(replacement_text)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _regular_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(link, _UPDATED, expected_source=_ORIGINAL)

    assert first.read_text() == _ORIGINAL
    assert link.read_text() == replacement_text


def test_reconfigure_detection_never_blocks_on_a_fifo(tmp_path, monkeypatch) -> None:
    """--reconfigure reports the missing config instead of opening a FIFO."""
    config = tmp_path / "quickscale.yml"
    os.mkfifo(config)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(plan, ["--reconfigure", "--yes"])

    assert result.exit_code != 0
    assert stat.S_ISFIFO(config.stat().st_mode)


def test_detection_parses_the_admitted_snapshot_without_reopening(
    tmp_path, monkeypatch
) -> None:
    """Project detection uses the snapshot rather than a second blocking read."""
    config = tmp_path / "quickscale.yml"
    os.mkfifo(config)
    monkeypatch.chdir(tmp_path)

    project_path, existing = _plan_validation._detect_existing_project(
        source_snapshot=_plan_shared._ConfigSourceSnapshot(None, None, False)
    )

    assert project_path == tmp_path
    assert existing is None


def test_force_apply_rolls_back_a_same_text_replacement_after_the_move(
    tmp_path, monkeypatch
) -> None:
    """A same-text new-inode replacement during the move refuses and rolls back."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    original = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
        "modules:\n"
        "  backups:\n"
        '    naming_prefix: " db "\n'
        "docker:\n"
        "  start: false\n"
    )
    config.write_text(original)
    editor_identities: list[tuple[int, int]] = []

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_move = _generation_files._move_staged_project_items

    def _move_then_replace(temp, target, preserved, **kwargs):
        installed = real_move(temp, target, preserved, **kwargs)
        live = target / "quickscale.yml"
        replacement = target / ".config.replacement"
        replacement.write_text(live.read_text())
        os.replace(replacement, live)
        info = live.stat()
        editor_identities.append((info.st_dev, info.st_ino))
        return installed

    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", _move_then_replace
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert editor_identities
    assert (config.stat().st_dev, config.stat().st_ino) == editor_identities[0]
    assert not (project / "manage.py").exists()
    assert not (project / ".git").exists()


def test_plan_does_not_recreate_a_deleted_undecodable_output(
    tmp_path, monkeypatch
) -> None:
    """Deleting the undecodable output at the prompt refuses instead of recreating it."""
    target = tmp_path / "out.yml"
    target.write_bytes(b"\xff\xfe")
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _delete_then_confirm(prompt, **kwargs) -> None:
        if "Overwrite?" in prompt:
            target.unlink()
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _delete_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert not target.exists()


def test_post_check_cleanup_keeps_installed_entries_when_the_lock_is_lost(
    tmp_path,
) -> None:
    """A lost lock skips post-check cleanup so the new owner keeps the entries."""
    staged = tmp_path / "stage"
    staged.mkdir()
    (staged / "manage.py").write_text("# generated\n")
    output = tmp_path / "out"
    output.mkdir()
    phase = {"post": False}

    def _verify() -> None:
        if phase["post"]:
            raise click.ClickException("lock lost")

    def _post() -> None:
        phase["post"] = True
        raise click.ClickException("post refused")

    with pytest.raises(click.ClickException, match="post refused"):
        _generation_files._move_staged_project_items_with_post_check(
            staged, output, frozenset(), _verify, _post
        )

    assert (output / "manage.py").exists()


def test_plan_creates_the_referent_of_a_stable_dangling_link(
    tmp_path, monkeypatch
) -> None:
    """A stable dangling output link creates its referent and keeps the link."""
    target = tmp_path / "out.yml"
    referent = tmp_path / "config.yml"
    target.symlink_to(referent)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code == 0
    assert target.is_symlink()
    assert "myapp" in referent.read_text()


def test_plan_creates_the_referent_through_a_directory_only_link(
    tmp_path, monkeypatch
) -> None:
    """An intermediate link ending in a slash still reaches the new file."""
    storage = tmp_path / "storage"
    storage.mkdir()
    bridge = tmp_path / "bridge"
    bridge.symlink_to("storage/")
    target = tmp_path / "out.yml"
    target.symlink_to(bridge / "desired.yml")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code == 0, result.output
    assert target.is_symlink()
    assert "myapp" in (storage / "desired.yml").read_text()


def test_long_destination_name_uses_a_bounded_stage_name(tmp_path) -> None:
    """A destination at the filesystem name limit still gets a stage."""
    target = tmp_path / f"{'a' * 251}.yml"
    try:
        target.write_text(_ORIGINAL)
    except OSError:
        pytest.skip("filesystem name limit is below 255 bytes")

    _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _UPDATED
    assert list(tmp_path.iterdir()) == [target]


_REVIEW_CONFIG = (
    'version: "1"\n'
    "project:\n"
    "  slug: myapp\n"
    "  package: myapp\n"
    "  theme: showcase_react\n"
    "modules:\n"
    "  backups:\n"
    '    naming_prefix: " db "\n'
    "docker:\n"
    "  start: false\n"
)


def test_identity_only_overwrite_checks_prepared_permissions(
    tmp_path, monkeypatch
) -> None:
    """An overwrite without source text still refuses a changed destination mode."""
    target = tmp_path / "quickscale.yml"
    target.write_bytes(b"\xff\xfe")
    info = target.stat()
    edited_mode = 0o640
    real_fsync = os.fsync

    def _chmod_then_fsync(descriptor: int) -> None:
        target.chmod(edited_mode)
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _chmod_then_fsync)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(
            target,
            _UPDATED,
            expected_identity=(info.st_dev, info.st_ino),
        )

    assert target.read_bytes() == b"\xff\xfe"
    assert stat.S_IMODE(target.stat().st_mode) == edited_mode


@pytest.mark.timeout(5)
def test_reconfigure_does_not_reopen_the_inspected_config(tmp_path) -> None:
    """Reconfigure validates the inspected source without reopening a FIFO."""
    config = tmp_path / "quickscale.yml"
    os.mkfifo(config)

    with pytest.raises(click.ClickException, match="non-regular desired configuration"):
        _plan_reconfigure._handle_reconfigure(
            tmp_path,
            validate_config(_ORIGINAL),
            non_interactive=True,
            expected_source=_ORIGINAL,
            inspected_desired=_theme_validation.InspectedDesiredSource(
                _ORIGINAL, False
            ),
        )

    assert stat.S_ISFIFO(config.stat().st_mode)


@pytest.mark.timeout(5)
def test_post_move_proof_refuses_a_non_regular_config_without_reading(
    tmp_path,
) -> None:
    """The under-lock reread rejects a FIFO instead of blocking on it."""
    fifo = tmp_path / "quickscale.yml"
    os.mkfifo(fifo)

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _config._read_desired_config_after_lock(fifo, _ORIGINAL)

    assert stat.S_ISFIFO(fifo.stat().st_mode)


def test_under_lock_reread_refuses_a_symlink_retarget(tmp_path, monkeypatch) -> None:
    """Retargeting the inspected link during the reread refuses."""
    first = tmp_path / "first.yml"
    first.write_text(_ORIGINAL)
    second = tmp_path / "second.yml"
    second.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(first)
    real_fdopen = _config_write.os.fdopen

    class _RetargetingHandle:
        def __init__(self, handle) -> None:
            self._handle = handle

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return self._handle.__exit__(*exc_info)

        def read(self) -> str:
            data = self._handle.read()
            link.unlink()
            link.symlink_to(second)
            return data

    def _retargeting_fdopen(descriptor, *args, **kwargs):
        return _RetargetingHandle(real_fdopen(descriptor, *args, **kwargs))

    monkeypatch.setattr(_config_write.os, "fdopen", _retargeting_fdopen)

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _config._read_desired_config_after_lock(link, _ORIGINAL)

    assert link.read_text() == _ORIGINAL


def test_under_lock_reread_accepts_an_unchanged_symlinked_config(tmp_path) -> None:
    """The reread binds link and referent separately, accepting an unchanged link."""
    referent = tmp_path / "shared.yml"
    referent.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(referent)
    info = referent.stat()

    current = _config._read_desired_config_after_lock(
        link,
        _ORIGINAL,
        expected_identity=(info.st_dev, info.st_ino),
    )

    assert current == _ORIGINAL


def test_swap_normalizes_an_unchanged_symlinked_config(tmp_path, monkeypatch) -> None:
    """Apply's swap accepts the link and normalizes its unchanged referent."""
    output = tmp_path / "myapp"
    output.mkdir()
    shared = tmp_path / "shared"
    shared.mkdir()
    referent = shared / "desired.yml"
    referent.write_text(_REVIEW_CONFIG)
    config = output / "quickscale.yml"
    config.symlink_to(referent)
    qs_config = _config._load_and_validate_config(
        config, write_normalized=False, source_text=_REVIEW_CONFIG
    )
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        qs_config=qs_config,
        original_config_text=_REVIEW_CONFIG,
        original_config_identity=(info.st_dev, info.st_ino),
        existing_state=None,
        has_pending_post_embed_recovery=False,
        discard_recovery=False,
        output_path=output,
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=lambda: _config._normalize_confirmed_fresh_context(ctx),
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    stored = yaml.safe_load(referent.read_text())
    assert stored["modules"]["backups"]["naming_prefix"] == "db"
    replaced = referent.stat()
    assert (replaced.st_dev, replaced.st_ino) != (info.st_dev, info.st_ino)
    assert (output / "manage.py").exists()


def test_post_move_refusal_rolls_back_and_retains_the_backup(
    tmp_path, monkeypatch
) -> None:
    """A post-move refusal restores the originals and keeps the recovery copy."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text(_ORIGINAL)
    readme = output / "README.md"
    readme.write_text("original\n")
    info = config.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    real_move = _generation_files._move_staged_project_items

    def _move_then_fifo(temp, target, preserved, **kwargs):
        installed = real_move(temp, target, preserved, **kwargs)
        (target / "quickscale.yml").unlink()
        os.mkfifo(target / "quickscale.yml")
        return installed

    monkeypatch.setattr(
        _generation_files, "_move_staged_project_items", _move_then_fifo
    )

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
        )

    assert readme.read_text() == "original\n"
    assert not (output / "manage.py").exists()
    assert stat.S_ISFIFO((output / "quickscale.yml").stat().st_mode)
    backups = [
        path
        for path in tmp_path.iterdir()
        if path.is_dir() and path.name != "myapp" and (path / "README.md").is_file()
    ]
    assert len(backups) == 1
    assert (backups[0] / "README.md").read_text() == "original\n"


def test_plan_refuses_a_dangling_link_retargeted_during_the_wizard(
    tmp_path, monkeypatch
) -> None:
    """A dangling output link retargeted after inspection is never written."""
    first = tmp_path / "first.yml"
    second = tmp_path / "second.yml"
    link = tmp_path / "out.yml"
    link.symlink_to(first)
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _retarget_then_confirm(prompt, **kwargs) -> None:
        if "Save configuration?" in prompt:
            link.unlink()
            link.symlink_to(second)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _retarget_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert not first.exists()
    assert not second.exists()
    assert link.is_symlink()


def test_plan_refuses_a_referent_created_during_the_wizard(
    tmp_path, monkeypatch
) -> None:
    """A file created at a dangling link's referent is never overwritten."""
    referent = tmp_path / "desired.yml"
    link = tmp_path / "out.yml"
    link.symlink_to(referent)
    created = _ORIGINAL + "# created during the wizard\n"
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _create_then_confirm(prompt, **kwargs) -> None:
        if "Save configuration?" in prompt:
            referent.write_text(created)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _create_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert referent.read_text() == created
    assert link.is_symlink()


def test_identity_only_overwrite_checks_the_prepared_access_acl(
    tmp_path, monkeypatch
) -> None:
    """An ACL revoked after the stage copied it is not reinstated."""
    if not hasattr(os, "getxattr") or not shutil.which("setfacl"):
        pytest.skip("POSIX ACL tooling is unavailable")
    target = tmp_path / "quickscale.yml"
    target.write_bytes(b"\xff\xfe")
    info = target.stat()
    try:
        subprocess.run(
            ["setfacl", "-m", "g:1234:r", str(target)],
            check=True,
            capture_output=True,
        )
        before = os.getxattr(target, "system.posix_acl_access")
    except OSError, subprocess.CalledProcessError:
        pytest.skip("the filesystem does not support POSIX ACLs")
    real_copy = _config_write._copy_posix_acl

    def _copy_then_revoke(source, staged):
        prepared = real_copy(source, staged)
        subprocess.run(
            ["setfacl", "-x", "g:1234", str(source)],
            check=True,
            capture_output=True,
        )
        return prepared

    monkeypatch.setattr(_config_write, "_copy_posix_acl", _copy_then_revoke)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(
            target,
            _UPDATED,
            expected_identity=(info.st_dev, info.st_ino),
        )

    assert target.read_bytes() == b"\xff\xfe"
    assert os.getxattr(target, "system.posix_acl_access") != before


def test_under_lock_reread_rejects_an_unexpected_identity_before_reading(
    tmp_path, monkeypatch
) -> None:
    """A descriptor that is not the expected file is refused before its read."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)

    def _refuse_read(*args, **kwargs):
        raise AssertionError("the mismatch was read before its identity was checked")

    monkeypatch.setattr(_config_write.os, "fdopen", _refuse_read)

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _config._read_desired_config_after_lock(
            target,
            _ORIGINAL,
            expected_identity=(-1, -1),
        )


@pytest.mark.timeout(5)
def test_writer_final_proof_refuses_a_fifo_flip_without_blocking(
    tmp_path, monkeypatch
) -> None:
    """A destination replaced by a FIFO after its check is refused without blocking."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    real_verify = _config_write._verify_regular_identity

    def _verify_then_fifo(*args, **kwargs):
        real_verify(*args, **kwargs)
        target.unlink()
        os.mkfifo(target)

    monkeypatch.setattr(_config_write, "_verify_regular_identity", _verify_then_fifo)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert stat.S_ISFIFO(target.stat().st_mode)


@pytest.mark.timeout(5)
def test_generation_snapshot_refuses_a_fifo_config_replacement(tmp_path) -> None:
    """The admission read of a replaced config rejects a FIFO without blocking."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    admitted = _snapshot._target_entry_snapshot(tmp_path)
    target.unlink()
    os.mkfifo(target)
    fifo_info = target.stat()

    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path,
        admitted,
        target,
        _UPDATED,
        (fifo_info.st_dev, fifo_info.st_ino),
    )

    assert refreshed == admitted
    assert stat.S_ISFIFO(target.stat().st_mode)


def test_lost_lock_after_the_post_move_check_keeps_the_target_and_backup(
    tmp_path, monkeypatch
) -> None:
    """A lock lost at the post-move check leaves the target and backup alone."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.write_text(_ORIGINAL)
    readme = output / "README.md"
    readme.write_text("original\n")

    class _LosingLock:
        lost = False

        def verify_ownership(self) -> bool:
            return not self.lost

    lock = _LosingLock()

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _post_check() -> None:
        if (output / "manage.py").exists():
            lock.lost = True
            raise click.ClickException("post refused")

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    with pytest.raises(
        click.ClickException, match="original files remain in"
    ) as excinfo:
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=lock,
            post_generation_check=None,
            pre_publish_check=_post_check,
        )

    assert config.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()
    assert not (output / "README.md").exists()
    backups = [
        path
        for path in tmp_path.iterdir()
        if path.is_dir() and path.name != "myapp" and (path / "README.md").is_file()
    ]
    assert len(backups) == 1
    assert (backups[0] / "README.md").read_text() == "original\n"
    assert str(backups[0]) in str(excinfo.value)


def test_swap_preserves_an_in_tree_config_referent(tmp_path, monkeypatch) -> None:
    """A config link to a target-root file keeps the referent through the swap."""
    output = tmp_path / "myapp"
    output.mkdir()
    referent = output / "desired.yml"
    referent.write_text(_ORIGINAL)
    config = output / "quickscale.yml"
    config.symlink_to(referent)
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_swap_normalizes_an_in_tree_symlinked_config(tmp_path, monkeypatch) -> None:
    """Normalization publishes the referent of an in-target config link."""
    output = tmp_path / "myapp"
    output.mkdir()
    referent = output / "desired.yml"
    referent.write_text(_REVIEW_CONFIG)
    config = output / "quickscale.yml"
    config.symlink_to(referent)
    qs_config = _config._load_and_validate_config(
        config, write_normalized=False, source_text=_REVIEW_CONFIG
    )
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        qs_config=qs_config,
        original_config_text=_REVIEW_CONFIG,
        original_config_identity=(info.st_dev, info.st_ino),
        existing_state=None,
        has_pending_post_embed_recovery=False,
        discard_recovery=False,
        output_path=output,
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=lambda: _config._normalize_confirmed_fresh_context(ctx),
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    stored = yaml.safe_load(referent.read_text())
    assert stored["modules"]["backups"]["naming_prefix"] == "db"
    replaced = referent.stat()
    assert (replaced.st_dev, replaced.st_ino) != (info.st_dev, info.st_ino)
    assert (output / "manage.py").exists()


def test_swap_refuses_a_nested_in_tree_config_referent(tmp_path) -> None:
    """A config link into a target directory is refused before any mutation."""
    output = tmp_path / "myapp"
    (output / "shared").mkdir(parents=True)
    referent = output / "shared" / "desired.yml"
    referent.write_text(_ORIGINAL)
    config = output / "quickscale.yml"
    config.symlink_to(referent)

    with pytest.raises(
        click.ClickException, match="keep its referent at the target root"
    ):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert referent.read_text() == _ORIGINAL
    assert config.is_symlink()


def test_snapshot_binds_absence_the_open_observed(tmp_path, monkeypatch) -> None:
    """Absence observed by the snapshot open is bound even after a present inspection."""
    referent = tmp_path / "desired.yml"
    referent.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(referent)
    real_read = _config_write._read_regular_text
    calls = {"count": 0}

    def _vanish_then_read(path, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            referent.unlink()
            raise FileNotFoundError(path)
        return real_read(path, **kwargs)

    monkeypatch.setattr(_config_write, "_read_regular_text", _vanish_then_read)

    snapshot = _plan_shared._snapshot_config_source(link)

    assert snapshot.link is not None
    assert snapshot.link.referent_absent is True
    referent.write_text(_ORIGINAL + "# recreated\n")
    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(
            link,
            _UPDATED,
            expected_source=snapshot.source,
            expected_identity=snapshot.identity,
            expected_link=snapshot.link,
        )
    assert referent.read_text() == _ORIGINAL + "# recreated\n"


def test_swap_preserves_an_in_tree_config_link_chain(tmp_path, monkeypatch) -> None:
    """Every target-root entry of the config link chain stays in place."""
    output = tmp_path / "myapp"
    output.mkdir()
    referent = output / "desired.yml"
    referent.write_text(_ORIGINAL)
    intermediate = output / "current.yml"
    intermediate.symlink_to(referent)
    config = output / "quickscale.yml"
    config.symlink_to(intermediate)
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert intermediate.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_swap_refuses_a_preserved_referent_that_collides_with_the_scaffold(
    tmp_path, monkeypatch
) -> None:
    """A preserved referent naming a generated entry is refused before backup."""
    output = tmp_path / "myapp"
    output.mkdir()
    referent = output / "manage.py"
    referent.write_text(_ORIGINAL)
    config = output / "quickscale.yml"
    config.symlink_to(referent)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    with pytest.raises(
        click.ClickException, match="overlaps generated project entries"
    ):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert config.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert {path.name for path in tmp_path.iterdir()} == {"myapp"}


def test_edit_saved_at_the_acl_proof_is_refused(tmp_path, monkeypatch) -> None:
    """A same-ACL replacement at the ACL lookup is caught by the closing check."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# user edit\n"
    real_acl = _config_write._verify_access_acl

    def _replace_then_check(config_path, target_path, destination, prepared_acl):
        replacement = tmp_path / ".replacement"
        replacement.write_text(edited)
        os.replace(replacement, target_path)
        real_acl(config_path, target_path, destination, prepared_acl)

    monkeypatch.setattr(_config_write, "_verify_access_acl", _replace_then_check)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited


def test_writer_final_proof_rejects_a_replaced_regular_file_before_reading(
    tmp_path, monkeypatch
) -> None:
    """A regular replacement after the identity check is refused before its read."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    edited = _ORIGINAL + "# editor\n"
    replacement = tmp_path / ".replacement"
    replacement.write_text(edited)
    real_verify = _config_write._verify_regular_identity
    real_fdopen = _config_write.os.fdopen

    def _verify_then_replace(*args, **kwargs):
        real_verify(*args, **kwargs)
        os.replace(replacement, target)

    def _no_config_read(descriptor, *args, **kwargs):
        if args and args[0] == "r":
            raise AssertionError(
                "the replacement was read before its identity was checked"
            )
        return real_fdopen(descriptor, *args, **kwargs)

    monkeypatch.setattr(_config_write, "_verify_regular_identity", _verify_then_replace)
    monkeypatch.setattr(_config_write.os, "fdopen", _no_config_read)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == edited


@pytest.mark.timeout(5)
def test_generation_snapshot_refuses_a_fifo_flip_at_the_open(
    tmp_path, monkeypatch
) -> None:
    """A regular admitted entry that becomes a FIFO at the open is refused unread."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    admitted = _snapshot._target_entry_snapshot(tmp_path)
    replacement = tmp_path / ".replacement"
    replacement.write_text(_UPDATED)
    os.replace(replacement, target)
    info = target.stat()
    opened: list[tuple[Path, int]] = []
    real_open = _config_write.os.open

    def _record_open(path, flags, *args, **kwargs):
        if Path(path) == target and stat.S_ISREG(target.stat().st_mode):
            target.unlink()
            os.mkfifo(target)
        opened.append((Path(path), flags))
        return real_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(_config_write.os, "open", _record_open)

    refreshed = _snapshot._admit_replaced_config_entry(
        tmp_path,
        admitted,
        target,
        _UPDATED,
        (info.st_dev, info.st_ino),
    )

    assert refreshed == admitted
    assert any(path == target and flags & os.O_NONBLOCK for path, flags in opened)


def test_link_retarget_at_the_acl_proof_is_refused(tmp_path, monkeypatch) -> None:
    """A link retargeted during the ACL lookup is caught by the closing check."""
    first = tmp_path / "first.yml"
    first.write_text(_ORIGINAL)
    second = tmp_path / "second.yml"
    second.write_text(_ORIGINAL)
    link = tmp_path / "quickscale.yml"
    link.symlink_to(first)
    real_acl = _config_write._verify_access_acl

    def _retarget_then_check(config_path, target_path, destination, prepared_acl):
        link.unlink()
        link.symlink_to(second)
        real_acl(config_path, target_path, destination, prepared_acl)

    monkeypatch.setattr(_config_write, "_verify_access_acl", _retarget_then_check)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(link, _UPDATED, expected_source=_ORIGINAL)

    assert first.read_text() == _ORIGINAL
    assert second.read_text() == _ORIGINAL
    assert link.resolve() == second


def test_snapshot_binds_absence_of_a_vanished_regular_entry(
    tmp_path, monkeypatch
) -> None:
    """A regular entry that vanishes at the open binds the observed absence."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    real_read = _config_write._read_regular_text
    calls = {"count": 0}

    def _vanish_then_read(path, **kwargs):
        calls["count"] += 1
        if calls["count"] == 1:
            target.unlink()
            raise FileNotFoundError(path)
        return real_read(path, **kwargs)

    monkeypatch.setattr(_config_write, "_read_regular_text", _vanish_then_read)

    snapshot = _plan_shared._snapshot_config_source(target)

    assert snapshot.absent is True
    target.write_text(_ORIGINAL + "# recreated\n")
    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(
            target,
            _UPDATED,
            expected_source=snapshot.source,
            expected_identity=snapshot.identity,
            expected_link=snapshot.link,
            expect_absent=snapshot.absent,
        )
    assert target.read_text() == _ORIGINAL + "# recreated\n"


def test_swap_preserves_a_config_chain_through_a_symlinked_directory(
    tmp_path, monkeypatch
) -> None:
    """A chain through a symlinked directory keeps its real in-target referent."""
    output = tmp_path / "myapp"
    output.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(output, target_is_directory=True)
    referent = output / "desired.yml"
    referent.write_text(_ORIGINAL)
    config = output / "quickscale.yml"
    config.symlink_to("../alias/desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_normalization_reread_refuses_a_same_text_replacement_without_a_rewrite(
    tmp_path,
) -> None:
    """A same-text replacement is refused even when no rewrite is needed."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    qs_config = _config._load_and_validate_config(
        target, write_normalized=False, source_text=_ORIGINAL
    )
    identity = (target.stat().st_dev, target.stat().st_ino)
    replacement = tmp_path / ".replacement"
    replacement.write_text(_ORIGINAL)
    os.replace(replacement, target)

    with pytest.raises(click.ClickException, match="desired configuration changed"):
        _config._persist_normalized_desired_config(
            target,
            qs_config,
            expected_source=_ORIGINAL,
            expected_identity=identity,
        )

    assert target.read_text() == _ORIGINAL


@pytest.mark.timeout(5)
def test_new_project_plan_does_not_reopen_a_fifo_with_state(
    tmp_path, monkeypatch
) -> None:
    """The overwrite preflight checks state without reopening the desired FIFO."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
    )
    config = project / "quickscale.yml"
    os.mkfifo(config)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "Theme validation failed before saving configuration" in result.output
    assert stat.S_ISFIFO(config.stat().st_mode)


def test_acl_revoked_after_the_sample_is_refused(tmp_path, monkeypatch) -> None:
    """An ACL-only change after the ACL sample is caught by the closing ctime check."""
    if not hasattr(os, "getxattr") or not shutil.which("setfacl"):
        pytest.skip("POSIX ACL tooling is unavailable")
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o640)
    try:
        subprocess.run(
            ["setfacl", "-m", "g:1234:r", str(target)],
            check=True,
            capture_output=True,
        )
        before = os.getxattr(target, "system.posix_acl_access")
    except OSError, subprocess.CalledProcessError:
        pytest.skip("the filesystem does not support POSIX ACLs")
    real_acl = _config_write._verify_access_acl

    def _sample_then_revoke(config_path, target_path, destination, prepared_acl):
        real_acl(config_path, target_path, destination, prepared_acl)
        subprocess.run(
            ["setfacl", "-x", "g:1234", str(target_path)],
            check=True,
            capture_output=True,
        )

    monkeypatch.setattr(_config_write, "_verify_access_acl", _sample_then_revoke)

    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert target.read_text() == _ORIGINAL
    assert os.getxattr(target, "system.posix_acl_access") != before


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a write-only destination")
def test_identity_only_overwrite_accepts_a_write_only_destination(tmp_path) -> None:
    """A write-only destination can be replaced without adding a read demand."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    info = target.stat()
    target.chmod(0o200)

    _config_write._write_desired_config(
        target,
        _UPDATED,
        expected_identity=(info.st_dev, info.st_ino),
    )

    assert stat.S_IMODE(target.stat().st_mode) == 0o200
    target.chmod(0o600)
    assert target.read_text() == _UPDATED


def test_swap_preserves_an_in_target_directory_symlink_chain(
    tmp_path, monkeypatch
) -> None:
    """An in-target directory symlink traversed by the config chain stays in place."""
    output = tmp_path / "myapp"
    output.mkdir()
    shared = tmp_path / "shared"
    shared.mkdir()
    referent = shared / "desired.yml"
    referent.write_text(_ORIGINAL)
    alias = output / "alias"
    alias.symlink_to(shared, target_is_directory=True)
    config = output / "quickscale.yml"
    config.symlink_to("alias/desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert alias.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_new_project_plan_refuses_a_retired_existing_theme(
    tmp_path, monkeypatch
) -> None:
    """A confirmed overwrite still validates the inspected existing theme."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "quickscale.yml"
    retired = (
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_html\n"
    )
    config.write_text(retired)
    (project / ".quickscale").mkdir()
    (project / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "showcase_html" in result.output
    assert config.read_text() == retired


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a write-only destination")
def test_plan_overwrites_a_write_only_output(tmp_path, monkeypatch) -> None:
    """A confirmed overwrite binds an unreadable write-only destination by identity."""
    project = tmp_path / "myapp"
    project.mkdir()
    target = project / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o200)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code == 0, result.output
    assert stat.S_IMODE(target.stat().st_mode) == 0o200
    target.chmod(0o600)
    assert "myapp" in target.read_text()


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a write-only destination")
def test_plan_refuses_a_replacement_of_a_write_only_output(
    tmp_path, monkeypatch
) -> None:
    """A write-only output replaced at the save prompt is not overwritten."""
    project = tmp_path / "myapp"
    project.mkdir()
    target = project / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o200)
    edited = _ORIGINAL + "# later edit\n"
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _replace_then_confirm(prompt, **kwargs) -> None:
        if "Save configuration?" in prompt:
            replacement = project / ".replacement"
            replacement.write_text(edited)
            replacement.chmod(0o200)
            os.replace(replacement, target)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _replace_then_confirm)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    target.chmod(0o600)
    assert target.read_text() == edited


def test_swap_preserves_a_two_hop_in_target_directory_symlink_chain(
    tmp_path, monkeypatch
) -> None:
    """Both target-root directory symlinks of a two-hop chain stay in place."""
    output = tmp_path / "myapp"
    output.mkdir()
    shared = tmp_path / "shared"
    shared.mkdir()
    referent = shared / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to(shared, target_is_directory=True)
    alias = output / "alias"
    alias.symlink_to(bridge)
    config = output / "quickscale.yml"
    config.symlink_to("alias/desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert alias.is_symlink()
    assert bridge.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


@pytest.mark.timeout(5)
def test_plan_with_aliased_output_does_not_reopen_a_fifo(tmp_path, monkeypatch) -> None:
    """An aliased custom output resolves to a FIFO without a blocking reread."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
    )
    canonical = project / "quickscale.yml"
    os.mkfifo(canonical)
    alias = project / "alias.yml"
    alias.symlink_to("quickscale.yml")
    captured = _plan_shared._ConfigSourceSnapshot(_ORIGINAL, None, False, None)
    monkeypatch.setattr(_plan_shared, "_snapshot_config_source", lambda path: captured)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "myapp/alias.yml"],
        input="\ny\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "non-regular desired configuration" in result.output
    assert stat.S_ISFIFO(canonical.stat().st_mode)


def test_plan_creates_the_referent_of_a_dangling_link_with_state(
    tmp_path, monkeypatch
) -> None:
    """A dangling desired link is absent for the preflight and gets its referent."""
    project = tmp_path / "myapp"
    (project / ".quickscale").mkdir(parents=True)
    (project / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
    )
    referent = tmp_path / "desired.yml"
    config = project / "quickscale.yml"
    config.symlink_to("../desired.yml")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code == 0, result.output
    assert config.is_symlink()
    assert "myapp" in referent.read_text()


def test_detection_treats_a_dangling_desired_link_as_absent(
    tmp_path, monkeypatch
) -> None:
    """Existing-project detection does not treat a dangling desired link as present."""
    (tmp_path / ".quickscale").mkdir()
    (tmp_path / ".quickscale" / "state.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: myapp\n"
        "  package: myapp\n"
        "  theme: showcase_react\n"
    )
    (tmp_path / "quickscale.yml").symlink_to("../desired.yml")
    monkeypatch.chdir(tmp_path)

    project_path, existing = _plan_validation._detect_existing_project(
        strict_config_validation=True
    )

    assert project_path == tmp_path
    assert existing is None


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a write-only destination")
def test_snapshot_binds_the_inspected_write_only_identity(
    tmp_path, monkeypatch
) -> None:
    """A replacement after a failed read is refused against the inspected inode."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    target.chmod(0o200)
    inspected = target.stat()

    def _replace_then_fail(path, **kwargs):
        replacement = tmp_path / ".replacement"
        replacement.write_text(_ORIGINAL + "# later edit\n")
        replacement.chmod(0o200)
        os.replace(replacement, path)
        raise PermissionError(path)

    monkeypatch.setattr(_config_write, "_read_regular_text", _replace_then_fail)

    snapshot = _plan_shared._snapshot_config_source(target)

    assert snapshot.identity == (inspected.st_dev, inspected.st_ino)
    with pytest.raises(
        click.ClickException, match="changed while it was being written"
    ):
        _config_write._write_desired_config(
            target,
            _UPDATED,
            expected_identity=snapshot.identity,
        )
    target.chmod(0o600)
    assert "# later edit" in target.read_text()


def test_swap_preserves_a_chain_that_leaves_and_reenters_the_target(
    tmp_path, monkeypatch
) -> None:
    """A chain that leaves and re-enters the target keeps both root-level links."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    referent = outside / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to(outside, target_is_directory=True)
    bounce = outside / "bounce"
    bounce.symlink_to(bridge)
    alias = output / "alias"
    alias.symlink_to(bounce)
    config = output / "quickscale.yml"
    config.symlink_to("alias/desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert alias.is_symlink()
    assert bridge.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_plan_refuses_an_uninspectable_desired_link(tmp_path, monkeypatch) -> None:
    """A link whose referent cannot be inspected is refused before any write."""
    project = tmp_path / "myapp"
    project.mkdir()
    blocker = project / "notdir"
    blocker.write_text("blocker\n")
    config = project / "quickscale.yml"
    config.symlink_to("notdir/desired.yml")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "could not be inspected" in result.output
    assert blocker.read_text() == "blocker\n"


def test_swap_preserves_an_absolute_external_chain_that_reenters(
    tmp_path, monkeypatch
) -> None:
    """An absolute external prefix that re-enters keeps the in-target bridge."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    storage = outside / "storage"
    storage.mkdir(parents=True)
    referent = storage / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to(storage, target_is_directory=True)
    bounce = outside / "bounce"
    bounce.symlink_to(bridge)
    config = output / "quickscale.yml"
    config.symlink_to(bounce / "desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert bridge.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_plan_refuses_an_uninspectable_output_path(tmp_path, monkeypatch) -> None:
    """An output path whose prefix is not a directory is refused before the wizard."""
    (tmp_path / "prefix").write_text("blocker\n")
    prompts: list[str] = []
    real_confirm_or_cancel = _interaction.confirm_or_cancel

    def _record_confirmation(prompt, **kwargs) -> None:
        prompts.append(prompt)
        real_confirm_or_cancel(prompt, **kwargs)

    monkeypatch.setattr(_interaction, "confirm_or_cancel", _record_confirmation)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "prefix/desired.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "could not be inspected" in result.output
    assert all("Save configuration?" not in prompt for prompt in prompts)
    assert (tmp_path / "prefix").read_text() == "blocker\n"


def test_swap_preserves_a_chain_through_a_target_prefix_directory_symlink(
    tmp_path, monkeypatch
) -> None:
    """A symlink target whose parent component is a target-root symlink is kept."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    storage = outside / "storage"
    sub = storage / "sub"
    sub.mkdir(parents=True)
    referent = sub / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to(storage, target_is_directory=True)
    alias = outside / "alias"
    alias.symlink_to(bridge, target_is_directory=True)
    bounce = outside / "bounce"
    bounce.symlink_to(outside / "alias" / "sub", target_is_directory=True)
    config = output / "quickscale.yml"
    config.symlink_to(bounce / "desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert bridge.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_swap_preserves_a_chain_with_a_later_directory_symlink(
    tmp_path, monkeypatch
) -> None:
    """A later directory symlink does not hide an earlier target-root dependency."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    final = outside / "final"
    final.mkdir(parents=True)
    storage = outside / "storage"
    storage.mkdir()
    referent = final / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to(storage, target_is_directory=True)
    bounce = outside / "bounce"
    bounce.symlink_to(bridge, target_is_directory=True)
    later = storage / "sub"
    later.symlink_to(final, target_is_directory=True)
    config = output / "quickscale.yml"
    config.symlink_to(bounce / "sub" / "desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert bridge.is_symlink()
    assert referent.read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_swap_refuses_a_symlink_resolution_beyond_the_bound(tmp_path) -> None:
    """An unresolvable chain is refused before generation or backup."""
    output = tmp_path / "myapp"
    output.mkdir()
    config = output / "quickscale.yml"
    config.symlink_to("quickscale.yml")

    with pytest.raises(click.ClickException, match="too deep to preserve"):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert config.is_symlink()
    assert not (output / "manage.py").exists()


def _chain_config(output: Path, outside: Path, links: int) -> Path:
    """Return a config link that passes through *links* directory symlinks.

    Every ``hopN`` entry points at the next, ending at an external referent
    directory; the configuration link is the separate first hop.
    """
    final = outside / "final"
    final.mkdir()
    (final / "desired.yml").write_text(_ORIGINAL)
    target = "../outside/final"
    for index in range(links):
        name = f"hop{links - 1 - index}"
        (output / name).symlink_to(target)
        target = name
    config = output / "quickscale.yml"
    config.symlink_to(f"{target}/desired.yml")
    return config


def test_swap_preserves_a_chain_whose_target_uses_component_order_parent(
    tmp_path, monkeypatch
) -> None:
    """A target's '..' applies after resolving the in-target link it follows."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    storage = outside / "storage"
    (storage / "child").mkdir(parents=True)
    referent = storage / "desired.yml"
    referent.write_text(_ORIGINAL)
    bridge = output / "bridge"
    bridge.symlink_to("../outside/storage/child", target_is_directory=True)
    alias = outside / "alias"
    alias.symlink_to("../myapp/bridge")
    bounce = outside / "bounce"
    bounce.symlink_to("alias/..", target_is_directory=True)
    config = output / "quickscale.yml"
    config.symlink_to("../outside/bounce/desired.yml")
    info = referent.stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    assert bridge.is_symlink()
    assert alias.is_symlink()
    assert bounce.is_symlink()
    assert (output / "manage.py").exists()


def test_swap_preserves_the_last_accepted_symlink_hop(tmp_path, monkeypatch) -> None:
    """A referent path through 20 directory symlinks survives the swap."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    config = _chain_config(output, outside, 20)
    info = (outside / "final" / "desired.yml").stat()
    ctx = SimpleNamespace(
        config_path=config,
        original_config_text=_ORIGINAL,
        original_config_identity=(info.st_dev, info.st_ino),
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._swap_generated_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        output,
        preserve_config=config,
        apply_lock=None,
        post_generation_check=None,
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert config.is_symlink()
    for index in range(20):
        assert (output / f"hop{index}").is_symlink()
    assert (outside / "final" / "desired.yml").read_text() == _ORIGINAL
    assert (output / "manage.py").exists()


def test_swap_refuses_the_first_symlink_hop_beyond_the_bound(
    tmp_path, monkeypatch
) -> None:
    """A referent path through 21 directory symlinks refuses before mutation."""
    output = tmp_path / "myapp"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    config = _chain_config(output, outside, 21)
    reached: list[str] = []

    def _generate(*args, **kwargs):
        reached.append("generation")
        raise AssertionError("generation must not be reached")

    def _backup(*args, **kwargs):
        reached.append("backup")
        raise AssertionError("backup must not be reached")

    monkeypatch.setattr(_generation, "_generate_project", _generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", _backup)

    with pytest.raises(click.ClickException, match="too deep to preserve"):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert reached == []
    assert config.is_symlink()
    for index in range(21):
        assert (output / f"hop{index}").is_symlink()
    assert (outside / "final" / "desired.yml").read_text() == _ORIGINAL
    assert not (output / "manage.py").exists()


def test_apply_output_path_resolves_the_config_parent_not_its_referent(
    tmp_path,
) -> None:
    """A symlinked config inside the project still names that project root."""
    project = tmp_path / "myapp"
    project.mkdir()
    referent = tmp_path / "outside.yml"
    referent.write_text(_ORIGINAL)
    config = project / "quickscale.yml"
    config.symlink_to(referent)

    assert _generation._determine_output_path(config, "myapp") == project


def test_prepare_apply_project_binds_the_selected_config(tmp_path, monkeypatch) -> None:
    """The apply preparation passes the selected config to publication."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "intent.yml"
    config.write_text(_ORIGINAL)
    captured: dict[str, object] = {}

    def _fake_generate(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(_generation, "_generate_new_project", _fake_generate)
    monkeypatch.setattr(
        _generation._git_ops, "_init_git_with_config", lambda path: None
    )
    ctx = SimpleNamespace(
        output_path=project,
        config_path=config,
        qs_config=SimpleNamespace(),
        existing_state=None,
    )

    assert _generation._prepare_apply_project(ctx, force=True) is True
    assert captured["preserve_config"] == config


@pytest.mark.parametrize("links", [0, 20])
def test_publish_existing_project_preserves_a_custom_selected_config(
    tmp_path, monkeypatch, links
) -> None:
    """A force publication keeps the selected custom config at the bound."""
    project = tmp_path / "myapp"
    project.mkdir()
    if links:
        outside = tmp_path / "outside"
        outside.mkdir()
        config = _chain_config(project, outside, links)
        config.rename(project / "intent.yml")
    else:
        (project / "intent.yml").write_text(_ORIGINAL)
    config = project / "intent.yml"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._publish_existing_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        project,
        True,
        apply_lock=None,
        preserve_config=config,
    )

    assert config.read_text() == _ORIGINAL
    assert (project / "manage.py").exists()


def test_force_apply_refuses_a_custom_selected_config_beyond_the_bound(
    tmp_path, monkeypatch
) -> None:
    """A public apply refuses a 21-hop custom config before rendering or backup."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    config = _chain_config(project, outside, 21)
    config.rename(project / "intent.yml")
    reached: list[str] = []

    def _generate(*args, **kwargs):
        reached.append("generation")
        raise AssertionError("generation must not be reached")

    def _backup(*args, **kwargs):
        reached.append("backup")
        raise AssertionError("backup must not be reached")

    monkeypatch.setattr(_generation, "_generate_project", _generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", _backup)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "too deep to preserve" in result.output
    assert reached == []
    assert (project / "intent.yml").is_symlink()
    assert not (project / "manage.py").exists()


def test_swap_refuses_a_chain_through_a_moved_target_directory(
    tmp_path, monkeypatch
) -> None:
    """A '..' that leaves an in-target directory refuses before generation."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "scratch").mkdir()
    outside = tmp_path / "outside"
    (outside / "final").mkdir(parents=True)
    referent = outside / "final" / "desired.yml"
    referent.write_text(_ORIGINAL)
    transit = output / "transit"
    transit.symlink_to("scratch", target_is_directory=True)
    bridge = output / "bridge"
    bridge.symlink_to("../outside/final", target_is_directory=True)
    config = output / "quickscale.yml"
    config.symlink_to("transit/../bridge/desired.yml")
    reached: list[str] = []

    def _generate(*args, **kwargs):
        reached.append("generation")
        raise AssertionError("generation must not be reached")

    def _backup(*args, **kwargs):
        reached.append("backup")
        raise AssertionError("backup must not be reached")

    monkeypatch.setattr(_generation, "_generate_project", _generate)
    monkeypatch.setattr(_generation_files, "_backup_project_items", _backup)

    with pytest.raises(
        click.ClickException, match="depends on the apply target directory"
    ):
        _generation._swap_generated_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            output,
            preserve_config=config,
            apply_lock=None,
            post_generation_check=None,
            pre_publish_check=None,
        )

    assert reached == []
    assert (output / "scratch").is_dir()
    assert config.is_symlink()
    assert not (output / "manage.py").exists()


@pytest.mark.timeout(5)
@pytest.mark.parametrize("link_text", ["missing/../desired.yml", "desired.yml/"])
def test_plan_refuses_a_link_path_that_cannot_reach_its_new_referent(
    tmp_path, monkeypatch, link_text
) -> None:
    """A dangling link that cannot reach a creatable file is not created."""
    link = tmp_path / "out.yml"
    link.symlink_to(link_text)
    replacements: list[Path] = []
    real_replace = _config_write.os.replace

    def _record_replace(source, destination):
        replacements.append(Path(destination))
        real_replace(source, destination)

    monkeypatch.setattr(_config_write.os, "replace", _record_replace)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "link target cannot be resolved" in result.output
    assert (tmp_path / "desired.yml") not in replacements
    assert link.is_symlink()
    assert not (tmp_path / "desired.yml").exists()
    assert not (tmp_path / "missing").exists()


def test_stage_reopens_through_the_parser_before_the_replace(
    tmp_path, monkeypatch
) -> None:
    """Invalid bytes written to the stage refuse before the destination changes."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    real_fsync = os.fsync

    def _corrupt_then_fsync(descriptor: int) -> None:
        os.write(descriptor, b"\nbroken: [")
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "fsync", _corrupt_then_fsync)

    with pytest.raises(click.ClickException, match="invalid desired configuration"):
        _config_write._write_desired_config(target, _UPDATED)

    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


def test_stage_is_cleaned_when_metadata_inspection_fails(tmp_path, monkeypatch) -> None:
    """A failed stage inspection leaves the original and no descriptor or file."""
    target = tmp_path / "quickscale.yml"
    target.write_text(_ORIGINAL)
    created: list[int] = []
    real_create_stage = _config_write._create_stage
    real_fstat = os.fstat

    def _record_stage(directory, name, mode):
        descriptor, path = real_create_stage(directory, name, mode)
        created.append(descriptor)
        return descriptor, path

    def _refuse_fstat(*args, **kwargs):
        raise OSError("stage inspection refused")

    monkeypatch.setattr(_config_write, "_create_stage", _record_stage)
    monkeypatch.setattr(_config_write.os, "fstat", _refuse_fstat)

    with pytest.raises(OSError, match="stage inspection refused"):
        _config_write._write_desired_config(target, _UPDATED, expected_source=_ORIGINAL)

    assert created
    monkeypatch.setattr(_config_write.os, "fstat", real_fstat)
    with pytest.raises(OSError) as excinfo:
        os.fstat(created[0])
    assert excinfo.value.errno == errno.EBADF
    assert target.read_text() == _ORIGINAL
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("links", [0, 20])
def test_force_apply_publishes_a_custom_config_at_the_bound(
    tmp_path, monkeypatch, links
) -> None:
    """A public apply publishes a regular custom file and a 20-hop chain."""
    project = tmp_path / "myapp"
    project.mkdir()
    if links:
        outside = tmp_path / "outside"
        outside.mkdir()
        config = _chain_config(project, outside, links)
        config.rename(project / "intent.yml")
    else:
        (project / "intent.yml").write_text(_ORIGINAL)
    config = project / "intent.yml"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (project / "manage.py").exists()
    assert config.read_text() == _ORIGINAL


def test_force_publication_preserves_a_custom_config_through_a_target_root_alias(
    tmp_path, monkeypatch
) -> None:
    """A selected config reached through an in-target alias keeps the alias."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "intent.yml").write_text(_ORIGINAL)
    alias = project / "alias"
    alias.symlink_to("../outside", target_is_directory=True)
    config = project / "alias" / "intent.yml"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._publish_existing_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        project,
        True,
        apply_lock=None,
        preserve_config=config,
    )

    assert alias.is_symlink()
    assert config.read_text() == _ORIGINAL
    assert (project / "manage.py").exists()


def test_force_publication_refuses_a_custom_config_that_collides_with_the_scaffold(
    tmp_path, monkeypatch
) -> None:
    """A selected config naming a generated entry is refused, not exempted."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = project / "manage.py"
    config.write_text(_ORIGINAL)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    with pytest.raises(
        click.ClickException, match="overlaps generated project entries"
    ):
        _generation._publish_existing_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            project,
            True,
            apply_lock=None,
            preserve_config=config,
        )

    assert config.read_text() == _ORIGINAL


def test_force_apply_publishes_a_custom_config_through_a_target_root_alias(
    tmp_path, monkeypatch
) -> None:
    """A public apply preserves a selected config reached through a root alias."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "intent.yml").write_text(_ORIGINAL)
    alias = project / "alias"
    alias.symlink_to("../outside", target_is_directory=True)
    config = project / "alias" / "intent.yml"

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/alias/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert alias.is_symlink()
    assert config.read_text() == _ORIGINAL
    assert (outside / "intent.yml").exists()
    assert not (outside / "manage.py").exists()
    assert (project / "manage.py").exists()


def test_publication_admits_its_own_replacement_through_an_external_alias(
    tmp_path, monkeypatch
) -> None:
    """A normalization through an external alias admits its in-target referent."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = project / "alias"
    alias.symlink_to("../outside", target_is_directory=True)
    (outside / "intent.yml").symlink_to("../myapp/desired.yml")
    desired = project / "desired.yml"
    desired.write_text(_REVIEW_CONFIG)
    config = project / "alias" / "intent.yml"
    qs_config = _config._load_and_validate_config(
        config, write_normalized=False, source_text=_REVIEW_CONFIG
    )
    info = desired.stat()
    ctx = SimpleNamespace(
        config_path=config,
        qs_config=qs_config,
        original_config_text=_REVIEW_CONFIG,
        original_config_identity=(info.st_dev, info.st_ino),
        existing_state=None,
        has_pending_post_embed_recovery=False,
        discard_recovery=False,
        output_path=project,
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._publish_existing_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        project,
        True,
        apply_lock=None,
        preserve_config=config,
        post_generation_check=lambda: _config._normalize_confirmed_fresh_context(ctx),
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert alias.is_symlink()
    stored = yaml.safe_load(desired.read_text())
    assert stored["modules"]["backups"]["naming_prefix"] == "db"
    assert (desired.stat().st_dev, desired.stat().st_ino) != (
        info.st_dev,
        info.st_ino,
    )
    assert config.read_text() == desired.read_text()
    assert (project / "manage.py").exists()


def test_apply_refuses_a_root_changed_between_preflight_and_context(
    tmp_path, monkeypatch
) -> None:
    """A project root change after preflight refuses before rendering."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "quickscale.yml").write_text(_ORIGINAL)
    other = tmp_path / "other"
    other.mkdir()
    reached: list[str] = []

    def _generate(*args, **kwargs):
        reached.append("generation")
        raise AssertionError("generation must not be reached")

    monkeypatch.setattr(_context, "_resolve_apply_preflight", lambda path: other)
    monkeypatch.setattr(_generation, "_generate_project", _generate)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "myapp/quickscale.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "project root changed" in result.output
    assert reached == []
    assert not (other / "manage.py").exists()


def test_plan_refuses_a_chained_link_with_a_directory_only_leaf(
    tmp_path, monkeypatch
) -> None:
    """A later link's directory-only target is not created as a regular file."""
    bridge = tmp_path / "bridge.yml"
    bridge.symlink_to("desired.yml/")
    link = tmp_path / "out.yml"
    link.symlink_to("bridge.yml")
    replacements: list[Path] = []
    real_replace = _config_write.os.replace

    def _record_replace(source, destination):
        replacements.append(Path(destination))
        real_replace(source, destination)

    monkeypatch.setattr(_config_write.os, "replace", _record_replace)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "link target cannot be resolved" in result.output
    assert (tmp_path / "desired.yml") not in replacements
    assert link.is_symlink()
    assert bridge.is_symlink()
    assert not (tmp_path / "desired.yml").exists()


def test_publication_admits_a_same_basename_alias_referent(
    tmp_path, monkeypatch
) -> None:
    """An external selected link may share its basename with the target referent."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = project / "alias"
    alias.symlink_to("../outside", target_is_directory=True)
    (outside / "intent.yml").symlink_to("../myapp/intent.yml")
    desired = project / "intent.yml"
    desired.write_text(_REVIEW_CONFIG)
    config = project / "alias" / "intent.yml"
    qs_config = _config._load_and_validate_config(
        config, write_normalized=False, source_text=_REVIEW_CONFIG
    )
    info = desired.stat()
    ctx = SimpleNamespace(
        config_path=config,
        qs_config=qs_config,
        original_config_text=_REVIEW_CONFIG,
        original_config_identity=(info.st_dev, info.st_ino),
        existing_state=None,
        has_pending_post_embed_recovery=False,
        discard_recovery=False,
        output_path=project,
    )

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)

    _generation._publish_existing_project(
        SimpleNamespace(project=SimpleNamespace(slug="myapp")),
        project,
        True,
        apply_lock=None,
        preserve_config=config,
        post_generation_check=lambda: _config._normalize_confirmed_fresh_context(ctx),
        pre_publish_check=lambda: _config._verify_desired_config_unchanged(ctx),
    )

    assert alias.is_symlink()
    stored = yaml.safe_load(desired.read_text())
    assert stored["modules"]["backups"]["naming_prefix"] == "db"
    assert (desired.stat().st_dev, desired.stat().st_ino) != (
        info.st_dev,
        info.st_ino,
    )
    assert config.read_text() == desired.read_text()
    assert (project / "manage.py").exists()


def test_apply_output_path_uses_the_alias_container(tmp_path) -> None:
    """A selected config through a target-root alias names the alias's project."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    alias = project / "alias"
    alias.symlink_to("../outside", target_is_directory=True)
    config = project / "alias" / "intent.yml"

    assert _generation._determine_output_path(config, "myapp") == project


def test_apply_output_path_rejects_an_external_same_slug_alias(tmp_path) -> None:
    """An external same-slug alias target does not become the apply root."""
    project = tmp_path / "myapp"
    project.mkdir()
    external = tmp_path / "outside" / "myapp"
    external.mkdir(parents=True)
    alias = project / "alias"
    alias.symlink_to("../outside/myapp", target_is_directory=True)
    config = project / "alias" / "intent.yml"

    assert _generation._determine_output_path(config, "myapp") == project


def test_apply_output_path_from_inside_the_alias_project(tmp_path, monkeypatch) -> None:
    """Running inside the project with an alias path still names the project."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (project / "alias").symlink_to("../outside", target_is_directory=True)
    monkeypatch.chdir(project)

    assert (
        _generation._determine_output_path(Path("alias/intent.yml"), "myapp") == project
    )


def test_force_apply_keeps_an_external_same_slug_alias_target_untouched(
    tmp_path, monkeypatch
) -> None:
    """An external same-slug alias target is never the publication root."""
    project = tmp_path / "myapp"
    project.mkdir()
    external = tmp_path / "outside" / "myapp"
    external.mkdir(parents=True)
    (external / "intent.yml").write_text(_ORIGINAL)
    alias = project / "alias"
    alias.symlink_to("../outside/myapp", target_is_directory=True)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "alias/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert alias.is_symlink()
    assert (external / "intent.yml").read_text() == _ORIGINAL
    assert not (external / "manage.py").exists()
    assert not (external / ".quickscale").exists()
    assert (project / "manage.py").exists()


def test_apply_rechecks_an_empty_target_with_an_external_config(
    tmp_path, monkeypatch
) -> None:
    """A render-time arrival in a pre-created empty target is preserved."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = tmp_path / "intent.yml"
    config.write_text(_ORIGINAL)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        (project / "notes.txt").write_text("arrived\n")
        return True

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "changed while apply prepared" in result.output
    assert (project / "notes.txt").read_text() == "arrived\n"
    assert not (project / "manage.py").exists()
    assert not (project / ".git").exists()


def test_plan_refuses_a_staging_time_directory_leaf_change(
    tmp_path, monkeypatch
) -> None:
    """A link invalidated while the stage is flushed never reaches replacement."""
    bridge = tmp_path / "bridge.yml"
    bridge.symlink_to("desired.yml")
    link = tmp_path / "out.yml"
    link.symlink_to("bridge.yml")
    replacements: list[Path] = []
    real_replace = _config_write.os.replace
    real_fsync = os.fsync

    def _record_replace(source, destination):
        replacements.append(Path(destination))
        real_replace(source, destination)

    def _mutate_then_fsync(descriptor: int) -> None:
        bridge.unlink()
        bridge.symlink_to("desired.yml/")
        real_fsync(descriptor)

    monkeypatch.setattr(_config_write.os, "replace", _record_replace)
    monkeypatch.setattr(_config_write.os, "fsync", _mutate_then_fsync)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "link target cannot be resolved" in result.output
    assert (tmp_path / "desired.yml") not in replacements
    assert link.is_symlink()
    assert bridge.is_symlink()
    assert not (tmp_path / "desired.yml").exists()


def test_apply_output_path_from_inside_a_same_slug_alias_descendant(
    tmp_path, monkeypatch
) -> None:
    """A same-slug descendant beyond an in-project alias is not the root."""
    project = tmp_path / "myapp"
    project.mkdir()
    external = tmp_path / "outside" / "myapp"
    external.mkdir(parents=True)
    (project / "alias").symlink_to("../outside", target_is_directory=True)
    monkeypatch.chdir(project)

    assert (
        _generation._determine_output_path(Path("alias/myapp/intent.yml"), "myapp")
        == project
    )


def test_force_apply_publishes_inside_the_project_for_a_same_slug_alias_descendant(
    tmp_path, monkeypatch
) -> None:
    """A same-slug descendant beyond an alias never becomes the publication root."""
    project = tmp_path / "myapp"
    project.mkdir()
    external = tmp_path / "outside" / "myapp"
    external.mkdir(parents=True)
    (external / "intent.yml").write_text(_ORIGINAL)
    (project / "alias").symlink_to("../outside", target_is_directory=True)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "alias/myapp/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (external / "intent.yml").read_text() == _ORIGINAL
    assert not (external / "manage.py").exists()
    assert not (external / ".quickscale").exists()
    assert (project / "manage.py").exists()


def test_publish_existing_project_refuses_a_target_no_longer_empty(
    tmp_path,
) -> None:
    """A target admitted as empty but no longer empty refuses before rendering."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "notes.txt").write_text("arrived\n")
    config = tmp_path / "intent.yml"
    config.write_text(_ORIGINAL)

    with pytest.raises(click.ClickException, match="changed while apply waited"):
        _generation._publish_existing_project(
            SimpleNamespace(project=SimpleNamespace(slug="myapp")),
            project,
            False,
            apply_lock=object(),
            require_empty=True,
            preserve_config=config,
        )

    assert (project / "notes.txt").read_text() == "arrived\n"
    assert not (project / "manage.py").exists()


def test_apply_output_path_uses_the_explicit_dotdot_project(
    tmp_path, monkeypatch
) -> None:
    """An explicit ../other/myapp path selects that project, not the cwd project."""
    project = tmp_path / "myapp"
    project.mkdir()
    other = tmp_path / "other" / "myapp"
    other.mkdir(parents=True)
    monkeypatch.chdir(project)

    assert (
        _generation._determine_output_path(Path("../other/myapp/intent.yml"), "myapp")
        == other
    )


def test_apply_output_path_refuses_a_symlink_before_dotdot(
    tmp_path, monkeypatch
) -> None:
    """A path crossing a symlink before '..' refuses instead of guessing."""
    project = tmp_path / "myapp"
    project.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (project / "alias").symlink_to("../outside", target_is_directory=True)
    monkeypatch.chdir(project)

    with pytest.raises(click.ClickException, match="crosses a symlink before"):
        _generation._determine_output_path(Path("alias/../intent.yml"), "myapp")


def test_force_apply_publishes_the_explicit_dotdot_project_not_the_cwd(
    tmp_path, monkeypatch
) -> None:
    """An explicit ../other/myapp apply never backs up or scaffolds the cwd."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "keep.txt").write_text("keep\n")
    other = tmp_path / "other" / "myapp"
    other.mkdir(parents=True)
    (other / "intent.yml").write_text(_ORIGINAL)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "../other/myapp/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (project / "keep.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()
    assert not (project / ".quickscale").exists()
    assert (other / "intent.yml").read_text() == _ORIGINAL
    assert (other / "manage.py").exists()


def test_plan_refuses_a_referent_that_appears_during_the_final_walk(
    tmp_path, monkeypatch
) -> None:
    """A referent created during the final reachability walk is preserved."""
    directory = tmp_path / "dir"
    directory.mkdir()
    link = tmp_path / "out.yml"
    link.symlink_to("dir/new.yml")
    replacements: list[Path] = []
    real_replace = _config_write.os.replace
    real_walk = _config_write._walk_existing_components
    calls = {"count": 0}

    def _record_replace(source, destination):
        replacements.append(Path(destination))
        real_replace(source, destination)

    def _create_on_second_walk(path, depth):
        calls["count"] += 1
        if calls["count"] == 2:
            (directory / "new.yml").write_text("editor\n")
        return real_walk(path, depth)

    monkeypatch.setattr(_config_write.os, "replace", _record_replace)
    monkeypatch.setattr(
        _config_write, "_walk_existing_components", _create_on_second_walk
    )
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        plan,
        ["myapp", "--output", "out.yml"],
        input="\n1\n\ny\ny\nn\ny\n",
    )

    assert result.exit_code != 0
    assert "changed while it was being written" in result.output
    assert (tmp_path / "dir" / "new.yml").read_text() == "editor\n"
    assert (tmp_path / "dir" / "new.yml") not in replacements


def test_apply_output_path_uses_a_nested_explicit_project(
    tmp_path, monkeypatch
) -> None:
    """A symlink-free nested same-slug parent wins over an outer ancestor."""
    project = tmp_path / "myapp"
    project.mkdir()
    nested = project / "checkouts" / "myapp"
    nested.mkdir(parents=True)
    monkeypatch.chdir(project)

    assert (
        _generation._determine_output_path(
            Path("../myapp/checkouts/myapp/intent.yml"), "myapp"
        )
        == nested
    )


def test_force_apply_publishes_a_nested_explicit_project_not_the_cwd(
    tmp_path, monkeypatch
) -> None:
    """A nested explicit same-slug project leaves the outer checkout untouched."""
    project = tmp_path / "myapp"
    project.mkdir()
    (project / "keep.txt").write_text("keep\n")
    nested = project / "checkouts" / "myapp"
    nested.mkdir(parents=True)
    (nested / "intent.yml").write_text(_ORIGINAL)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(project)

    result = CliRunner().invoke(
        apply,
        [
            "../myapp/checkouts/myapp/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (project / "keep.txt").read_text() == "keep\n"
    assert not (project / "manage.py").exists()
    assert not (project / ".quickscale").exists()
    assert (nested / "manage.py").exists()


def test_apply_refuses_an_arrival_after_the_empty_sample(tmp_path, monkeypatch) -> None:
    """A note saved just after the empty sample refuses through the guarded path."""
    project = tmp_path / "myapp"
    project.mkdir()
    config = tmp_path / "intent.yml"
    config.write_text(_ORIGINAL)
    real_check = _generation._target_is_publishable_empty
    calls = {"count": 0}

    def _sample_then_arrive(output_path, **kwargs):
        result = real_check(output_path, **kwargs)
        calls["count"] += 1
        if calls["count"] == 3:
            (project / "notes.txt").write_text("arrived\n")
        return result

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    monkeypatch.setattr(
        _generation, "_target_is_publishable_empty", _sample_then_arrive
    )
    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "changed while apply prepared" in result.output
    assert calls["count"] == 3
    assert (project / "notes.txt").read_text() == "arrived\n"
    assert not (project / "manage.py").exists()
    assert not (project / ".git").exists()


def test_apply_output_path_uses_a_nested_project_through_an_ancestor_alias(
    tmp_path,
) -> None:
    """An alias above the project does not select the outer same-slug root."""
    work = tmp_path / "work"
    outer = work / "myapp"
    nested = outer / "checkouts" / "myapp"
    nested.mkdir(parents=True)
    alias = tmp_path / "checkout-alias"
    alias.symlink_to(work, target_is_directory=True)

    direct = _generation._determine_output_path(
        work / "myapp" / "checkouts" / "myapp" / "intent.yml", "myapp"
    )
    aliased = _generation._determine_output_path(
        alias / "myapp" / "checkouts" / "myapp" / "intent.yml", "myapp"
    )

    assert direct == nested.resolve()
    assert aliased == direct


def test_force_apply_publishes_a_nested_project_through_an_ancestor_alias(
    tmp_path, monkeypatch
) -> None:
    """An ancestor alias keeps the explicit nested checkout as the target."""
    work = tmp_path / "work"
    outer = work / "myapp"
    outer.mkdir(parents=True)
    (outer / "keep.txt").write_text("keep\n")
    nested = outer / "checkouts" / "myapp"
    nested.mkdir(parents=True)
    (nested / "intent.yml").write_text(_ORIGINAL)
    (tmp_path / "checkout-alias").symlink_to(work, target_is_directory=True)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        apply,
        [
            "checkout-alias/myapp/checkouts/myapp/intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (outer / "keep.txt").read_text() == "keep\n"
    assert not (outer / "manage.py").exists()
    assert not (outer / ".quickscale").exists()
    assert (nested / "manage.py").exists()


def test_apply_output_path_ignores_the_config_referent_checkout(
    tmp_path, monkeypatch
) -> None:
    """A config referent in another same-slug checkout does not select its root."""
    work = tmp_path / "work"
    work.mkdir()
    archive_project = tmp_path / "archive" / "myapp"
    archive_project.mkdir(parents=True)
    referent = archive_project / "desired.yml"
    referent.write_text(_ORIGINAL)
    config = work / "intent.yml"
    config.symlink_to(referent)
    monkeypatch.chdir(work)

    assert _generation._determine_output_path(config, "myapp") == work / "myapp"


def test_force_apply_ignores_an_external_same_slug_config_referent(
    tmp_path, monkeypatch
) -> None:
    """An external same-slug config referent is never the publication root."""
    work = tmp_path / "work"
    work.mkdir()
    archive = tmp_path / "archive" / "myapp"
    archive.mkdir(parents=True)
    (archive / "keep.txt").write_text("keep\n")
    (archive / "desired.yml").write_text(_ORIGINAL)
    (work / "intent.yml").symlink_to(archive / "desired.yml")

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(work)

    result = CliRunner().invoke(
        apply,
        [
            "intent.yml",
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (work / "myapp" / "manage.py").exists()
    assert (archive / "keep.txt").read_text() == "keep\n"
    assert not (archive / "manage.py").exists()
    assert not (archive / ".quickscale").exists()


def test_apply_output_path_keeps_a_symlink_free_path_from_an_ancestor(
    tmp_path, monkeypatch
) -> None:
    """An unrelated slug-named ancestor does not select the publication root."""
    work = tmp_path / "work"
    work.mkdir()
    configs = tmp_path / "imports" / "myapp" / "configs"
    configs.mkdir(parents=True)
    config = configs / "intent.yml"
    config.write_text(_ORIGINAL)
    monkeypatch.chdir(work)

    assert _generation._determine_output_path(config, "myapp") == work / "myapp"


def test_force_apply_publishes_under_cwd_for_a_symlink_free_external_config(
    tmp_path, monkeypatch
) -> None:
    """A symlink-free external config keeps the cwd slug target and leaves it."""
    work = tmp_path / "work"
    work.mkdir()
    configs = tmp_path / "imports" / "myapp" / "configs"
    configs.mkdir(parents=True)
    config = configs / "intent.yml"
    config.write_text(_ORIGINAL)

    def _staged(_config, staged: Path) -> bool:
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "manage.py").write_text("# generated\n")
        return True

    def _stop(*args, **kwargs):
        raise click.ClickException("post-publication stop")

    monkeypatch.setattr(_generation, "_generate_project", _staged)
    monkeypatch.setattr(_generation._git_ops, "_init_git_with_config", _stop)
    monkeypatch.chdir(work)
    expected_config_bytes = config.read_bytes()
    imports_root = tmp_path / "imports"
    source_tree = sorted(
        (
            path.relative_to(imports_root).as_posix(),
            path.is_dir(),
            None if path.is_dir() else path.read_bytes(),
        )
        for path in imports_root.rglob("*")
    )

    result = CliRunner().invoke(
        apply,
        [
            str(config),
            "--force",
            "--no-docker",
            "--acknowledge-contract-vintage",
            "--yes",
        ],
    )

    assert result.exit_code != 0
    assert "post-publication stop" in result.output
    assert (work / "myapp" / "manage.py").exists()
    assert config.read_bytes() == expected_config_bytes
    assert (
        sorted(
            (
                path.relative_to(imports_root).as_posix(),
                path.is_dir(),
                None if path.is_dir() else path.read_bytes(),
            )
            for path in imports_root.rglob("*")
        )
        == source_tree
    )


def test_apply_output_path_accepts_a_dotdot_after_a_real_component(
    tmp_path, monkeypatch
) -> None:
    """Only a ``..`` immediately after a symlink is refused as ambiguous."""
    real = tmp_path / "real"
    project = real / "myapp"
    project.mkdir(parents=True)
    (project / "sub").mkdir()
    (tmp_path / "alias").symlink_to(real, target_is_directory=True)
    monkeypatch.chdir(tmp_path)

    assert (
        _generation._determine_output_path(
            tmp_path / "alias" / "myapp" / "sub" / ".." / "intent.yml",
            "myapp",
        )
        == project.resolve()
    )
