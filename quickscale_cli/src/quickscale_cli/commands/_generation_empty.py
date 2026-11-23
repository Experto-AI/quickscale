"""Publication into an admitted empty apply target.

Implementation detail of :mod:`quickscale_cli.commands._generation`; this
helper renders beside the target and rechecks that the destination stayed
empty before moving the staged project in.
"""

from __future__ import annotations

import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import click

import quickscale_cli.commands._config_write as _config_write
import quickscale_cli.commands._generation_files as _files
from quickscale_cli.commands._generation_target import _target_is_publishable_empty
from quickscale_core.schema.config_schema import QuickScaleConfig


def _publish_generated_into_empty_target(
    qs_config: QuickScaleConfig,
    output_path: Path,
    *,
    apply_lock: Any,
    generate: Callable[[QuickScaleConfig, Path], bool],
    post_generation_check: Callable[[], _config_write._WrittenDesiredConfig | None]
    | None = None,
    pre_publish_check: Callable[[], None] | None = None,
) -> None:
    """Render beside an admitted empty target, then move the project in."""
    temp_dir = Path(tempfile.mkdtemp(dir=str(output_path.parent)))
    temp_project = temp_dir / qs_config.project.slug

    def _verify() -> None:
        _files._verify_publication_lock(apply_lock, output_path)

    try:
        staged = generate(qs_config, temp_project)
        if not staged:
            raise click.Abort()
        _verify()
        if post_generation_check is not None:
            post_generation_check()
        if pre_publish_check is not None:
            pre_publish_check()
        _verify()
        if not _target_is_publishable_empty(output_path):
            raise click.ClickException(
                "The apply target changed while apply prepared its "
                f"publication: {output_path}. Re-run 'quickscale apply'."
            )
        _files._move_staged_project_items(
            temp_project,
            output_path,
            frozenset(),
            verify=_verify,
        )
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    click.secho(f"✅ Project generated: {output_path}", fg="green")
