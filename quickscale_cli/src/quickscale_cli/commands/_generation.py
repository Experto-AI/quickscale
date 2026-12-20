"""Fresh-generation and output-directory handling for apply.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define them.
A fresh target is published only after destination admission under the lock.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import click


from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)

from quickscale_cli.commands._generation_render import (
    _generate_project as _generate_project,
)

# AF6 Phase 2 — core step bodies

import quickscale_cli.commands._apply_intent as _apply_intent
import quickscale_cli.commands._context_wiring as _context_wiring
import quickscale_cli.commands._apply_lock as _apply_lock
import quickscale_cli.commands._config as _config
import quickscale_cli.commands._config_write as _config_write
import quickscale_cli.commands._generation_empty as _generation_empty
import quickscale_cli.commands._generation_files as _files
from quickscale_cli.commands._generation_files import (
    _verify_publication_lock as _verify_publication_lock,
)
from quickscale_cli.commands._generation_swap import (
    _backup_swap_target,
    _install_swap_items,
    _verify_swap_backup,
)
from quickscale_cli.commands._generation_target import (
    _ITERATE_SCRATCH_MARKER as _ITERATE_SCRATCH_MARKER,
    _check_output_directory as _check_output_directory,
    _determine_output_path as _determine_output_path,
    _display_config_summary as _display_config_summary,
    _generation_staging_parent as _generation_staging_parent,
    _refuse_unresolved_module_prefixes as _refuse_unresolved_module_prefixes,
    _refuse_changed_fresh_target as _refuse_changed_fresh_target,
    _require_created_target_identity as _require_created_target_identity,
    _resolve_existing_project_root as _resolve_existing_project_root,
    _target_is_publishable_empty as _target_is_publishable_empty,
)
from quickscale_cli.commands.apply_support import (
    _verify_resolved_root_after_lock as _verify_resolved_root_after_lock,
)
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.commands._operation_admission as _operation_admission
import quickscale_cli.commands._state as _state
import quickscale_cli.utils.module_checkpoints as _module_checkpoints


def _generate_with_selection(
    config: QuickScaleConfig,
    output_path: Path,
    selected_modules: list[str] | None,
) -> bool:
    """Generate with an explicit selection, preserving the default call shape."""
    if selected_modules is None:
        return _generate_project(config, output_path)
    return _generate_project(config, output_path, selected_modules=selected_modules)


def _generate_new_project(
    qs_config: QuickScaleConfig,
    output_path: Path,
    force: bool,
    *,
    apply_lock: Any | None = None,
    require_empty: bool = False,
    preserve_config: Path | None = None,
    admit: Callable[[], None] | None = None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
    on_lock: Callable[[Any], None] | None = None,
    selected_modules: list[str] | None = None,
) -> Any | None:
    """Generate a new project and return any lock acquired for publication.

    *apply_lock* is the caller's held lock for an existing target;
    *preserve_config* is the desired configuration the operator selected;
    *admit* runs under the destination's shared project lock before the target
    is published; *post_generation_check* runs under that lock after generation
    proves its prerequisites and before any backup or staged move;
    *pre_publish_check* validates the desired snapshot immediately before a
    staged move.  *selected_modules* is the effective module selection for this
    generation (``None`` uses the desired configuration).  *on_lock* receives a
    newly acquired lock as soon as it is held, before any publication return
    boundary, so an outer cancellation handler owns it even if the return value
    never arrives.  The returned lock is held; the caller releases it.
    """
    # A pre-created empty destination is admitted and populated under the
    # lock, and preserved if rendering is cancelled.  Nothing is removed here;
    # publication refuses a symlink or non-directory target explicitly.
    return _publish_staged_project(
        qs_config,
        output_path,
        force,
        apply_lock=apply_lock,
        require_empty=require_empty,
        preserve_config=preserve_config,
        admit=admit,
        post_generation_check=post_generation_check,
        pre_publish_check=pre_publish_check,
        on_lock=on_lock,
        selected_modules=selected_modules,
    )


def _publish_staged_project(
    qs_config: QuickScaleConfig,
    output_path: Path,
    force: bool,
    *,
    apply_lock: Any | None,
    require_empty: bool = False,
    preserve_config: Path | None = None,
    admit: Callable[[], None] | None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None,
    pre_publish_check: Callable[[], None] | None,
    on_lock: Callable[[Any], None] | None = None,
    selected_modules: list[str] | None = None,
) -> Any | None:
    """Admit the actual destination under the lock before publication."""
    if pre_publish_check is not None:
        pre_publish_check()
    if output_path.is_symlink():
        raise click.ClickException(
            f"The apply target is a symbolic link: {output_path}"
        )
    if output_path.exists() and not output_path.is_dir():
        raise click.ClickException(
            f"The apply target is not a directory: {output_path}"
        )
    if output_path.exists():
        project_identity = _files._directory_identity(output_path)
        if apply_lock is not None:
            # The caller admitted this target under the same held lock before
            # handing it over; cleanup runs only after that proof.
            _verify_publication_lock(apply_lock, output_path)
            _files._require_atomic_publication(output_path)
            _files._remove_stale_apply_staging(
                output_path,
                verify=lambda: _verify_publication_lock(apply_lock, output_path),
                expected_identity=project_identity,
            )
            _publish_existing_project(
                qs_config,
                output_path,
                force,
                apply_lock=apply_lock,
                require_empty=require_empty,
                preserve_config=preserve_config,
                post_generation_check=post_generation_check,
                pre_publish_check=pre_publish_check,
                selected_modules=selected_modules,
            )
            return None

        owned_lock = _apply_lock._advisory_lock.AdvisoryLock(
            output_path, operation="apply"
        )
        try:
            lock = _apply_lock._acquire_apply_lock(output_path, owned_lock)
        except BaseException:
            owned_lock.release()
            raise
        try:
            if on_lock is not None:
                on_lock(lock)
            _verify_publication_lock(lock, output_path)
            if admit is not None:
                # Admission proves no sibling record and refreshes the
                # snapshot before any destructive cleanup.
                admit()
            _files._require_atomic_publication(output_path)
            _files._remove_stale_apply_staging(
                output_path,
                verify=lambda: _verify_publication_lock(lock, output_path),
                expected_identity=project_identity,
            )
            _publish_existing_project(
                qs_config,
                output_path,
                force,
                apply_lock=lock,
                require_empty=require_empty,
                preserve_config=preserve_config,
                post_generation_check=post_generation_check,
                pre_publish_check=pre_publish_check,
                selected_modules=selected_modules,
            )
        except BaseException:
            lock.release()
            raise
        return lock
    return _publish_new_target(
        qs_config,
        output_path,
        admit=admit,
        post_generation_check=post_generation_check,
        pre_publish_check=pre_publish_check,
        on_lock=on_lock,
        selected_modules=selected_modules,
    )


def _publish_existing_project(
    qs_config: QuickScaleConfig,
    output_path: Path,
    force: bool,
    *,
    apply_lock: Any | None,
    require_empty: bool = False,
    preserve_config: Path | None = None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
    selected_modules: list[str] | None = None,
) -> None:
    """Publish into an existing target while its lock is held.

    *preserve_config* is the desired configuration the operator selected, so a
    force swap keeps that source (and its chain), not only a file named
    ``quickscale.yml``.
    """
    target_is_empty = _target_is_publishable_empty(output_path)
    if require_empty and not target_is_empty:
        raise click.ClickException(
            "The apply target changed while apply waited for the project "
            f"lock: {output_path}. Re-run 'quickscale apply'."
        )
    selected_config = (
        preserve_config
        if preserve_config is not None
        else output_path / "quickscale.yml"
    )
    if target_is_empty and apply_lock is not None:
        _generation_empty._publish_generated_into_empty_target(
            qs_config,
            output_path,
            apply_lock=apply_lock,
            generate=(
                _generate_project
                if selected_modules is None
                else partial(_generate_project, selected_modules=selected_modules)
            ),
            post_generation_check=post_generation_check,
            pre_publish_check=pre_publish_check,
        )
    elif require_empty:
        raise click.ClickException(
            "The apply target changed while apply waited for the project "
            f"lock: {output_path}. Re-run 'quickscale apply'."
        )
    elif selected_config.exists():
        _generate_with_existing_config(
            qs_config,
            output_path,
            selected_config,
            force,
            apply_lock=apply_lock,
            post_generation_check=post_generation_check,
            pre_publish_check=pre_publish_check,
            selected_modules=selected_modules,
        )
    elif force:
        _swap_generated_project(
            qs_config,
            output_path,
            preserve_config=selected_config if selected_config.exists() else None,
            apply_lock=apply_lock,
            post_generation_check=post_generation_check,
            pre_publish_check=pre_publish_check,
            selected_modules=selected_modules,
        )
    else:
        if apply_lock is not None:
            _verify_publication_lock(apply_lock, output_path)
        if not _generate_with_selection(qs_config, output_path, selected_modules):
            raise click.Abort()


def _publish_new_target(
    qs_config: QuickScaleConfig,
    output_path: Path,
    *,
    admit: Callable[[], None] | None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
    on_lock: Callable[[Any], None] | None = None,
    selected_modules: list[str] | None = None,
) -> Any:
    """Stage a new target, validate, then publish it under its own lock."""
    import tempfile

    temp_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    temp_project = temp_dir / qs_config.project.slug
    lock = None
    created_identity: tuple[int, int] | None = None
    try:
        try:
            staged = _generate_with_selection(qs_config, temp_project, selected_modules)
        except BaseException:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise
        if not staged:
            shutil.rmtree(temp_dir)
            raise click.Abort()
        if pre_publish_check is not None:
            try:
                pre_publish_check()
            except BaseException:
                shutil.rmtree(temp_dir, ignore_errors=True)
                raise
        try:
            output_path.mkdir(parents=True, exist_ok=False)
        except FileExistsError as error:
            raise click.ClickException(
                "The apply target appeared while apply was generating. "
                "Re-run 'quickscale apply'."
            ) from error
        created_identity = _files._directory_identity(output_path)
        owned_lock = _apply_lock._advisory_lock.AdvisoryLock(
            output_path, operation="apply"
        )
        try:
            lock = _apply_lock._acquire_apply_lock(output_path, owned_lock)
        except BaseException:
            # A contender may have acquired and released first, leaving only
            # an empty .quickscale; release any acquisition whose return value
            # never arrived before removing the created empty target.
            owned_lock.release()
            _files._remove_empty_apply_owned_target(output_path, created_identity)
            raise

        def _verify() -> None:
            _verify_publication_lock(lock, output_path)

        try:
            if on_lock is not None:
                on_lock(lock)
            _verify()
            _require_created_target_identity(output_path, created_identity)
            if admit is not None:
                admit()
            _files._require_atomic_publication(output_path)
            _files._remove_stale_apply_staging(
                output_path,
                verify=_verify,
                expected_identity=created_identity,
            )
            _refuse_changed_fresh_target(output_path, created_identity)
            if post_generation_check is not None:
                post_generation_check()
            if pre_publish_check is not None:
                # Re-check immediately before the staged move; admission may
                # have taken time while the desired YAML changed.
                pre_publish_check()
            _verify()
            _refuse_changed_fresh_target(output_path, created_identity)
            _files._move_staged_project_items(
                temp_project,
                output_path,
                frozenset(),
                verify=_verify,
            )
        except BaseException:
            lock.release()
            lock = None
            # Never delete a non-empty or replaced destination: another
            # operation may have written to it between mkdir and admission.
            _files._remove_empty_apply_owned_target(output_path, created_identity)
            raise
        return lock
    finally:
        try:
            shutil.rmtree(temp_dir, ignore_errors=True)
        except BaseException:
            if lock is not None:
                lock.release()
            _files._remove_empty_apply_owned_target(output_path, created_identity)
            raise


def _prepare_apply_project(
    ctx: Any,
    force: bool,
    *,
    apply_lock: Any | None = None,
    require_empty: bool = False,
    no_modules: bool = False,
) -> bool:
    """Generate and initialize a new apply target, or report an existing one.

    *apply_lock* is the caller's held lock for an existing target.  For a new
    target, generation runs beside the destination and the published target
    holds the shared lock; the context stores that lock so the step runner
    adopts the same acquisition.  *no_modules* publishes a fresh project
    generated for the empty effective module set, so a desired-only module never
    reaches the scaffold while it stays pending.
    """
    if (
        require_empty
        and ctx.output_path.exists()
        and not _target_is_publishable_empty(ctx.output_path)
    ):
        raise click.ClickException(
            "The apply target changed while apply waited for the project "
            f"lock: {ctx.output_path}. Re-run 'quickscale apply'."
        )
    if ctx.existing_state is not None:
        click.echo("⏭️  Skipping project generation (project already exists)")
        return False

    # A first provision that stopped before its post-embed snapshot left an
    # intent-bearing ledger and verified completed module prefixes.  Its
    # generation already ran; skipping it here keeps the retry from replacing
    # the target the recovery belongs to.
    first_provision_retry = _module_checkpoints.first_provision_retry_verification(ctx)
    output_path = getattr(ctx, "output_path", None)
    if (
        first_provision_retry is not None
        and isinstance(output_path, Path)
        and output_path.is_dir()
        and any(output_path.iterdir())
    ):
        click.echo(
            "⏭️  Skipping project generation (resuming the interrupted first provision)"
        )
        return False

    # A tracked module prefix that is missing from the worktree, or any other
    # prefix that cannot be proven from local checkpoint evidence, refuses
    # before a forced generation can replace it.  The directory-only check
    # below cannot see an interrupted cleanup that removed the whole prefix.
    output_path = getattr(ctx, "output_path", None)
    if isinstance(output_path, Path) and output_path.is_dir():
        _refuse_unresolved_module_prefixes(output_path)

    # Replacement is not proof of the applied set.  A target that carries
    # embedded module directories without recoverable state refuses before a
    # forced publication can move that evidence; a target without module
    # evidence keeps its force replacement path.
    unrecorded_modules = _context_wiring._unrecorded_embedded_modules(
        ctx.output_path, []
    )
    if unrecorded_modules:
        raise click.ClickException(
            "The project has embedded module directories ("
            + ", ".join(unrecorded_modules)
            + ") but no recoverable applied state. Restore .quickscale/state.yml "
            "or remove those module directories before apply; --force does not "
            "replace this target."
        )

    def _admit() -> None:
        # Re-prove the prepared root under the destination lock before
        # admission reads, cleanup or the staged publication move: beside
        # state restored while apply waited must refuse here, not publish
        # the now-unintended child first.
        _verify_resolved_root_after_lock(ctx)
        _operation_admission.enforce_project_admission(
            ctx.output_path, operation="apply"
        )
        _state._refresh_regeneration_snapshot(ctx)
        _apply_intent.enforce_pending_recovery_before_regeneration(ctx)
        if getattr(ctx, "existing_state", None) is not None:
            raise click.ClickException(
                "The target became an existing project while apply waited for "
                "the lock. Re-run 'quickscale apply'."
            )

    def _normalize() -> _config_write._WrittenDesiredConfig | None:
        # Generation proved its prerequisites, so the confirmed fresh target
        # normalizes under the destination lock and before any staged move.
        # A pre-generation refusal and a declined prompt leave the source bytes
        # untouched, and no amend is needed to keep the pre-embed Git guard's
        # tree clean.  The root proof composes here and in _pre_publish so
        # every publication path re-proves beside-config resolution after
        # rendering and before normalization or the first live mutation.
        _verify_resolved_root_after_lock(ctx, record_proof=True)
        return _config._normalize_confirmed_fresh_context(ctx)

    def _pre_publish() -> None:
        _verify_resolved_root_after_lock(ctx)
        _config._verify_desired_config_unchanged(ctx)

    def _register_late_lock(lock: Any) -> None:
        # The outer step runner already owns the destination lock through the
        # context, so a cancellation at the publication return cannot strand it.
        ctx.late_apply_lock = lock

    late_lock = _generate_new_project(
        ctx.qs_config,
        ctx.output_path,
        force,
        apply_lock=apply_lock,
        require_empty=require_empty,
        preserve_config=getattr(ctx, "config_path", None),
        admit=_admit,
        post_generation_check=_normalize,
        pre_publish_check=_pre_publish,
        on_lock=_register_late_lock,
        selected_modules=[] if no_modules and ctx.qs_config.modules else None,
    )
    ctx.late_apply_lock = late_lock
    publication_lock = late_lock if late_lock is not None else apply_lock
    try:
        if publication_lock is not None:
            # Bind the Git handoff to the destination this run admitted.
            _verify_publication_lock(publication_lock, ctx.output_path)
        _git_ops._init_git_with_config(ctx.output_path)
    except BaseException:
        if late_lock is not None:
            late_lock.release()
            ctx.late_apply_lock = None
        raise
    return True


def _generate_with_existing_config(
    qs_config: QuickScaleConfig,
    output_path: Path,
    quickscale_yml_path: Path,
    force: bool,
    *,
    apply_lock: Any | None = None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
    selected_modules: list[str] | None = None,
) -> None:
    """Generate a project when the selected configuration already exists.

    The selected source is the one the operator passed, so a custom filename
    is preserved exactly like ``quickscale.yml``.
    """
    import tempfile

    if force:
        _swap_generated_project(
            qs_config,
            output_path,
            preserve_config=quickscale_yml_path,
            apply_lock=apply_lock,
            post_generation_check=post_generation_check,
            pre_publish_check=pre_publish_check,
            selected_modules=selected_modules,
        )
        return

    preserved_names = _files._preserved_config_paths(output_path, quickscale_yml_path)
    temp_dir = Path(tempfile.mkdtemp(dir=str(_generation_staging_parent(output_path))))
    temp_project = temp_dir / qs_config.project.slug

    try:
        staged = _generate_with_selection(qs_config, temp_project, selected_modules)
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    if not staged:
        shutil.rmtree(temp_dir)
        raise click.Abort()

    def _verify() -> None:
        if apply_lock is not None:
            _verify_publication_lock(apply_lock, output_path)

    try:
        _verify()
        if post_generation_check is not None:
            post_generation_check()
        if pre_publish_check is not None:
            pre_publish_check()
        _files._move_staged_project_items(
            temp_project,
            output_path,
            preserved_names,
            verify=_verify,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    click.secho(f"✅ Project generated: {output_path}", fg="green")


def _swap_verify(
    apply_lock: Any | None,
    output_path: Path,
) -> Callable[[], None]:
    """Return the publication-lock proof every swap phase re-runs."""

    def verify() -> None:
        if apply_lock is not None:
            _verify_publication_lock(apply_lock, output_path)

    return verify


def _stage_swap_generation(
    qs_config: QuickScaleConfig,
    output_path: Path,
    selected_modules: list[str] | None,
) -> tuple[Path, Path]:
    """Generate the replacement beside the target and return its staging paths."""
    import tempfile

    temp_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    temp_project = temp_dir / qs_config.project.slug
    try:
        staged = _generate_with_selection(qs_config, temp_project, selected_modules)
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    if not staged:
        shutil.rmtree(temp_dir)
        raise click.Abort()
    return temp_dir, temp_project


def _admit_swap_publication(
    output_path: Path,
    temp_dir: Path,
    *,
    verify: Callable[[], None],
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None,
    admitted_entries: tuple[tuple[str, int, int], ...],
    preserve_config: Path | None,
) -> tuple[tuple[str, int, int], ...]:
    """Run the admitted publication checks and return the updated snapshot."""
    try:
        verify()
        written_config: _config_write._WrittenDesiredConfig | None = None
        if post_generation_check is not None:
            written_config = post_generation_check()
        admitted_entries = _files._admit_replaced_config_entry(
            output_path,
            admitted_entries,
            preserve_config,
            written_config.text if written_config is not None else None,
            written_config.identity if written_config is not None else None,
        )
        _files._verify_target_entry_snapshot(output_path, admitted_entries)
    except BaseException:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise
    return admitted_entries


def _swap_generated_project(
    qs_config: QuickScaleConfig,
    output_path: Path,
    *,
    preserve_config: Path | None,
    apply_lock: Any | None = None,
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
    selected_modules: list[str] | None = None,
) -> None:
    """Stage a fresh generation, then swap it in with a recovery-checked rollback.

    Every publication is an exclusive rename or link; the held lock keeps its path.
    The config owner's own atomic replacement of the preserved YAML is admitted
    into the entry snapshot; any other change still refuses.
    """
    import tempfile

    _files._require_atomic_publication(output_path)
    preserved_names = _files._preserved_config_paths(output_path, preserve_config)
    config_name = (
        preserve_config.name
        if preserve_config is not None
        and preserve_config.name == "quickscale.yml"
        and preserve_config.name in preserved_names
        else None
    )
    admitted_entries = _files._target_entry_snapshot(output_path)

    temp_dir, temp_project = _stage_swap_generation(
        qs_config,
        output_path,
        selected_modules,
    )
    _files._refuse_scaffold_collision(
        temp_project,
        temp_dir,
        preserved_names,
        config_name,
    )

    verify = _swap_verify(apply_lock, output_path)
    admitted_entries = _admit_swap_publication(
        output_path,
        temp_dir,
        verify=verify,
        post_generation_check=post_generation_check,
        admitted_entries=admitted_entries,
        preserve_config=preserve_config,
    )

    # Bind the backup name to the admitted root's device/inode: if the swap
    # is interrupted after the backup moves the only identity record, a
    # retry recognizing this exact sibling stays at this root instead of
    # falling back to a fresh child.
    _root_dev, _root_ino = _files._directory_identity(output_path)
    backup_dir = Path(
        tempfile.mkdtemp(
            prefix=f".qs-swap-{_root_dev:x}-{_root_ino:x}-",
            dir=str(output_path.parent),
        )
    )
    _backup_swap_target(
        output_path,
        backup_dir,
        temp_dir,
        preserved_names,
        verify=verify,
    )
    _verify_swap_backup(
        output_path,
        backup_dir,
        temp_dir,
        admitted_entries,
        preserved_names,
        verify=verify,
        pre_publish_check=pre_publish_check,
    )
    _install_swap_items(
        output_path,
        temp_project,
        temp_dir,
        backup_dir,
        admitted_entries,
        preserved_names,
        verify=verify,
        pre_publish_check=pre_publish_check,
    )

    shutil.rmtree(temp_dir, ignore_errors=True)
    click.echo(f"ℹ️ Recovery copy kept at {backup_dir}.", err=True)

    click.secho(f"✅ Project generated: {output_path}", fg="green")
