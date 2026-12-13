"""Apply dependency-setup flag helpers."""

from __future__ import annotations

from collections.abc import Callable

from quickscale_cli.commands._types import ApplyContext

import quickscale_cli.commands._finalize as _finalize
import quickscale_core.apply as _apply


def _dependency_setup_flags(ctx: ApplyContext, *, no_docker: bool) -> tuple[bool, bool]:
    """Return the destructive-phase docker/migration flags for steps 10-13."""
    should_auto_start_docker = not no_docker and ctx.qs_config.docker.start
    should_run_local_migrations = (ctx.existing_state is not None) and (
        not ctx.qs_config.docker.start or no_docker
    )
    return should_auto_start_docker, should_run_local_migrations


def _run_mutable_config_step(
    ctx: ApplyContext,
    *,
    should_run: Callable[[str], bool],
    checkpoint_step: Callable[..., None],
) -> None:
    """Run step 11: apply the mutable project configuration."""
    if should_run("apply mutable config"):
        _finalize._exec_step_apply_mutable_config(ctx)
        checkpoint_step(_apply.step_by_id("apply mutable config"))
