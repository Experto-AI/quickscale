"""Output-target admission checks for apply generation.

Implementation detail of :mod:`quickscale_cli.commands._generation`; these
helpers decide whether an existing destination is apply's own bookkeeping or
belongs to another writer.
"""

from __future__ import annotations

import os
from pathlib import Path

import click

import quickscale_cli.commands._apply_lock as _apply_lock
import quickscale_cli.commands._generation_files as _files
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.utils.module_checkpoints as _module_checkpoints
from quickscale_core.schema.config_schema import QuickScaleConfig
from quickscale_core.schema.state_schema import (
    QuickScaleState,
)

_APPLY_STAGING_PREFIXES = (".qs-probe-", ".qs-publish-", ".qs-discard-", ".qs-fifo-")
_ITERATE_SCRATCH_MARKER = ".qs-stage-owner"  # iterate-promotion scratch marker


def _is_iterate_scratch_marker(directory: Path) -> bool:
    """Return whether the marker token matches the scratch directory name."""
    try:
        token = (
            (directory / _ITERATE_SCRATCH_MARKER).read_text(encoding="utf-8").strip()
        )
    except OSError, UnicodeDecodeError:
        return False
    return (
        len(token) == 32
        and all(char in "0123456789abcdef" for char in token)
        and directory.name == f".scratch-{token}"
    )


def _generation_staging_parent(output_path: Path) -> Path:
    """Return the iterate token scratch root, or the ordinary sibling parent."""
    output_parent = output_path.parent
    ambient_tmpdir = os.environ.get("TMPDIR")
    if not ambient_tmpdir:
        return output_parent
    try:
        candidate = Path(ambient_tmpdir).resolve()
        parent = output_parent.resolve()
    except OSError:
        return output_parent
    if candidate.parent == parent and _is_iterate_scratch_marker(candidate):
        return candidate
    return output_parent


def _check_output_directory(
    output_path: Path,
    existing_state: QuickScaleState | None,
    force: bool,
    *,
    first_provision_retry: bool = False,
) -> None:
    """Check if output directory is valid and handle existing content.

    *first_provision_retry* admits a non-empty target whose pending ledger
    carries an intent and whose module prefixes are verified completed
    embeds; its generation already ran, so a plain retry must not require
    ``--force`` and must not replace it.
    """
    if output_path.is_symlink():
        raise click.ClickException(
            f"The apply target is a symbolic link: {output_path}"
        )
    state_dir = output_path / ".quickscale"
    if state_dir.is_symlink():
        raise click.ClickException(
            f"The apply target's state directory is a symbolic link: {state_dir}"
        )
    if not output_path.exists() or not any(output_path.iterdir()):
        click.echo(f"\n📁 Output directory: {output_path}")
        return

    if first_provision_retry:
        click.echo(f"\n📁 Resuming interrupted first-provision apply: {output_path}")
        return

    if existing_state is not None:
        click.echo(f"\n📁 Existing project detected: {output_path}")
        click.echo("   Performing incremental apply (only changes will be made)")
        return

    if _target_is_publishable_empty(output_path, allow_config=True):
        click.echo(f"\n📁 Output directory: {output_path}")
        return

    if not force and _has_apply_staging_entry(output_path):
        # A plain retry may remove a stage an interrupted apply left behind,
        # but the cleanup never authorizes publication over a target that
        # still holds other entries.
        _remove_apply_staging_before_refusal(output_path)
        if _target_is_publishable_empty(output_path, allow_config=True):
            click.echo(f"\n📁 Output directory: {output_path}")
            return

    if not force:
        unproven = _unproven_stage_entry(output_path)
        if unproven is not None:
            raise click.ClickException(
                "An apply staging entry could not be proven apply-owned: "
                f"{unproven}. Inspect it before removing it."
            )
        click.secho(
            f"\n❌ Directory already exists and is not empty: {output_path}",
            fg="red",
            err=True,
        )
        click.echo(
            "   Use --force to overwrite or remove the directory first",
            err=True,
        )
        raise click.Abort()
    else:
        click.secho(
            f"\n⚠️  --force: Will overwrite existing content in {output_path}",
            fg="yellow",
        )


def _unproven_stage_entry(output_path: Path) -> Path | None:
    """Return an apply-named entry stale cleanup could not classify."""
    try:
        entries = list(output_path.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.startswith(_APPLY_STAGING_PREFIXES):
            continue
        try:
            recognised = _files._stale_apply_entry(entry)
        except click.ClickException:
            return entry
        if recognised is None:
            return entry
    return None


def _has_apply_staging_entry(output_path: Path) -> bool:
    """Return whether the target names an entry stale cleanup may own."""
    try:
        return any(
            entry.name.startswith(_APPLY_STAGING_PREFIXES)
            for entry in output_path.iterdir()
        )
    except OSError:
        return False


def _remove_apply_staging_before_refusal(output_path: Path) -> None:
    """Run the owned-stage cleanup under the shared lock before a refusal.

    This keeps the ordinary retry promised by a retained-stage diagnostic:
    the verified apply-owned stage is removed, while every other entry stays
    and still prevents publication.
    """
    identity = _files._directory_identity(output_path)
    owned_lock = _apply_lock._advisory_lock.AdvisoryLock(output_path, operation="apply")
    try:
        lock = _apply_lock._acquire_apply_lock(output_path, owned_lock)
    except BaseException:
        owned_lock.release()
        raise
    try:
        _files._verify_publication_lock(lock, output_path)
        _operation_admission.enforce_project_admission(
            output_path,
            operation="apply",
        )
        _files._require_atomic_publication(output_path)
        _files._remove_stale_apply_staging(
            output_path,
            verify=lambda: _files._verify_publication_lock(lock, output_path),
            expected_identity=identity,
        )
    finally:
        lock.release()


def _target_is_publishable_empty(
    output_path: Path,
    *,
    allow_config: bool = False,
) -> bool:
    """Return whether the target holds only apply's own bookkeeping.

    Allowed: ``.quickscale`` (state lock only), apply-owned stale probe and
    staging entries (including a rollback-copy stage), and with
    *allow_config* the user-owned YAML.
    """
    try:
        entries = list(output_path.iterdir())
    except OSError:
        return False
    for entry in entries:
        if allow_config and entry.name == "quickscale.yml":
            if entry.is_file() and not entry.is_symlink():
                continue
            return False
        if entry.name == ".quickscale" and entry.is_dir() and not entry.is_symlink():
            try:
                children = list(entry.iterdir())
            except OSError:
                return False
            if any(
                child.name != "state.lock"
                and not _remove_recovery.is_recovery_store(child)
                for child in children
            ):
                return False
            continue
        try:
            recognised = _files._stale_apply_entry(entry)
        except click.ClickException:
            # An entry that cannot be inspected is not publishable-empty; the
            # cleanup path that owns it reports the retained stage and cause.
            return False
        if recognised is not None:
            continue
        return False
    return True


def _require_created_target_identity(
    output_path: Path,
    created_identity: tuple[int, int] | None,
) -> None:
    """Refuse when the fresh target is no longer the directory apply created."""
    if created_identity is None:
        return
    try:
        same_directory = _files._directory_identity(output_path) == created_identity
    except OSError:
        same_directory = False
    if not same_directory:
        raise click.ClickException(
            "The apply target changed while apply prepared its publication: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _refuse_changed_fresh_target(
    output_path: Path,
    created_identity: tuple[int, int] | None,
) -> None:
    """Refuse publishing into a fresh target another owner has written to."""
    _require_created_target_identity(output_path, created_identity)
    if not _target_is_publishable_empty(output_path):
        raise click.ClickException(
            "The apply target changed while apply prepared its publication: "
            f"{output_path}. Re-run 'quickscale apply'."
        )


def _determine_output_path(config_path: Path, project_slug: str) -> Path:
    """Determine the output directory for a project.

    A symlink-free path selects the immediate parent when it is named the
    project slug, and ``cwd / slug`` otherwise, so an unrelated ancestor named
    like the project never captures the path.  A path with a symlink component
    walks its directory links in the order they were written; the nearest real
    directory named the project slug becomes the root, an ancestor alias above
    the project is followed, and a link inside the project never moves the root
    to an external same-slug directory.  ``..`` is applied to the components
    already walked; a ``..`` immediately after a symlink is ambiguous and
    refused before mutation.  The config link's own referent never selects the
    root.
    """
    absolute = config_path.absolute()
    parts = absolute.parts
    stack: list[str] = [parts[0]]
    for part in parts[1:-1]:
        if part == os.curdir:
            continue
        if part == os.pardir:
            if len(stack) <= 1:
                continue
            if Path(*stack).is_symlink():
                raise click.ClickException(
                    "The selected configuration path crosses a symlink before "
                    "'..'; pass a direct path. No project files were changed."
                )
            stack.pop()
            continue
        stack.append(part)

    normalized = Path(*stack)
    if not _path_has_symlink(normalized):
        if normalized.name == project_slug:
            return normalized.resolve()
        return Path.cwd() / project_slug

    candidate: Path | None = None
    current = Path(normalized.parts[0])
    for part in normalized.parts[1:]:
        component = current / part
        if component.is_symlink():
            if candidate is not None:
                return candidate
            try:
                current = component.resolve()
            except OSError, RuntimeError:
                return Path.cwd() / project_slug
            if current.name == project_slug and current.is_dir():
                candidate = current
            continue
        current = component
        if current.name == project_slug and current.is_dir():
            candidate = current
    if candidate is not None:
        return candidate
    return Path.cwd() / project_slug


def _path_has_symlink(path: Path) -> bool:
    """Return whether any component of *path* is a symlink."""
    current = Path(path.parts[0])
    for part in path.parts[1:]:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _display_config_summary(qs_config: QuickScaleConfig) -> None:
    """Display configuration summary."""
    click.echo("\n🚀 Applying configuration:")
    click.echo(f"   Project slug: {qs_config.project.slug}")
    click.echo(f"   Python package: {qs_config.project.package}")
    click.echo(f"   Theme: {qs_config.project.theme}")
    if qs_config.modules:
        click.echo(f"   Modules: {', '.join(qs_config.modules.keys())}")
    else:
        click.echo("   Modules: (none)")
    click.echo(
        f"   Docker: start={qs_config.docker.start}, build={qs_config.docker.build}"
    )


def _refuse_unresolved_module_prefixes(output_path: Path) -> None:
    """Refuse generation when Git module evidence cannot be proved."""
    tracked_names = _module_checkpoints.tracked_module_names(output_path)
    if tracked_names is None:
        raise click.ClickException(
            "The project's Git module census could not be read. Reconcile "
            "the repository before apply; --force does not replace this "
            "target."
        )
    unresolved_prefixes = [
        module_name
        for module_name in tracked_names
        if _module_checkpoints.classify_embed_checkpoint(
            output_path, module_name
        ).status
        is _module_checkpoints.EmbedCheckpointStatus.AMBIGUOUS
    ]
    if unresolved_prefixes:
        raise click.ClickException(
            "The project has module paths that cannot be proven from local "
            "checkpoint evidence: "
            + ", ".join(unresolved_prefixes)
            + ". Reconcile or remove them before apply; --force does not "
            "replace this target."
        )
