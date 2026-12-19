"""Output-target admission checks for apply generation.

Implementation detail of :mod:`quickscale_cli.commands._generation`; these
helpers decide whether an existing destination is apply's own bookkeeping or
belongs to another writer.
"""

from __future__ import annotations

import os
import stat
from collections.abc import Mapping
from pathlib import Path

import click
import yaml

from quickscale_core.apply import LedgerError
from quickscale_core.utils.regular_file import ProjectInputError, read_regular_bytes

import quickscale_cli.commands._apply_lock as _apply_lock
import quickscale_cli.commands._generation_files as _files
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._remove_recovery as _remove_recovery
import quickscale_cli.commands._state as _state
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


_EXISTING_PROJECT_STATE_FILES = (
    "state.yml",
    "update-journal.yml",
    "apply-recovery.yml",
)


def _has_existing_project_identity(root: Path) -> bool:
    """Return whether durable project state sits beside a selected config.

    Evidence that cannot be inspected (for example an untraversable
    ``.quickscale`` directory) refuses with its path instead of reading as
    absent and falling back to standalone creation.  When no record is
    found, the state directory binding itself is inspected: a symbolic
    link (reachable or dangling) or a non-directory at ``.quickscale`` is
    an invalid binding, while a genuinely absent state directory simply
    records no identity.  Records found through a linked directory still
    count as identity here; apply refuses the linked state directory at
    its selected root downstream.
    """
    if _has_own_identity_records(root):
        return True
    state_dir = root / ".quickscale"
    try:
        binding = os.lstat(state_dir)
    except FileNotFoundError, NotADirectoryError:
        binding = None
    except OSError as error:
        raise click.ClickException(
            f"Existing project state directory at {state_dir} could not be "
            f"inspected: {error.strerror or error}. Fix its permissions "
            "and re-run; no project files were changed."
        ) from error
    if binding is not None and stat.S_ISLNK(binding.st_mode):
        raise click.ClickException(
            "The existing project state directory is a symbolic link: "
            f"{state_dir}. Fix or remove it and re-run; "
            "no project files were changed."
        )
    if binding is not None and not stat.S_ISDIR(binding.st_mode):
        raise click.ClickException(
            f"Existing project state path at {state_dir} is not a "
            "directory. Fix or remove it and re-run; "
            "no project files were changed."
        )
    return _bound_backup_with_records(root) is not None


def _has_own_identity_records(root: Path) -> bool:
    """Return whether this root itself holds a durable identity record."""
    for name in _EXISTING_PROJECT_STATE_FILES:
        candidate = root / ".quickscale" / name
        try:
            os.lstat(candidate)
        except FileNotFoundError, NotADirectoryError:
            continue
        except OSError as error:
            raise click.ClickException(
                f"Existing project state at {candidate} could not be "
                f"inspected: {error.strerror or error}. Fix its permissions "
                "and re-run; no project files were changed."
            ) from error
        return True
    return False


def _bound_backup_with_records(root: Path) -> Path | None:
    """Return this root's inode-bound swap backup holding records, if any.

    A force-swap interrupted after its backup moved the only identity
    record leaves that record in a sibling backup named for this root's
    device/inode.  The retained backup is restart-visible evidence that
    this directory was the admitted root, so a retry stays here instead
    of falling back to a fresh child; backups bound to other roots do
    not count.  An unlistable parent refuses with the manual step.
    """
    try:
        root_info = os.stat(root)
    except OSError:
        return None
    prefix = f".qs-swap-{root_info.st_dev:x}-{root_info.st_ino:x}-"
    try:
        os.listdir(root.parent)
    except PermissionError as error:
        raise click.ClickException(
            f"Existing project state beside {root} could not be verified: "
            f"{root.parent} cannot be listed, so an interrupted apply "
            f"backup ({prefix}*) cannot be ruled out. Manually inspect "
            f"{root.parent} for a {prefix}* sibling and restore its "
            ".quickscale records, or fix the directory permissions, then "
            "re-run; no project files were changed."
        ) from error
    except OSError:
        return None
    try:
        siblings = list(root.parent.glob(prefix + "*"))
    except OSError:
        return None
    for sibling in siblings:
        backup_state = sibling / ".quickscale"
        if any(
            os.path.lexists(backup_state / name)
            for name in _EXISTING_PROJECT_STATE_FILES
        ):
            return sibling
    return None


def _stranded_swap_backup(root: Path) -> Path | None:
    """Return the bound backup stranding this root's only identity, if any.

    A retained backup after a completed swap is ordinary history once the
    root holds its own records or its published scaffold again; stranded
    only while the root still has neither.
    """
    if (root / "manage.py").exists() or _has_own_identity_records(root):
        return None
    return _bound_backup_with_records(root)


def _recorded_project_slug(root: Path) -> tuple[str, str] | None:
    """Return the effective recorded slug and its source file for a root.

    Authoritative ``state.yml`` wins; when it records no slug, a legacy
    apply-recovery ledger's embedded snapshot supplies the identity apply
    itself would materialize, so a fallback target is never admitted under
    a conflicting legacy project.  An unreadable legacy record records no
    slug here; the authoritative loaders refuse it loudly downstream.
    """
    slug = _state_file_slug(root)
    if slug is not None:
        return slug, "state.yml"
    try:
        legacy_state = _state._load_legacy_ledger_state(root)
    except LedgerError, OSError, UnicodeError:
        return None
    if legacy_state is None:
        return None
    return legacy_state.project.slug, "apply-recovery.yml"


def _state_file_slug(root: Path) -> str | None:
    """Return the slug recorded in a root's authoritative state, if readable.

    The state file is read through the nonblocking regular-file primitive:
    a FIFO, device or link at ``state.yml`` refuses instead of blocking or
    being followed, and a missing file simply records no slug.
    """
    state_path = root / ".quickscale" / "state.yml"
    try:
        raw_bytes = read_regular_bytes(state_path)
    except ProjectInputError as error:
        raise click.ClickException(
            f"Existing project state at {state_path} cannot be read as a "
            f"regular file: {error}. Fix or restore it and re-run; "
            "no project files were changed."
        ) from error
    if raw_bytes is None:
        return None
    try:
        raw = yaml.safe_load(raw_bytes.decode("utf-8"))
    except UnicodeDecodeError, yaml.YAMLError:
        return None
    if not isinstance(raw, Mapping):
        return None
    project = raw.get("project")
    if not isinstance(project, Mapping):
        return None
    slug = project.get("slug")
    return slug if isinstance(slug, str) and slug else None


def _refuse_conflicting_project_identity(root: Path, project_slug: str) -> None:
    """Refuse when recorded state belongs to a different project slug."""
    recorded = _recorded_project_slug(root)
    if recorded is None:
        return
    recorded_slug, source_name = recorded
    if recorded_slug == project_slug:
        return
    raise click.ClickException(
        f"The selected configuration names project '{project_slug}', but the "
        f"existing project at {root} records project '{recorded_slug}' in "
        f".quickscale/{source_name}. Refusing a conflicting project identity "
        "before any write; reconcile the configuration with that project "
        "or select the configuration that belongs to it. "
        "No project files were changed."
    )


def _same_path(left: Path, right: Path) -> bool:
    """Return whether two paths name the same directory."""
    try:
        return left.resolve() == right.resolve()
    except OSError, RuntimeError:
        return left == right


def _refuse_ambiguous_project_roots(
    root: Path, project_slug: str, cwd: Path | None = None
) -> None:
    """Refuse when a second existing project claims the standalone child."""
    if not _has_existing_project_identity(root):
        return
    standalone = (cwd or Path.cwd()) / project_slug
    if _same_path(standalone, root) or not _has_existing_project_identity(standalone):
        return
    raise click.ClickException(
        f"Ambiguous project roots for project '{project_slug}': existing "
        f"project state is beside the selected configuration at {root} and "
        f"at the standalone child path {standalone}. Refusing to guess "
        "before any write; run the command for the project the selected "
        "configuration belongs to. No project files were changed."
    )


def _existing_root_from_walk(
    beside_dir: Path,
    candidate: Path | None,
    project_slug: str | None,
    *,
    stopped_at_alias: bool = False,
    cwd: Path | None = None,
) -> Path | None:
    """Select the existing-project root a config-parent walk found, if any.

    Durable state beside the selected file outranks a slug-named ancestor
    reached through an alias: a candidate basename alone never displaces
    beside-config evidence, and two different existing projects refuse as
    ambiguous instead of guessing.  A walk stopped at an internal alias
    never treats its partial directory as beside-config evidence; the
    legacy slug candidate keeps that boundary.
    """
    if stopped_at_alias:
        root = candidate
        if root is None:
            return None
        if project_slug:
            _refuse_conflicting_project_identity(root, project_slug)
            _refuse_ambiguous_project_roots(root, project_slug, cwd)
        return root
    beside_has_identity = _has_existing_project_identity(beside_dir)
    candidate_has_identity = candidate is not None and _has_existing_project_identity(
        candidate
    )
    if (
        candidate is not None
        and beside_has_identity
        and candidate_has_identity
        and not _same_path(beside_dir, candidate)
    ):
        raise click.ClickException(
            "Ambiguous project roots: existing project state is beside the "
            f"selected configuration at {beside_dir} and at the "
            f"alias-selected directory {candidate}. Refusing to guess "
            "before any write; pass a direct configuration path for the "
            "project being changed. No project files were changed."
        )
    if candidate is not None and beside_has_identity and not candidate_has_identity:
        root = beside_dir if not _same_path(beside_dir, candidate) else candidate
    elif candidate is not None:
        root = candidate
    elif beside_has_identity:
        root = beside_dir
    else:
        return None
    if project_slug:
        _refuse_conflicting_project_identity(root, project_slug)
        _refuse_ambiguous_project_roots(root, project_slug, cwd)
    return root


def _walk_config_parent(
    config_path: Path,
    project_slug: str | None,
) -> tuple[Path, Path | None, bool, bool]:
    """Walk a selected config's parent components in written order.

    Returns ``(beside_dir, slug_candidate, unresolvable, stopped_at_alias)``:
    *beside_dir* is the directory holding the configuration after walking,
    *slug_candidate* is the nearest real directory named the project slug
    under the legacy symlink rules, *unresolvable* marks a link that could
    not be resolved, and *stopped_at_alias* marks a walk frozen at an
    internal link after a candidate was found (its beside directory is a
    partial walk, not beside-config evidence).  A ``..`` immediately after
    a symlink is ambiguous and refused before mutation.  The config link's
    own referent never selects the root.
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
        resolved = normalized.resolve()
        candidate = resolved if normalized.name == project_slug else None
        return resolved, candidate, False, False

    candidate = None
    stopped_at_alias = False
    current = Path(normalized.parts[0])
    for part in normalized.parts[1:]:
        component = current / part
        if component.is_symlink():
            if candidate is not None:
                stopped_at_alias = True
                break
            try:
                current = component.resolve()
            except OSError, RuntimeError:
                return current, None, True, False
            if (
                project_slug is not None
                and current.name == project_slug
                and current.is_dir()
            ):
                candidate = current
            continue
        current = component
        if (
            project_slug is not None
            and current.name == project_slug
            and current.is_dir()
        ):
            candidate = current
    return current, candidate, False, stopped_at_alias


def _resolve_existing_project_root(
    config_path: Path,
    project_slug: str | None = None,
    *,
    cwd: Path | None = None,
) -> Path | None:
    """Resolve the existing project root beside a selected configuration.

    Plan, status and apply share this selection: a slug-named directory, or
    a configuration directory holding durable project state (applied
    ``state.yml``, a pending update journal or an apply-recovery ledger) is
    the root, before and after a migration folder swap.  Returns ``None``
    when no existing project sits beside the configuration, leaving explicit
    standalone creation to the caller.  With *project_slug* a conflicting
    recorded slug, or a second existing project at the standalone child
    path, refuses before any write; slug-less callers select the root only.
    """
    beside_dir, candidate, unresolvable, stopped_at_alias = _walk_config_parent(
        config_path, project_slug
    )
    if unresolvable:
        return None
    return _existing_root_from_walk(
        beside_dir,
        candidate,
        project_slug,
        stopped_at_alias=stopped_at_alias,
        cwd=cwd,
    )


def _determine_output_path(
    config_path: Path, project_slug: str, *, cwd: Path | None = None
) -> Path:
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

    An existing project beside the selected configuration wins over the
    standalone child: durable state in the configuration's directory makes
    that directory the root even when its name is not the slug (for example
    a version-suffixed migration recipient), so the parent keeps owning the
    lock and journal and no unintended child is created.  A configuration
    with no beside-config project keeps explicit standalone creation at
    ``cwd / slug``.
    """
    beside_dir, candidate, unresolvable, stopped_at_alias = _walk_config_parent(
        config_path, project_slug
    )
    if not unresolvable:
        existing = _existing_root_from_walk(
            beside_dir,
            candidate,
            project_slug,
            stopped_at_alias=stopped_at_alias,
            cwd=cwd,
        )
        if existing is not None:
            stranded = _stranded_swap_backup(existing)
            if stranded is not None:
                raise click.ClickException(
                    "An interrupted apply backup at "
                    f"{stranded} holds this project's only recovery "
                    f"records beside {existing}. Restore its .quickscale "
                    f"records into {existing}/.quickscale (or remove the "
                    "backup after reconciling manually) and re-run "
                    "'quickscale apply'; refusing to publish over the "
                    "stranded root. No project files were changed."
                )
            return existing
    return _standalone_fallback(project_slug, cwd)


def _standalone_fallback(project_slug: str, cwd: Path | None = None) -> Path:
    """Return the explicit standalone child path, validating its identity.

    A vacant child stays standalone creation and a child recording the
    requested slug stays a matching retry; a child recording another
    project refuses instead of admitting that project under this
    configuration.
    """
    standalone = (cwd or Path.cwd()) / project_slug
    if _has_existing_project_identity(standalone):
        _refuse_conflicting_project_identity(standalone, project_slug)
    return standalone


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
