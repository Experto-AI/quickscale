"""Descriptor-bound removal of apply-owned directory trees.

Both the path-bound cleanup and the portable descriptor fallback use this
implementation, so the marker-last rule and the failure reporting stay in
one place.
"""

from __future__ import annotations

import os

import click


def remove_tree_at(dir_fd: int, last_name: str | None = None) -> None:
    """Remove every entry below an open directory descriptor, never a path.

    *last_name* is removed after the other entries, so a marker-owned stage
    keeps its ownership proof until its payload is already gone.
    """
    try:
        names = os.listdir(dir_fd)
    except OSError as error:
        raise click.ClickException(
            f"Could not enumerate apply-owned staging: {error}"
        ) from error
    if last_name in names:
        names = [name for name in names if name != last_name] + [last_name]
    for name in names:
        try:
            child_fd = os.open(
                name,
                os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                dir_fd=dir_fd,
            )
        except OSError:
            try:
                os.unlink(name, dir_fd=dir_fd)
            except FileNotFoundError:
                continue
            except OSError as error:
                raise click.ClickException(
                    f"Could not remove an apply-owned entry: {name}: {error}"
                ) from error
            continue
        try:
            try:
                os.fchmod(child_fd, 0o700)
            except OSError as error:
                raise click.ClickException(
                    f"Could not prepare apply-owned staging for removal: {error}"
                ) from error
            remove_tree_at(child_fd)
        finally:
            os.close(child_fd)
        try:
            os.rmdir(name, dir_fd=dir_fd)
        except FileNotFoundError:
            continue
        except OSError as error:
            raise click.ClickException(
                f"Could not remove an apply-owned directory: {name}: {error}"
            ) from error
