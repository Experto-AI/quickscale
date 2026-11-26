"""Focused tests for the shared preparation's safe restore boundary."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import prepare_publish
import pytest

SCRIPTS = Path(__file__).resolve().parent
PREPARE = SCRIPTS / "prepare_publish.py"
PACKAGE = "quickscale_core"
ORIGINAL_PYPROJECT = """\
[project]
name = "quickscale-core"
version = "0.90.0"
readme = "README.md"

[tool.poetry]
name = "quickscale-core"
version = "0.90.0"
readme = "../README.md"

[tool.poetry.dependencies]
python = "^3.14"
quickscale-ui = {path = "../quickscale_ui"}
"""
PREPARED_DEP = 'quickscale-ui = "^0.90.0"'


def _run(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(PREPARE), *arguments],
        capture_output=True,
        text=True,
    )


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    package = root / PACKAGE
    package.mkdir(parents=True)
    (root / "README.md").write_text("# root readme\n", encoding="utf-8")
    (package / "pyproject.toml").write_text(ORIGINAL_PYPROJECT, encoding="utf-8")
    return root


def _prepare(root: Path) -> None:
    result = _run("prepare", "--repo-root", str(root), "--package", PACKAGE, "--version", "0.90.0")
    assert result.returncode == 0, result.stderr


def test_safe_restore_preserves_a_mismatched_edit_and_its_backup(tmp_path: Path) -> None:
    """A retry cannot overwrite an edited pyproject after prepare refused it."""
    root = _repo(tmp_path)
    _prepare(root)
    package = root / PACKAGE
    pyproject = package / "pyproject.toml"
    backup = package / "pyproject.toml.backup"
    pyproject.write_text(
        pyproject.read_text(encoding="utf-8") + "\n# local edit\n", encoding="utf-8"
    )

    result = _run(
        "restore",
        "--repo-root",
        str(root),
        "--package",
        PACKAGE,
        "--if-safe",
        "--version",
        "0.90.0",
    )

    assert result.returncode == 1, result.stderr
    assert "# local edit" in pyproject.read_text(encoding="utf-8")
    assert backup.is_file()
    assert not (package / "README.md").exists()
    assert not (package / ".prepare_publish_readme_copy").exists()


def test_safe_restore_preserves_an_unmarked_identical_readme(tmp_path: Path) -> None:
    """Byte equality is not ownership evidence on the safe path."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    (package / "README.md").write_bytes((root / "README.md").read_bytes())

    result = _run(
        "restore",
        "--repo-root",
        str(root),
        "--package",
        PACKAGE,
        "--if-safe",
        "--version",
        "0.90.0",
    )

    assert result.returncode == 0, result.stderr
    assert (package / "README.md").is_file()


def test_safe_restore_accepts_the_prepared_form_and_removes_the_copy(tmp_path: Path) -> None:
    """The recognized prepared form restores the original and removes the helper README."""
    root = _repo(tmp_path)
    _prepare(root)
    package = root / PACKAGE
    assert PREPARED_DEP in (package / "pyproject.toml").read_text(encoding="utf-8")
    assert (package / "README.md").is_file()

    result = _run(
        "restore",
        "--repo-root",
        str(root),
        "--package",
        PACKAGE,
        "--if-safe",
        "--version",
        "0.90.0",
    )

    assert result.returncode == 0, result.stderr
    assert (package / "pyproject.toml").read_text(encoding="utf-8") == ORIGINAL_PYPROJECT
    assert not (package / "pyproject.toml.backup").exists()
    assert not (package / "README.md").exists()
    assert not (package / ".prepare_publish_readme_copy").exists()


def test_copy_readme_is_atomic_and_preserves_package_owned_files(tmp_path: Path) -> None:
    """An interrupted copy leaves no partial target; unmarked files are preserved."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text("", encoding="utf-8")
    stale = package / ".README.md.tmp"
    stale.write_text("partial", encoding="utf-8")

    assert prepare_publish.copy_readme(root, PACKAGE) is True
    assert (package / "README.md").read_bytes() == (root / "README.md").read_bytes()
    assert not stale.exists()
    assert marker.is_file()

    second_root = _repo(tmp_path / "second")
    second_package = second_root / PACKAGE
    (second_package / "README.md").write_text("# package owned\n", encoding="utf-8")

    assert prepare_publish.copy_readme(second_root, PACKAGE) is False
    assert (second_package / "README.md").read_text(encoding="utf-8") == "# package owned\n"


def test_copy_readme_interruption_publishes_no_partial_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A copy interrupted after partial bytes leaves no target and retries cleanly."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    real_copyfile = prepare_publish.shutil.copyfile

    def interrupted_copy(source: Path, target: Path) -> None:
        Path(target).write_text("partial", encoding="utf-8")
        raise OSError("interrupted")

    monkeypatch.setattr(prepare_publish.shutil, "copyfile", interrupted_copy)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert not (package / "README.md").exists()
    assert not (package / ".README.md.tmp").exists()
    assert (package / prepare_publish.README_COPY_MARKER).is_file()

    monkeypatch.setattr(prepare_publish.shutil, "copyfile", real_copyfile)
    assert prepare_publish.copy_readme(root, PACKAGE) is True
    assert (package / "README.md").read_bytes() == (root / "README.md").read_bytes()


def test_interrupted_marker_is_cleared_and_a_later_owned_readme_is_preserved(
    tmp_path: Path,
) -> None:
    """An unfinished copy's marker cannot later delete a genuine package README."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text("", encoding="utf-8")
    (package / ".README.md.tmp").write_text("partial", encoding="utf-8")

    assert prepare_publish.remove_readme(package) is False
    assert not marker.exists()
    assert not (package / ".README.md.tmp").exists()

    (package / "README.md").write_text("# package owned\n", encoding="utf-8")
    assert prepare_publish.remove_readme(package) is False
    assert (package / "README.md").read_text(encoding="utf-8") == "# package owned\n"


def test_unexplained_temporary_readme_is_refused(tmp_path: Path) -> None:
    """An unmarked temporary file is not overwritten as a helper copy."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    temporary = package / ".README.md.tmp"
    temporary.write_text("maintainer draft", encoding="utf-8")

    with pytest.raises(prepare_publish.PreparePublishError, match="unexplained temporary"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert temporary.read_text(encoding="utf-8") == "maintainer draft"
    assert not (package / "README.md").exists()


def test_unexplained_dangling_symlink_is_refused(tmp_path: Path) -> None:
    """A dangling link at the temp path is not treated as a free helper slot."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    temporary = package / ".README.md.tmp"
    temporary.symlink_to(package / "missing.md")

    with pytest.raises(prepare_publish.PreparePublishError, match="unexplained temporary"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert temporary.is_symlink()
    assert not (package / "README.md").exists()


def test_marker_only_recovery_state_clears_and_retries(tmp_path: Path) -> None:
    """Cleanup interrupted after the temp removal still clears and retries."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text("", encoding="utf-8")

    assert prepare_publish.remove_readme(package) is False
    assert not marker.exists()
    assert prepare_publish.copy_readme(root, PACKAGE) is True
    assert (package / "README.md").read_bytes() == (root / "README.md").read_bytes()


def test_stale_marker_cannot_delete_a_replaced_package_readme(tmp_path: Path) -> None:
    """A marker from an unfinished copy cannot delete a later package README."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text(
        hashlib.sha256((root / "README.md").read_bytes()).hexdigest(), encoding="utf-8"
    )
    (package / "README.md").write_text("# package owned\n", encoding="utf-8")

    assert prepare_publish.remove_readme(package) is False
    assert (package / "README.md").read_text(encoding="utf-8") == "# package owned\n"
    assert not marker.exists()


def test_empty_marker_cannot_delete_a_package_readme(tmp_path: Path) -> None:
    """An empty marker is not evidence that the helper published the file."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text("", encoding="utf-8")
    (package / "README.md").write_text("# package owned\n", encoding="utf-8")

    assert prepare_publish.remove_readme(package) is False
    assert (package / "README.md").read_text(encoding="utf-8") == "# package owned\n"
    assert not marker.exists()


def test_cleanup_interruption_keeps_the_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed temp removal leaves the marker so the next cleanup can retry."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text(
        hashlib.sha256((root / "README.md").read_bytes()).hexdigest(), encoding="utf-8"
    )
    (package / "README.md").write_bytes((root / "README.md").read_bytes())
    temporary = package / ".README.md.tmp"
    temporary.write_text("partial", encoding="utf-8")
    real_unlink = Path.unlink

    def failing_unlink(path: Path, *args: object, **kwargs: object) -> None:
        if path == temporary:
            raise OSError("interrupted")
        real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", failing_unlink)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.remove_readme(package)
    assert marker.exists()

    monkeypatch.setattr(Path, "unlink", real_unlink)
    assert prepare_publish.remove_readme(package) is False
    assert not marker.exists()
    assert not temporary.exists()


def test_interrupted_prepared_write_keeps_the_original_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted publication leaves the original bytes and the backup."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    pyproject = package / "pyproject.toml"
    backup = package / "pyproject.toml.backup"
    original = pyproject.read_text(encoding="utf-8")
    pyproject.chmod(0o640)
    real_replace = prepare_publish.os.replace

    def interrupted_replace(source: Path, target: Path) -> None:
        if Path(target) == pyproject:
            Path(source).write_text("partial", encoding="utf-8")
            raise OSError("interrupted")
        real_replace(source, target)

    monkeypatch.setattr(prepare_publish.os, "replace", interrupted_replace)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")

    assert pyproject.read_text(encoding="utf-8") == original
    assert pyproject.stat().st_mode & 0o777 == 0o640
    assert backup.read_text(encoding="utf-8") == original
    assert not list(package.glob(f".{pyproject.name}.*.tmp"))

    monkeypatch.setattr(prepare_publish.os, "replace", real_replace)
    prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")
    assert PREPARED_DEP in pyproject.read_text(encoding="utf-8")
    assert prepare_publish.restore_pyproject_if_safe(PACKAGE, pyproject, "0.90.0") is True
    assert pyproject.read_text(encoding="utf-8") == original
    assert pyproject.stat().st_mode & 0o777 == 0o640


def test_interrupted_backup_copy_leaves_no_backup_and_retries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted backup copy leaves no partial backup and a retry succeeds."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    pyproject = package / "pyproject.toml"
    backup = package / "pyproject.toml.backup"
    original = pyproject.read_text(encoding="utf-8")
    real_copyfile = prepare_publish.shutil.copyfile

    def interrupted_copy(source: Path, target: Path) -> None:
        Path(target).write_text("partial", encoding="utf-8")
        raise OSError("interrupted")

    monkeypatch.setattr(prepare_publish.shutil, "copyfile", interrupted_copy)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")

    assert not backup.exists()
    assert pyproject.read_text(encoding="utf-8") == original

    monkeypatch.setattr(prepare_publish.shutil, "copyfile", real_copyfile)
    prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")
    assert backup.is_file()
    assert PREPARED_DEP in pyproject.read_text(encoding="utf-8")
    assert prepare_publish.restore_pyproject_if_safe(PACKAGE, pyproject, "0.90.0") is True
    assert pyproject.read_text(encoding="utf-8") == original


def test_linked_readme_marker_is_refused(tmp_path: Path) -> None:
    """A marker symlink is never written through into its source target."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    sentinel = package / "sentinel.txt"
    sentinel.write_text("original", encoding="utf-8")
    marker = package / prepare_publish.README_COPY_MARKER
    marker.symlink_to(sentinel)

    with pytest.raises(prepare_publish.PreparePublishError, match="linked README marker"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert sentinel.read_text(encoding="utf-8") == "original"
    assert marker.is_symlink()
    assert not (package / "README.md").exists()


def test_symlinked_pyproject_is_refused(tmp_path: Path) -> None:
    """A linked pyproject is refused before any byte of its target changes."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    target = tmp_path / "source-pyproject.toml"
    target.write_text(ORIGINAL_PYPROJECT, encoding="utf-8")
    pyproject = package / "pyproject.toml"
    pyproject.unlink()
    pyproject.symlink_to(target)

    with pytest.raises(prepare_publish.PreparePublishError, match="symlinked"):
        prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")

    assert target.read_text(encoding="utf-8") == ORIGINAL_PYPROJECT
    assert not (package / "pyproject.toml.backup").exists()


def test_prepare_and_restore_preserve_the_pyproject_mode(tmp_path: Path) -> None:
    """The backup and the restored file keep the original permission bits."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    pyproject = package / "pyproject.toml"
    pyproject.chmod(0o640)

    prepare_publish.prepare_pyproject(PACKAGE, pyproject, "0.90.0")

    assert pyproject.stat().st_mode & 0o777 == 0o640
    assert (package / "pyproject.toml.backup").stat().st_mode & 0o777 == 0o640
    assert prepare_publish.restore_pyproject_if_safe(PACKAGE, pyproject, "0.90.0") is True
    assert pyproject.stat().st_mode & 0o777 == 0o640


def test_interrupted_copy_does_not_claim_a_later_identical_readme(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unfinished copy's pending marker cannot authorize deleting a later copy."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    real_copyfile = prepare_publish.shutil.copyfile

    def interrupted_copy(source: Path, target: Path) -> None:
        raise OSError("interrupted")

    monkeypatch.setattr(prepare_publish.shutil, "copyfile", interrupted_copy)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert marker.read_text(encoding="utf-8") == prepare_publish.PENDING_MARKER
    monkeypatch.setattr(prepare_publish.shutil, "copyfile", real_copyfile)
    (package / "README.md").write_bytes((root / "README.md").read_bytes())

    assert prepare_publish.remove_readme(package) is False
    assert (package / "README.md").is_file()
    assert not marker.exists()


def test_interrupted_after_publication_cleans_only_the_helper_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A post-rename interruption is recovered from the pending inode."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    real_write = prepare_publish._write_atomic

    def failing_write(target: Path, content: str) -> None:
        if (
            Path(target) == marker
            and len(content) == 64
            and all(char in "0123456789abcdef" for char in content)
        ):
            raise OSError("interrupted")
        real_write(target, content)

    monkeypatch.setattr(prepare_publish, "_write_atomic", failing_write)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.copy_readme(root, PACKAGE)

    assert (package / "README.md").read_bytes() == (root / "README.md").read_bytes()
    recorded = marker.read_text(encoding="utf-8").strip()
    assert recorded.startswith(f"{prepare_publish.PENDING_MARKER}:")
    monkeypatch.setattr(prepare_publish, "_write_atomic", real_write)
    assert prepare_publish.remove_readme(package) is True
    assert not (package / "README.md").exists()
    assert not marker.exists()


def test_interrupted_after_publication_preserves_an_in_place_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A post-rename interruption cannot delete a maintainer's in-place edit."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    real_write = prepare_publish._write_atomic

    def failing_write(target: Path, content: str) -> None:
        if (
            Path(target) == marker
            and len(content) == 64
            and all(char in "0123456789abcdef" for char in content)
        ):
            raise OSError("interrupted")
        real_write(target, content)

    monkeypatch.setattr(prepare_publish, "_write_atomic", failing_write)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.copy_readme(root, PACKAGE)

    readme = package / "README.md"
    readme.write_text("maintainer edit", encoding="utf-8")
    monkeypatch.setattr(prepare_publish, "_write_atomic", real_write)

    assert prepare_publish.remove_readme(package) is False
    assert readme.read_text(encoding="utf-8") == "maintainer edit"
    assert not marker.exists()


def test_interrupted_after_publication_preserves_a_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A new inode with identical bytes is package-owned, not a helper copy."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    real_write = prepare_publish._write_atomic

    def failing_write(target: Path, content: str) -> None:
        if (
            Path(target) == marker
            and len(content) == 64
            and all(char in "0123456789abcdef" for char in content)
        ):
            raise OSError("interrupted")
        real_write(target, content)

    monkeypatch.setattr(prepare_publish, "_write_atomic", failing_write)
    with pytest.raises(OSError, match="interrupted"):
        prepare_publish.copy_readme(root, PACKAGE)

    readme = package / "README.md"
    replacement = package / "replacement.md"
    replacement.write_bytes((root / "README.md").read_bytes())
    readme.unlink()
    replacement.replace(readme)
    monkeypatch.setattr(prepare_publish, "_write_atomic", real_write)

    assert prepare_publish.remove_readme(package) is False
    assert readme.read_bytes() == (root / "README.md").read_bytes()
    assert not marker.exists()


def test_resolve_readme_copy_removes_a_helper_copy(tmp_path: Path) -> None:
    """A matching digest proves helper ownership in the staged copy."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    prepare_publish.copy_readme(root, PACKAGE)

    assert prepare_publish.resolve_readme_copy(package) == "removed"
    assert not (package / "README.md").exists()
    assert not (package / prepare_publish.README_COPY_MARKER).exists()


def test_resolve_readme_copy_preserves_an_edited_copy(tmp_path: Path) -> None:
    """An edited README is package-owned and keeps its bytes."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    prepare_publish.copy_readme(root, PACKAGE)
    readme = package / "README.md"
    readme.write_text("maintainer edit", encoding="utf-8")

    assert prepare_publish.resolve_readme_copy(package) == "preserved"
    assert readme.read_text(encoding="utf-8") == "maintainer edit"
    assert not (package / prepare_publish.README_COPY_MARKER).exists()


def test_resolve_readme_copy_clears_a_marker_without_a_readme(tmp_path: Path) -> None:
    """An unfinished copy's marker is cleared without inventing a README."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    marker = package / prepare_publish.README_COPY_MARKER
    marker.write_text(prepare_publish.PENDING_MARKER, encoding="utf-8")

    assert prepare_publish.resolve_readme_copy(package) == "cleared"
    assert not marker.exists()
    assert not (package / "README.md").exists()


def test_malformed_pending_marker_preserves_the_readme(tmp_path: Path) -> None:
    """An invalid pending payload is not ownership evidence."""
    root = _repo(tmp_path)
    package = root / PACKAGE
    readme = package / "README.md"
    readme.write_text("placeholder", encoding="utf-8")
    digest = hashlib.sha256(readme.read_bytes()).hexdigest()
    marker = package / prepare_publish.README_COPY_MARKER

    for recorded in (f"pending::{digest}", f"pending:unknown:{digest}", f"pending:²:{digest}"):
        marker.write_text(recorded, encoding="utf-8")
        assert prepare_publish.remove_readme(package) is False
        assert readme.read_text(encoding="utf-8") == "placeholder"
        assert not marker.exists()


def test_symlinked_source_readme_is_not_identity_evidence(tmp_path: Path) -> None:
    """A linked source README stays package-owned in the staged copy."""
    source = tmp_path / "source" / PACKAGE
    source.mkdir(parents=True)
    helper_readme = source / "README.md"
    helper_bytes = b"helper copy\n"
    helper_readme.write_bytes(helper_bytes)
    inode = helper_readme.stat().st_ino
    digest = hashlib.sha256(helper_bytes).hexdigest()
    maintainer = source / "maintainer.md"
    helper_readme.replace(maintainer)
    (source / "README.md").symlink_to("maintainer.md")
    (source / prepare_publish.README_COPY_MARKER).write_text(
        f"pending:{inode}:{digest}", encoding="utf-8"
    )
    staged = tmp_path / "staged" / PACKAGE
    shutil.copytree(source, staged, symlinks=True)

    assert prepare_publish.resolve_readme_copy(staged, source_dir=source) == "preserved"
    assert (staged / "README.md").is_symlink()
    assert (staged / "README.md").read_text(encoding="utf-8") == "helper copy\n"
