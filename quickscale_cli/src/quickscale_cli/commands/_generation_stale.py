"""Stale apply-owned entry cleanup for the publication boundary.

Implementation detail of :mod:`quickscale_cli.commands._generation_private`.
The helpers are passed in so this module stays independent of the private
publication primitives and their tests can keep patching them.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import click

_Recognised = tuple[str, str | None, str | None]


def remove_stale_apply_staging(
    output_path: Path,
    verify: Callable[[], None] | None = None,
    expected_identity: tuple[int, int] | None = None,
    *,
    classify: Callable[[Path], _Recognised | None],
    discard_directory: Callable[..., bool],
    discard_fifo: Callable[[Path, tuple[int, int]], bool],
    shape_matches: Callable[[Path, str, str | None, str | None], bool],
) -> None:
    """Remove apply-owned probe/staging entries left by a cancelled run.

    The admitted project directory is opened once and every inspection and
    quarantine goes through that descriptor, so replacing the public pathname
    cannot redirect cleanup into a successor.  The entry identity is recorded
    before classification and the recognised shape is re-proved after the
    atomic quarantine rename.
    """
    try:
        descriptor = os.open(
            output_path,
            os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
        )
    except OSError:
        return
    try:
        directory_info = os.fstat(descriptor)
        if (
            expected_identity is not None
            and (
                directory_info.st_dev,
                directory_info.st_ino,
            )
            != expected_identity
        ):
            raise click.ClickException(
                "The apply target changed while apply prepared its publication: "
                f"{output_path}. Re-run 'quickscale apply'."
            )
        bound = Path(f"/dev/fd/{descriptor}")
        try:
            entries = list(bound.iterdir())
        except OSError as error:
            raise click.ClickException(
                f"Could not bind the apply target for cleanup: {output_path}: {error}"
            ) from error
        for entry in entries:
            if verify is not None:
                verify()
            display = output_path / entry.name
            try:
                info = os.lstat(entry)
            except OSError:
                continue
            identity = (info.st_dev, info.st_ino)
            recognised = classify(entry)
            if recognised is None:
                continue
            shape, marker_name, token = recognised
            if shape == "fifo":
                removed = discard_fifo(entry, identity)
                if not removed or os.path.lexists(entry):
                    raise click.ClickException(
                        "Could not remove apply-owned staging left by an "
                        f"interrupted run: {display}. Re-run 'quickscale apply' "
                        "or remove it manually."
                    )
                continue
            removed = discard_directory(
                entry,
                token if shape == "marker" else None,
                marker_name if shape == "marker" else None,
                identity=identity,
                verify_shape=lambda candidate, shape=shape, marker_name=marker_name, token=token: (
                    shape_matches(candidate, shape, marker_name, token)
                ),
            )
            if not removed or os.path.lexists(entry):
                raise click.ClickException(
                    "Could not remove apply-owned staging left by an interrupted "
                    f"run: {display} (or its .qs-discard-* quarantine). Re-run "
                    "'quickscale apply' or remove it manually."
                )
    finally:
        os.close(descriptor)
