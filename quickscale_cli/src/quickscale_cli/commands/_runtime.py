"""Docker, migration, Poetry, env-example, and gitignore step adapters.

Implementation detail of :mod:`quickscale_cli.commands.apply_command`;
collaborators are resolved through the sibling modules that define
them (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

import click


from quickscale_core.runtime.privilege import (
    NON_DB_COMMAND_ENV_VAR,
    privileged_command_environment,
)
from quickscale_core.schema.config_schema import (
    QuickScaleConfig,
)

# AF6 Phase 2 — core step bodies
from quickscale_cli.commands._types import (
    ApplyContext,
    _UNSAFE_GITIGNORE_GLOB_CHARACTERS,
    _UNSAFE_GITIGNORE_LEADING_CHARACTERS,
)

import quickscale_cli.commands._types as _types
import quickscale_core.apply.steps.types as _types_2
import quickscale_core.apply.steps as _steps
import quickscale_cli.utils.docker_utils as _docker_utils
import quickscale_cli.utils._dependency_io as _dependency_io
import quickscale_cli.commands._git_ops as _git_ops
import quickscale_cli.commands.interaction as _interaction
import quickscale_core.contracts.resolvers as _resolvers
import quickscale_cli.utils._dependency_sync_ops as _dependency_sync_ops
import quickscale_core.manifest.loader_errors as _loader_errors
import quickscale_core.utils.poetry_env as _poetry_env
import quickscale_cli.commands.apply_support as _apply_support


def _run_poetry_install(project_path: Path) -> bool:
    """Run poetry install in project"""
    return _git_ops._run_command(
        ["poetry", "install"],
        project_path,
        "Installing dependencies (poetry install)",
        env=_poetry_env.build_isolated_poetry_env(),
    )[0]


def _run_poetry_lock(project_path: Path) -> bool:
    """Refresh the generated project's Poetry lockfile."""
    return _git_ops._run_command(
        ["poetry", "lock"],
        project_path,
        "Refreshing dependencies (poetry lock)",
        env=_poetry_env.build_isolated_poetry_env(),
    )[0]


def _run_migrations(project_path: Path) -> bool:
    """Run the native schema bootstrap under the sanctioned privileged role.

    Migrations and the cache-table bootstrap each select the shared one-shot
    privileged mode, so schema work uses the superuser role while the caller
    keeps its restricted serving credential.  Django's ``createcachetable``
    creates a table only for a database-backed cache.
    """
    base_environment = _poetry_env.build_isolated_poetry_env()
    base_environment.pop(NON_DB_COMMAND_ENV_VAR, None)
    for command, label in (
        ("migrate", "Running migrations"),
        ("createcachetable", "Creating the database cache table"),
    ):
        child_environment = dict(base_environment)
        child_environment.update(privileged_command_environment(command))
        if not _git_ops._run_command(
            ["poetry", "run", "python", "manage.py", command],
            project_path,
            label,
            env=child_environment,
        )[0]:
            return False
    return True


def _carry_census_environment(
    child_environment: dict[str, str],
    compose_environment: Mapping[str, str],
) -> None:
    """Copy the census's Compose values into a nested CLI environment.

    The nested CLI keeps its own import path and other prepared values; only
    the values that resolve the effective Compose model come from the census.
    """
    for key in (
        _docker_utils.IMAGE_REFERENCE_ENV_VAR,
        _docker_utils.IMAGE_DIGEST_ENV_VAR,
        _docker_utils.RESOURCE_PREFIX_ENV_VAR,
    ):
        value = compose_environment.get(key)
        if value is not None:
            child_environment[key] = value


def _mark_generated_prefix(child_environment: dict[str, str]) -> None:
    """Mark a checkout-derived resource prefix for the child's own lookup.

    The prefix still reaches Compose interpolation, while a generated marker
    tells the nested command not to treat it as an operator constraint.  Both
    the census and the no-census startup paths set the same marker.
    """
    if (
        os.environ.get(_docker_utils.GENERATED_RESOURCE_PREFIX_ENV_VAR) == "1"
        or os.environ.get(_docker_utils.RESOURCE_PREFIX_ENV_VAR) is None
    ):
        child_environment[_docker_utils.GENERATED_RESOURCE_PREFIX_ENV_VAR] = "1"
    else:
        child_environment.pop(
            _docker_utils.GENERATED_RESOURCE_PREFIX_ENV_VAR,
            None,
        )


def _pin_census_digest(
    child_environment: dict[str, str],
    fingerprint: str | None,
) -> None:
    """Hand the census digest to a child CLI without changing its interpolation.

    ``COMPOSE_PROJECT_NAME`` is deliberately not injected: Compose's own frozen
    configuration names the project, and pinning the variable could change any
    dotenv value that interpolates it.
    """
    child_environment.pop(_docker_utils.COMPOSE_CONFIG_DIGEST_ENV_VAR, None)
    if fingerprint is not None:
        child_environment[_docker_utils.COMPOSE_CONFIG_DIGEST_ENV_VAR] = fingerprint


def _run_migrations_in_docker_impl(
    project_path: Path,
    *,
    compose_fingerprint: str | None = None,
    compose_environment: Mapping[str, str] | None = None,
) -> bool:
    """Original implementation used as callback for core step body.

    When the volume census resolved a model, migrations may run only while
    that exact model still resolves.  The child CLI receives the census
    digest and the checked interpolation values, resolves the model again,
    and validates the digest before it addresses a container.
    """
    if compose_fingerprint is not None:
        current_identity = _docker_utils.resolve_compose_identity(
            project_path,
            environment=compose_environment,
        )
        if (
            current_identity is None
            or current_identity.config_digest != compose_fingerprint
        ):
            click.secho(
                "❌ Error: Compose inputs changed after the volume check.",
                fg="red",
                err=True,
            )
            click.echo(
                "💡 Re-run 'quickscale apply' so the volume census and the "
                "migration use the same Compose model.",
                err=True,
            )
            return False
    child_environment = _apply_support._build_quickscale_env()
    if compose_environment is not None:
        _carry_census_environment(child_environment, compose_environment)
    _mark_generated_prefix(child_environment)
    _pin_census_digest(child_environment, compose_fingerprint)
    return _git_ops._run_command(
        [sys.executable, "-m", "quickscale_cli.main", "manage", "migrate"],
        project_path,
        "Running migrations (Docker)",
        env=child_environment,
    )[0]


def _run_migrations_in_docker(
    project_path: Path,
    *,
    compose_fingerprint: str | None = None,
    compose_environment: Mapping[str, str] | None = None,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2).

    Used for Docker migration path exclusively.
    """

    def _run_in_docker(path: Path) -> bool:
        return _run_migrations_in_docker_impl(
            path,
            compose_fingerprint=compose_fingerprint,
            compose_environment=compose_environment,
        )

    step_ctx = _types_2.StepContext(output_path=project_path)
    outcome = _steps.step_run_migrations(
        step_ctx,
        should_auto_start_docker=True,
        docker_started=True,
        run_migrations_in_docker_fn=_run_in_docker,
        should_run_local_migrations=False,
    )
    return outcome.success


def _run_local_migrations(project_path: Path) -> bool:
    """Run local database migrations (existing-project or ``--no-docker`` path).

    AF5 Phase 4: This helper is called from step 13 to execute local
    migrations that were previously handled in step 10.  Delegates to
    the core step body through the same migration step function used
    for Docker migrations.
    """
    step_ctx = _types_2.StepContext(output_path=project_path)
    outcome = _steps.step_run_migrations(
        step_ctx,
        should_auto_start_docker=False,
        docker_started=False,
        run_migrations_in_docker_fn=_run_migrations_in_docker_impl,
        should_run_local_migrations=True,
        run_local_migrations_fn=_run_migrations,
    )
    return outcome.success


def _should_check_stale_volumes(ctx: ApplyContext) -> bool:
    """Return whether this apply is provisioning a project's database anew.

    ``had_existing_state`` is True only when an authoritative
    ``.quickscale/state.yml`` was loaded, so it stays False for a resumed
    apply — which carries a recovery ledger in ``existing_state`` but is
    still a first-time provision, and is exactly the case that must not
    silently adopt an unrelated project's volumes.
    """
    return not ctx.had_existing_state


@dataclass(frozen=True, slots=True)
class StaleVolumePreflight:
    """Result of the pre-start volume census.

    The census and the child share one checked model: the fingerprint crosses
    the child boundary, the child re-resolves and validates it, and the frozen
    launch pins the resolved project name with its flag.
    """

    safe: bool
    identity: _docker_utils.ComposeIdentity | None = None
    fingerprint: str | None = None
    environment: Mapping[str, str] | None = None


def _preflight_stale_docker_volumes(
    project_path: Path,
    *,
    non_interactive: bool = False,
) -> StaleVolumePreflight:
    """Handle leftover Compose volumes before a new project starts Docker.

    Compose names volumes after its effective project name, so a freshly
    generated project whose resolved namespace matches an earlier project
    reuses that project's volumes.  The stale database still carries its
    migration history, and Django then aborts with
    ``InconsistentMigrationHistory`` — an error that says nothing about the
    real cause.  Detect it first and let the operator remove the leftovers;
    non-interactive mode takes the prompt's declared default, which removes
    them.

    Returns:
        A result whose ``safe`` flag is True when it is safe to continue and
        False when the operator declined, the census failed, or the model
        cannot be resolved.
    """
    try:
        environment = _docker_utils.build_backend_compose_environment(project_path)
    except (_docker_utils.BackendImageIdentityError, ValueError) as error:
        click.secho(
            f"❌ Error: Could not build this project's Docker identity: {error}",
            fg="red",
            err=True,
        )
        return StaleVolumePreflight(False)

    identity = _docker_utils.resolve_compose_identity(
        project_path,
        environment=environment,
    )
    if identity is None:
        if _docker_utils.compose_project_present(project_path):
            click.secho(
                "❌ Error: Could not resolve this project's effective Compose "
                "configuration.",
                fg="red",
                err=True,
            )
            click.echo(
                "💡 Run 'docker compose config' in the project directory, fix "
                "the reported error, then re-run 'quickscale apply'.  Docker "
                "startup is refused until the volume namespace can be checked.",
                err=True,
            )
            return StaleVolumePreflight(False)
        return StaleVolumePreflight(True)

    fingerprint = identity.config_digest
    stale_volumes = _docker_utils.find_stale_project_volumes(
        project_path,
        identity=identity,
    )
    if stale_volumes is None:
        click.secho(
            "❌ Error: Could not inspect this project's Docker volumes.",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Make sure Docker is running, then re-run 'quickscale apply'. "
            "Docker startup is refused until the volume namespace can be "
            "checked.",
            err=True,
        )
        return StaleVolumePreflight(False)
    if not stale_volumes:
        return StaleVolumePreflight(True, identity, fingerprint, environment)

    click.echo("")
    click.secho(
        "⚠️  Leftover Docker volumes found for this Compose project",
        fg="yellow",
        bold=True,
    )
    for _logical_key, physical_name in stale_volumes:
        click.echo(f"  • {physical_name}")
    click.echo(
        "\nThis project was just generated, so these volumes predate its "
        "first\nstart.  Compose names volumes after the project namespace "
        "(the directory\nname by default), so an earlier project with the "
        "same namespace left\nthem behind.  Starting on top of that old "
        "database makes migrations fail\nwith 'InconsistentMigrationHistory'."
    )

    if _types._AF5_DESTRUCTIVE_CONFIRM_BYPASS:
        return StaleVolumePreflight(True, identity, fingerprint, environment)

    click.echo("")
    if not _interaction.confirm(
        "Remove these volumes and start from a clean database?",
        default=True,
        non_interactive=non_interactive,
    ):
        click.secho(
            "\n❌ Keeping the existing volumes. Docker startup would fail on "
            "the stale database.",
            fg="yellow",
        )
        click.echo(
            "💡 Keep Docker available and run 'quickscale down --volumes'; it\n"
            "   removes only volumes whose Compose project, logical key and\n"
            "   physical name are proven, then re-run 'quickscale apply'."
        )
        return StaleVolumePreflight(False)

    current_identity = _docker_utils.resolve_compose_identity(
        project_path,
        environment=environment,
    )
    if current_identity is None or current_identity.config_digest != fingerprint:
        click.secho(
            "❌ Error: Compose inputs changed while the volume prompt was open.",
            fg="red",
            err=True,
        )
        click.echo(
            "💡 Re-run 'quickscale apply' so removal and startup use the same "
            "Compose model.",
            err=True,
        )
        return StaleVolumePreflight(False)

    # Containers left over from the earlier project keep its volumes
    # attached; release them first so removal can succeed.  Both steps use
    # the identity and environment resolved above.
    _docker_utils.compose_down(
        project_path,
        identity=identity,
        environment=environment,
    )

    removed, failed = _docker_utils.remove_volumes(
        identity.project_name,
        stale_volumes,
    )
    for volume in removed:
        click.secho(f"✅ Removed volume: {volume}", fg="green")
    if failed:
        click.secho(
            "❌ Could not remove: " + ", ".join(failed),
            fg="red",
            err=True,
        )
        click.echo(
            "💡 A volume still in use, or one no longer labelled for this "
            "Compose\n   project, cannot be removed.  Release its containers "
            "first:\n   quickscale down  # or: docker compose down",
            err=True,
        )
        return StaleVolumePreflight(False)
    return StaleVolumePreflight(True, identity, fingerprint, environment)


def _start_docker_impl(
    project_path: Path,
    build: bool = True,
    verbose: bool = False,
    *,
    compose_fingerprint: str | None = None,
    compose_environment: Mapping[str, str] | None = None,
) -> bool:
    """Original implementation used as callback for core step body."""
    cmd = [sys.executable, "-m", "quickscale_cli.main", "up"]
    if build:
        cmd.append("--build")
    try:
        child_environment = _apply_support._build_quickscale_env()
        if compose_environment is not None:
            _carry_census_environment(child_environment, compose_environment)
        else:
            child_environment = _docker_utils.build_backend_compose_environment(
                project_path,
                base_environment=child_environment,
            )
        _mark_generated_prefix(child_environment)
    except (_docker_utils.BackendImageIdentityError, ValueError) as error:
        click.secho(
            f"❌ Error: Could not build this project's Docker identity: {error}",
            fg="red",
            err=True,
        )
        return False
    if compose_fingerprint is not None:
        current_identity = _docker_utils.resolve_compose_identity(
            project_path,
            environment=child_environment,
        )
        if (
            current_identity is None
            or current_identity.config_digest != compose_fingerprint
        ):
            click.secho(
                "❌ Error: Compose inputs changed after the volume check.",
                fg="red",
                err=True,
            )
            click.echo(
                "💡 Re-run 'quickscale apply' so the stale volumes and the "
                "started stack are checked against the same Compose model.",
                err=True,
            )
            return False
    _pin_census_digest(child_environment, compose_fingerprint)
    if verbose:
        click.echo("⏳ Starting Docker services (showing build output)...")
        click.echo("=" * 50)
        try:
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                cmd,
                cwd=project_path,
                text=True,
                check=False,
                env=child_environment,
            )
            click.echo("=" * 50)
            if result.returncode == 0:
                click.secho("✅ Starting Docker services", fg="green")
                return True
            else:
                click.secho("❌ Starting Docker services failed", fg="red")
                return False
        except FileNotFoundError:
            click.secho(f"❌ Command not found: {cmd[0]}", fg="red", err=True)
            return False
        except Exception as e:
            click.secho(f"❌ Unexpected error: {e}", fg="red", err=True)
            return False
    else:
        success, _ = _git_ops._run_command(
            cmd,
            project_path,
            "Starting Docker services",
            capture=False,
            env=child_environment,
        )
        return success


def _start_docker(
    project_path: Path,
    build: bool = True,
    verbose: bool = False,
    *,
    compose_fingerprint: str | None = None,
    compose_environment: Mapping[str, str] | None = None,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=project_path, verbose_docker=verbose)
    outcome = _steps.step_start_docker(
        step_ctx,
        should_auto_start_docker=True,
        start_docker_fn=lambda p, _: _start_docker_impl(
            p,
            build=build,
            verbose=verbose,
            compose_fingerprint=compose_fingerprint,
            compose_environment=compose_environment,
        ),
    )
    return outcome.success


def _sync_env_example_blocks_impl(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Shared ``.env.example`` sync used by every env-example station.

    One declaration-driven renderer owns the managed blocks for every
    configured credential-bearing module, so notifications, analytics,
    billing, storage, and backups all project from the same declared option
    set.  The sync is idempotent, which is what lets the three legacy
    stations below invoke it: any apply resume point among them lands a
    complete contract.
    """
    result = _steps.sync_env_example_blocks(output_path, qs_config)
    if not result.success:
        click.secho(
            "⚠️  Failed to update .env.example with the configured module "
            f"env vars: {result.detail}",
            fg="yellow",
        )
        return False
    if result.changed:
        click.secho("✅ Updated .env.example with module env vars", fg="green")
    return True


def _sync_notifications_env_example(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=output_path, qs_config=qs_config)
    outcome = _steps.step_notifications_env_sync(
        step_ctx,
        sync_notifications_fn=_sync_env_example_blocks_impl,
    )
    return outcome.success


def _sync_analytics_env_example(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=output_path, qs_config=qs_config)
    outcome = _steps.step_analytics_env_sync(
        step_ctx,
        sync_analytics_fn=_sync_env_example_blocks_impl,
    )
    return outcome.success


def _sync_billing_env_example(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=output_path, qs_config=qs_config)
    outcome = _steps.step_billing_env_sync(
        step_ctx,
        sync_billing_fn=_sync_env_example_blocks_impl,
    )
    return outcome.success


def _safe_backups_relative_path(local_directory: str) -> str | None:
    """Return the slash-normalized relative path before ``./`` stripping."""
    if any(
        ord(character) < 32 or ord(character) == 127 for character in local_directory
    ):
        return None

    raw_candidate = local_directory.strip()
    windows_path = PureWindowsPath(raw_candidate)
    if windows_path.drive or windows_path.is_absolute():
        return None

    candidate = raw_candidate.replace("\\", "/")
    if not candidate or candidate in {".", "./", "/"}:
        return None
    if candidate.startswith("/") or candidate.startswith("~"):
        return None
    return candidate


def _normalized_backups_path(local_directory: str) -> str | None:
    """Return a normalized repo-relative path, or None when it is unsafe."""
    candidate = _safe_backups_relative_path(local_directory)
    if candidate is None:
        return None

    normalized = candidate
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized or normalized.startswith("/"):
        return None
    return normalized


def _normalize_backups_gitignore_entry(local_directory: str) -> str | None:
    """Return a safe repo-relative ignore entry for backup artifacts."""
    normalized = _normalized_backups_path(local_directory)
    if normalized is None:
        return None

    path = PurePosixPath(normalized)
    if not path.parts or any(part == ".." for part in path.parts):
        return None

    resolved = path.as_posix()
    if resolved.startswith(tuple(_UNSAFE_GITIGNORE_LEADING_CHARACTERS)):
        return None
    if any(character in _UNSAFE_GITIGNORE_GLOB_CHARACTERS for character in resolved):
        return None
    if resolved in {".", ".quickscale"}:
        return None
    return resolved if resolved.endswith("/") else f"{resolved}/"


def _ensure_backups_gitignore_rules(
    project_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""

    def _impl(path: Path, config: QuickScaleConfig) -> bool:
        backups_config = config.modules.get("backups")
        if backups_config is None:
            return True
        options = _resolvers.resolve_manifest_module_options(
            "backups", backups_config.options or {}
        )
        local_directory = options["local_directory"]
        entry = _normalize_backups_gitignore_entry(str(local_directory))
        if entry is None:
            click.secho(
                "⚠️  Skipping automatic backups .gitignore update because "
                "`modules.backups.local_directory` is not a safe repo-relative path.",
                fg="yellow",
            )
            return True
        gitignore_path = path / ".gitignore"
        try:
            existing = gitignore_path.read_text() if gitignore_path.exists() else ""
        except OSError as error:
            click.secho(
                f"❌ Failed to read .gitignore for backups hardening: {error}",
                fg="red",
                err=True,
            )
            return False
        existing_entries = {
            line.strip() for line in existing.splitlines() if line.strip()
        }
        if entry in existing_entries:
            return True
        new_content = existing
        if new_content and not new_content.endswith("\n"):
            new_content += "\n"
        if "# QuickScale private backup artifacts" not in new_content:
            new_content += "\n# QuickScale private backup artifacts\n"
        new_content += f"{entry}\n"
        try:
            gitignore_path.write_text(new_content)
        except OSError as error:
            click.secho(
                f"❌ Failed to update .gitignore for backups hardening: {error}",
                fg="red",
                err=True,
            )
            return False
        click.secho(f"✅ Added backups ignore rule to .gitignore: {entry}", fg="green")
        return True

    step_ctx = _types_2.StepContext(output_path=project_path, qs_config=qs_config)
    outcome = _steps.step_backups_gitignore(step_ctx, ensure_backups_ignore_fn=_impl)
    return outcome.success


def _run_post_generation_steps_impl(
    output_path: Path,
) -> bool:
    """Original implementation used as callback for core step body.

    AF5 Phase 4: No longer runs migrations.  Local migrations are deferred
    to step 13 (the late confirmable phase) together with Docker migrations,
    Railway deploy, and other destructive/remote operations.
    """
    if not _run_poetry_lock(output_path):
        return False
    if not _run_poetry_install(output_path):
        return False
    return True


def _run_post_generation_steps(output_path: Path) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2).

    AF5 Phase 4: No longer passes ``run_migrations``.  Local migrations
    are deferred to step 13.
    """
    step_ctx = _types_2.StepContext(output_path=output_path)
    outcome = _steps.step_post_generation_setup(
        step_ctx,
        run_post_gen_steps_fn=_run_post_generation_steps_impl,
    )
    return outcome.success


def _sync_project_module_dependencies_for_apply_impl(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Original implementation used as callback for core step body."""
    try:
        if _dependency_sync_ops.sync_project_core_dependency(output_path):
            click.echo("  • Pinned quickscale-core to the local wheelhouse")
        if _dependency_sync_ops.sync_project_ui_dependency(output_path):
            click.echo("  • Pinned quickscale-ui to the local wheelhouse")
    except _dependency_io.DependencySyncError as error:
        click.secho(f"❌ Lockstep dependency sync failed: {error}", fg="red", err=True)
        return False
    if not qs_config.modules:
        return True
    click.echo("\n⏳ Syncing module dependency entries...")
    try:
        sync_result = _dependency_sync_ops.sync_project_module_dependencies(
            output_path,
            {
                module_name: module_config.options or {}
                for module_name, module_config in qs_config.modules.items()
            },
        )
    except (_dependency_io.DependencySyncError, _loader_errors.ManifestError) as error:
        click.secho(f"❌ Module dependency sync failed: {error}", fg="red", err=True)
        return False
    if sync_result.added_package_dependencies:
        click.echo(
            "  • Added package dependencies: "
            + ", ".join(sync_result.added_package_dependencies)
        )
    if sync_result.added_path_dependencies:
        click.echo(
            "  • Added module path dependencies: "
            + ", ".join(sync_result.added_path_dependencies)
        )
    if not sync_result.changed:
        click.echo("  • Module dependency entries already in sync")
    click.secho("✅ Module dependency entries synced", fg="green")
    return True


def _sync_project_module_dependencies_for_apply(
    output_path: Path,
    qs_config: QuickScaleConfig,
) -> bool:
    """Thin wrapper delegating to core step body (AF6 Phase 2)."""
    step_ctx = _types_2.StepContext(output_path=output_path, qs_config=qs_config)
    outcome = _steps.step_sync_dependencies(
        step_ctx,
        sync_project_deps_fn=_sync_project_module_dependencies_for_apply_impl,
    )
    return outcome.success
