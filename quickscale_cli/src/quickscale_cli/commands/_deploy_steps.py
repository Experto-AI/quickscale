"""Pre-flight and Railway CLI setup steps for the deploy command.

Implementation detail of :mod:`quickscale_cli.commands.deployment_commands`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

import click


from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)

from quickscale_cli.commands._contract_vintage_support import (
    clear_poetry_lock_skipped,
)

import quickscale_cli.commands.interaction as _interaction
import quickscale_cli.utils._railway_project as _railway_project
import quickscale_cli.utils._railway_cli as _railway_cli


def _check_uncommitted_changes_step() -> None:
    """Check for uncommitted git changes."""
    has_changes, status_output = _railway_project.check_uncommitted_changes()
    if has_changes:
        click.secho("⚠️  Warning: You have uncommitted changes:", fg="yellow")
        click.echo(status_output)
        click.echo("💡 Consider committing your changes before deployment")
        _interaction.confirm_or_cancel(
            "Continue anyway?",
            default=True,
            cancelled_message="Deployment cancelled",
        )
    else:
        click.secho("✅ No uncommitted changes", fg="green")


def _verify_railway_files_step(
    app_service: str | None = None, retry_flags: str = ""
) -> None:
    """Refuse a legacy Railway config file and verify the Dockerfile exists."""
    is_valid, error_msg = _railway_project.verify_no_railway_config_file(
        app_service, retry_flags
    )
    if not is_valid:
        click.secho(f"❌ Error: {error_msg}", fg="red", err=True)
        click.echo(
            "💡 The service settings now come from the project contract through "
            "'quickscale deploy railway'; see docs/deployment/railway.md.",
            err=True,
        )
        sys.exit(1)
    click.secho("✅ No legacy Railway config file", fg="green")

    dockerfile_exists, error_msg = _railway_project.verify_dockerfile()
    if not dockerfile_exists:
        click.secho(f"❌ Error: {error_msg}", fg="red", err=True)
        click.echo("💡 Railway uses Dockerfile to build your application", err=True)
        sys.exit(1)
    click.secho("✅ Dockerfile found", fg="green")


def _verify_dependencies_step() -> None:
    """Verify required Railway dependencies are present."""
    deps_ok, missing_deps = _railway_project.verify_railway_dependencies()
    if not deps_ok:
        click.secho("⚠️  Warning: Missing required Railway dependencies:", fg="yellow")
        for dep in missing_deps:
            click.echo(f"   - {dep}")
        click.echo("💡 Add these to pyproject.toml dependencies:")
        click.echo('   gunicorn = "^21.0"')
        click.echo('   psycopg2-binary = "^2.9"')
        click.echo('   dj-database-url = "^2.1"')
        click.echo('   whitenoise = "^6.6"')
        _interaction.confirm_or_cancel(
            "Continue anyway?",
            default=False,
            cancelled_message="Deployment cancelled",
        )
    else:
        click.secho("✅ All required dependencies present", fg="green")


def _check_poetry_lock_step(
    verify: Callable[[], None] | None = None,
    *,
    pyproject_bytes: bytes | None = None,
    lock_bytes: bytes | None = None,
    admitted: bool = False,
    metadata_bytes: Mapping[str, bytes | None] | None = None,
) -> bytes | None:
    """Check poetry.lock consistency and offer to fix.

    With *admitted*, the check consumes a private copy of exactly the admitted
    *pyproject_bytes*, *lock_bytes* and *metadata_bytes* and treats ``None`` as
    admitted absence; an incomplete check (missing Poetry, timeout, a
    non-verdict exit) is reported separately and never offers a lock
    regeneration.  Returns the repaired lockfile's bytes
    when the operator approved a repair that rewrote it, so deploy can admit
    exactly that output into its settled snapshot.  Returns ``None`` when no
    repair ran.
    """
    repaired: bytes | None = None
    if admitted:
        is_consistent, lock_message = _railway_project.check_poetry_lock_consistency(
            pyproject_bytes,
            lock_bytes,
            admitted=True,
            metadata_bytes=metadata_bytes,
        )
    else:
        is_consistent, lock_message = _railway_project.check_poetry_lock_consistency()
    if not is_consistent:
        click.secho(f"⚠️  Warning: {lock_message}", fg="yellow")
        message = lock_message.lower()
        unverified = any(
            marker in message
            for marker in (
                "timed out",
                "unable to verify",
                "poetry not found",
                "did not complete",
            )
        )
        if unverified:
            raise click.ClickException(
                f"{lock_message}. Fix the Poetry environment and re-run the deployment."
            )
        elif "not found" not in message:
            click.echo(
                "💡 The lock file needs to be regenerated to match pyproject.toml"
            )
            if _interaction.confirm("Run 'poetry lock' to fix?", default=True):
                click.echo("🔄 Updating poetry.lock...")
                if verify is not None:
                    verify()
                success, fix_message = _railway_project.fix_poetry_lock()
                if success:
                    click.secho(f"✅ {fix_message}", fg="green")
                    try:
                        repaired = read_regular_bytes(Path.cwd() / "poetry.lock")
                    except ProjectInputError as error:
                        raise click.ClickException(
                            f"Unable to read the repaired poetry.lock: {error}"
                        ) from error
                    if repaired is None:
                        raise click.ClickException(
                            "The approved Poetry repair left no poetry.lock file."
                        )
                    clear_poetry_lock_skipped(Path.cwd())
                else:
                    click.secho(f"❌ Error: {fix_message}", fg="red", err=True)
                    click.echo("💡 Try running manually: poetry lock", err=True)
                    _interaction.confirm_or_cancel(
                        "Continue anyway?",
                        default=False,
                        cancelled_message="Deployment cancelled",
                    )
            else:
                click.echo("💡 Run 'poetry lock' before deploying")
                _interaction.confirm_or_cancel(
                    "Continue without fixing?",
                    default=False,
                    cancelled_message="Deployment cancelled",
                )
        else:
            click.echo("💡 Run 'poetry lock' to create poetry.lock file")
            _interaction.confirm_or_cancel(
                "Continue anyway?",
                default=False,
                cancelled_message="Deployment cancelled",
            )
    else:
        click.secho("✅ poetry.lock is consistent", fg="green")
    return repaired


def _ensure_railway_cli_step() -> None:
    """Ensure Railway CLI is installed and up to date."""
    if not _railway_cli.is_railway_cli_installed():
        click.secho("⚠️  Railway CLI is not installed", fg="yellow")

        if not _railway_cli.is_npm_installed():
            click.secho("❌ Error: npm is not installed", fg="red", err=True)
            click.echo("\n💡 Install Node.js and npm first:", err=True)
            click.echo("   https://nodejs.org/", err=True)
            click.echo(
                "\nThen run this command again to auto-install Railway CLI", err=True
            )
            sys.exit(1)

        click.echo("📦 Installing Railway CLI via npm...")
        click.echo("   This may take a minute...")
        if not _railway_cli.install_railway_cli():
            click.secho("❌ Error: Failed to install Railway CLI", fg="red", err=True)
            click.echo("\n💡 Try installing manually:", err=True)
            click.echo("   npm install -g @railway/cli", err=True)
            click.echo("📖 See: https://docs.railway.app/develop/cli", err=True)
            sys.exit(1)
        click.secho("✅ Railway CLI installed successfully", fg="green")
    else:
        click.secho("✅ Railway CLI is installed", fg="green")

    _check_and_upgrade_railway_cli()


def _check_and_upgrade_railway_cli() -> None:
    """Check Railway CLI version, upgrade if needed, and refuse an unsupported CLI.

    The deploy's settings step needs ``railway config`` IaC, so an unverifiable or
    older CLI is refused before any remote setup rather than continuing with a
    confirmation prompt.  The version is rechecked after an install or upgrade.
    """
    current_version = _railway_cli.get_railway_cli_version()
    if current_version:
        click.echo(f"   Current version: {current_version}")

    if _railway_cli.check_railway_cli_version():
        click.secho("✅ Railway CLI version is up to date", fg="green")
        return

    click.secho(
        f"⚠️  Railway CLI version {current_version or 'unknown'} is unsupported "
        f"(need {_railway_cli.MINIMUM_RAILWAY_CLI_VERSION}+)",
        fg="yellow",
    )
    click.echo("📦 Upgrading Railway CLI via npm...")
    click.echo("   This may take a minute...")
    if not _railway_cli.upgrade_railway_cli():
        raise click.ClickException(
            "Failed to upgrade the Railway CLI. Install @railway/cli "
            f"{_railway_cli.MINIMUM_RAILWAY_CLI_VERSION} or newer and re-run "
            "the deploy."
        )
    new_version = _railway_cli.get_railway_cli_version()
    if not _railway_cli.check_railway_cli_version():
        raise click.ClickException(
            f"Railway CLI {new_version or 'version'} is still below "
            f"{_railway_cli.MINIMUM_RAILWAY_CLI_VERSION}. Install a supported "
            "CLI and re-run the deploy."
        )
    click.secho(f"✅ Railway CLI upgraded to {new_version}", fg="green")


def _ensure_railway_auth_step(
    verify: Callable[[], None] | None = None,
) -> None:
    """Ensure Railway CLI is authenticated.

    *verify* runs immediately before the first remote ``whoami`` call and
    again before any browserless login dispatch.
    """
    if verify is not None:
        verify()
    if not _railway_cli.is_railway_authenticated():
        click.secho("⚠️  Not authenticated with Railway", fg="yellow")
        click.echo("\n🌐 Starting browserless authentication...")
        click.echo("   You will receive a URL and pairing code")
        click.echo("   Visit the URL in your browser and enter the code")
        click.echo("")

        if verify is not None:
            verify()
        if _railway_cli.login_railway_cli_browserless():
            click.secho("✅ Successfully authenticated with Railway", fg="green")
        else:
            click.secho("❌ Error: Authentication failed", fg="red", err=True)
            click.echo("\n💡 Try authenticating manually:", err=True)
            click.echo("   railway login                    (opens browser)", err=True)
            click.echo(
                "   railway login --browserless      (for headless/remote systems)",
                err=True,
            )
            sys.exit(1)
    else:
        click.secho("✅ Already authenticated with Railway", fg="green")


def _init_railway_project_step(verify: Callable[[], None] | None = None) -> None:
    """Initialize Railway project if needed.

    *verify* re-proves admission after the project-status read and before the
    interactive init dispatch.
    """
    try:
        project_initialized = _railway_cli.is_railway_project_initialized()
    except ValueError as exc:
        click.secho(f"❌ Error: {exc}", fg="red", err=True)
        sys.exit(1)

    if not project_initialized:
        click.echo("\n📦 Initializing Railway project...")
        click.echo("💡 You can create a new project or link to an existing one")
        if verify is not None:
            verify()

        try:
            result = _railway_cli.run_railway_command(
                ["init"], timeout=60, interactive=True
            )

            if result.returncode != 0:
                click.secho(
                    "❌ Error: Failed to initialize Railway project", fg="red", err=True
                )
                sys.exit(1)

            click.secho("✅ Railway project initialized", fg="green")
        except (FileNotFoundError, TimeoutError) as e:
            click.secho(f"❌ Error: {e}", fg="red", err=True)
            sys.exit(1)
    else:
        click.echo("✅ Railway project already initialized")


def _list_railway_services() -> list[dict[str, object]]:
    """Return services in the linked Railway environment.

    Uses ``railway service list --json``.  A bare ``railway service`` is the
    deprecated interactive link prompt: once a project has services it waits
    for a selection and only ends at the command timeout.
    """
    result = _railway_cli.run_railway_command(["service", "list", "--json"], timeout=30)
    if result.returncode != 0:
        raise RuntimeError(
            f"railway service list failed: {(result.stderr or result.stdout).strip()}"
        )
    services = json.loads(result.stdout)
    if not isinstance(services, list) or not all(
        isinstance(service, dict) for service in services
    ):
        raise RuntimeError("railway service list returned an invalid JSON payload")
    return services


def _list_railway_service_names() -> list[str]:
    """Return the service names in the linked Railway environment."""
    return [str(service.get("name", "")) for service in _list_railway_services()]


def _postgres_service_matches(services: list[dict[str, object]]) -> list[str]:
    """Return PostgreSQL service names, preferring declared service types."""
    typed_matches: list[str] = []
    name_matches: list[str] = []
    for service in services:
        name = str(service.get("name", "")).strip()
        if not name:
            continue
        service_type = next(
            (
                str(service[key]).strip().casefold()
                for key in ("type", "serviceType", "service_type")
                if service.get(key)
            ),
            "",
        )
        if "postgres" in service_type:
            typed_matches.append(name)
        elif not service_type and "postgres" in name.casefold():
            name_matches.append(name)
    return typed_matches or name_matches


def _setup_postgres_step(verify: Callable[[], None] | None = None) -> str:
    """Return the one unambiguous PostgreSQL service name.

    *verify* re-proves the deployment admission after the service-list read and
    immediately before the create call, so a lock or input loss during that
    read cannot be followed by a database write.
    """
    try:
        matches = _postgres_service_matches(_list_railway_services())
    except Exception as exc:
        raise click.ClickException(f"Unable to list Railway services: {exc}") from exc

    if not matches:
        click.echo("Adding PostgreSQL service...")
        if verify is not None:
            verify()
        result = _railway_cli.run_railway_command(
            ["add", "--database", "postgres"], timeout=30
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()
            raise click.ClickException(
                f"Unable to add a PostgreSQL service: {detail or 'unknown error'}"
            )
        try:
            matches = _postgres_service_matches(_list_railway_services())
        except Exception as exc:
            raise click.ClickException(
                f"Unable to confirm the PostgreSQL service: {exc}"
            ) from exc

    if len(matches) != 1:
        matched_names = ", ".join(matches) if matches else "none"
        raise click.ClickException(
            "Expected exactly one PostgreSQL service, "
            f"found {len(matches)} ({matched_names}). "
            "Create or remove Railway database services, then re-run the deploy."
        )

    click.echo(f"✅ PostgreSQL service found: {matches[0]}")
    return matches[0]


def _app_service_exists_step(app_service: str) -> bool:
    """Return whether the app service already exists, failing on unreadable state."""
    try:
        names = _list_railway_service_names()
    except Exception as exc:
        raise click.ClickException(f"Unable to list Railway services: {exc}") from exc
    exists = app_service.casefold() in (name.casefold() for name in names)
    if exists:
        click.echo(f"✅ Service '{app_service}' already exists")
    return exists


def _create_app_service_step(
    app_service: str, verify: Callable[[], None] | None = None
) -> None:
    """Create application service.

    *verify* runs after the existing-name read and before the create call.
    """
    try:
        names = _list_railway_service_names()

        if app_service.lower() in (name.lower() for name in names):
            click.echo(f"✅ Service '{app_service}' already exists")
        else:
            if verify is not None:
                verify()
            # Railway CLI 5.x prompts ("What do you need?", "Enter a variable")
            # whenever it sees a TTY, even with --service, and its TUI leaves the
            # terminal in raw mode on timeout. Run without a TTY so it never prompts.
            result = _railway_cli.run_railway_command(
                ["add", "--service", app_service], timeout=60, input_data=""
            )

            if result.returncode != 0:
                click.secho(
                    f"⚠️  Warning: Could not create service '{app_service}'", fg="yellow"
                )
                detail = (result.stderr or result.stdout or "").strip()
                if detail:
                    click.echo(f"   {detail}", err=True)
                click.echo("💡 Create manually: railway add --service", err=True)
            else:
                click.secho(f"✅ Service '{app_service}' created", fg="green")
    except click.ClickException:
        raise
    except Exception as e:
        click.secho(f"⚠️  Warning: Could not create app service: {e}", fg="yellow")


def _link_database_step(
    app_service: str,
    postgres_service: str,
    verify: Callable[[], None] | None = None,
    *,
    project_id: str | None = None,
    environment_id: str | None = None,
    service_id: str | None = None,
    retry_flags: str = "",
) -> bool:
    """Link DATABASE_URL from PostgreSQL to app service.

    When the proved link IDs are supplied, the manual recovery command is
    pinned to them so a shell carrying inherited Railway selectors cannot
    write the variable on another environment's same-named service.
    """
    try:
        if verify is not None:
            verify()
        link_success, link_message = _railway_project.link_database_to_service(
            app_service, postgres_service, verify=verify
        )
    except ValueError as exc:
        click.secho(f"❌ Error: {exc}", fg="red", err=True)
        sys.exit(1)

    if link_success:
        click.secho(f"✅ {link_message}", fg="green")
        return True
    else:
        click.secho(f"⚠️  Warning: {link_message}", fg="yellow")
        click.echo("💡 You may need to link DATABASE_URL manually:")
        if (
            project_id is not None
            and environment_id is not None
            and service_id is not None
        ):
            target = (
                f"--project {project_id} --environment {environment_id} "
                f"--service {service_id}"
            )
        else:
            target = f"--service {app_service}"
        click.echo(
            f"   railway variable set "
            f"'DATABASE_URL=${{{{{postgres_service}.DATABASE_URL}}}}' "
            f"{target} --skip-deploys"
        )
        click.echo("   Use single quotes to prevent shell expansion errors")
        click.echo(
            f"   Then re-run: quickscale deploy railway --project-name {app_service}"
            f"{retry_flags}"
        )
        return False


def _generate_domain_step(
    app_service: str,
    verify: Callable[[], None] | None = None,
    target_selector: str | None = None,
) -> str | None:
    """Generate public domain and return the domain name.

    *target_selector* names the proved project/environment/service for
    the manual follow-up guidance (the caller proved those IDs before
    this step); without it the guidance selects the app service by name,
    never a bare command that could act on a differently linked default
    service.
    """
    try:
        if verify is not None:
            verify()
        domain_url = _railway_project.generate_railway_domain(app_service)
    except ValueError as exc:
        click.secho(f"❌ Error: {exc}", fg="red", err=True)
        sys.exit(1)

    if domain_url:
        click.secho(f"✅ Domain generated: {domain_url}", fg="green")
        return domain_url.replace("https://", "").replace("http://", "")
    else:
        # No confirmed URL is not proof no domain exists (generation may
        # have timed out after creating one): check the proved service
        # first, and bind every follow-up write to that same target.
        selector = target_selector or f"--service {app_service}"
        click.secho("⚠️  Warning: Could not auto-generate domain", fg="yellow")
        click.echo(f"💡 Check the proved service first: railway domain list {selector}")
        click.echo(
            f"💡 Only if no domain is listed, generate manually: "
            f"railway domain {selector}"
        )
        click.echo(
            "💡 Only then set ALLOWED_HOSTS on the same target: "
            f"printf '%s' '<your-domain>' | railway variable set "
            f"ALLOWED_HOSTS --stdin {selector} --skip-deploys"
        )
        return None
