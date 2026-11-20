"""Regression gate for the open SA582 findings F-021 and F-024.

Both tests exercise the force-swap rollback through the module that exists on
``v90`` and on the SA582 branch; the call helper selects only the parameters
the local ``_swap_generated_project`` accepts.
"""

from __future__ import annotations

import inspect
import os
import shutil
import stat
from pathlib import Path
from types import SimpleNamespace

import click
import pytest

import quickscale_cli.commands._generation as _generation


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


@pytest.mark.xfail(
    strict=True,
    reason="F-021: force rollback deletes a late file inside a moved tree",
)
def test_force_rollback_preserves_late_file_inside_moved_tree(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A file created inside a moved tree after the move survives rollback."""
    output = tmp_path / "myapp"
    output.mkdir()
    (output / "sentinel.txt").write_text("keep\n")

    monkeypatch.setattr(_generation, "_generate_project", _staged_project)
    real_move = shutil.move
    late_directory: list[Path] = []
    failed: list[int] = []

    def controlled_move(source: object, destination: object, *args: object) -> object:
        result = real_move(source, destination, *args)
        src = Path(source)
        dest = Path(destination)
        if dest.parent != output or failed:
            return result
        if not late_directory and src.is_dir():
            (dest / "operator-notes.txt").write_text("operator notes\n")
            late_directory.append(dest)
            return result
        if late_directory:
            failed.append(1)
            raise OSError("F-021 injected failure after the late note")
        return result

    monkeypatch.setattr(shutil, "move", controlled_move)

    with pytest.raises(click.Abort):
        _call_swap(output)

    assert (output / "sentinel.txt").read_text() == "keep\n"
    assert (output / "pkg" / "operator-notes.txt").read_text() == "operator notes\n"


@pytest.mark.xfail(
    strict=True,
    reason="F-024: restoring a populated 0555 directory fails",
)
@pytest.mark.skipif(os.geteuid() == 0, reason="root can write into a 0555 directory")
def test_force_rollback_restores_populated_readonly_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A populated 0555 directory is restored with its file and mode."""
    output = tmp_path / "myapp"
    output.mkdir()
    private = output / "private"
    private.mkdir()
    (private / "secret.txt").write_text("secret\n")
    private.chmod(0o555)

    monkeypatch.setattr(_generation, "_generate_project", _staged_project)
    real_move = shutil.move

    def fail_first_staged_move(
        source: object, destination: object, *args: object
    ) -> object:
        source_path = Path(source)
        # The staged project is ``<mkdtemp>/myapp``; the target is
        # ``<test root>/myapp``.  Fail only the staged move, not the backup.
        if (
            source_path.parent.name == "myapp"
            and source_path.parent.parent.name.startswith("tmp")
        ):
            raise OSError("F-024 injected staged-move failure")
        return real_move(source, destination, *args)

    monkeypatch.setattr(shutil, "move", fail_first_staged_move)

    with pytest.raises(click.Abort):
        _call_swap(output)

    restored = output / "private"
    assert (restored / "secret.txt").read_text() == "secret\n"
    assert stat.S_IMODE(restored.stat().st_mode) == 0o555
