"""Focused tests for the shared preparation's safe restore boundary."""

from __future__ import annotations

import hashlib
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
