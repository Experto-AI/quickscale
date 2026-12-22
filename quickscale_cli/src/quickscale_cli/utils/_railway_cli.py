"""Railway CLI installation, authentication, and command execution.

Implementation detail of :mod:`quickscale_cli.utils.railway_utils`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Any


#: The first Railway CLI release verified to ship ``railway config
#: plan``/``apply`` with Python IaC evaluation, which the deploy's service
#: settings step uses.  An older or unverifiable CLI is refused before any
#: remote setup, so a deploy never skips the settings step silently.
MINIMUM_RAILWAY_CLI_VERSION = "5.78.0"

#: Selectors the Railway CLI reads from the environment.  Every Railway child
#: runs without them so a deploy is bound to the link it proved, never to an
#: inherited project, environment or service selector.
RAILWAY_SELECTOR_ENV_VARS = (
    "RAILWAY_PROJECT_ID",
    "RAILWAY_ENVIRONMENT_ID",
    "RAILWAY_SERVICE_ID",
)

_VERSION_PATTERN = re.compile(r"(?<!\d)(\d+\.\d+\.\d+)(?![\w.])")


def _railway_child_env() -> dict[str, str]:
    """Return the process environment without inherited Railway selectors."""
    environment = os.environ.copy()
    for name in RAILWAY_SELECTOR_ENV_VARS:
        environment.pop(name, None)
    return environment


def _parse_version_output(output: str) -> str | None:
    """Extract ``X.Y.Z`` from the CLI's ``railway X.Y.Z`` version line."""
    match = _VERSION_PATTERN.search(output)
    return match.group(1) if match else None


def is_npm_installed() -> bool:
    """Check if npm is installed."""
    try:
        subprocess.run(
            ["npm", "--version"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            check=True,
            timeout=5,
        )
        return True
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def get_railway_cli_version() -> str | None:
    """
    Get the current Railway CLI version string.

    Returns
    -------
        Version string (e.g., "4.0.0") or None if not installed or error

    """
    try:
        result = subprocess.run(
            ["railway", "--version"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            check=True,
            timeout=5,
            env=_railway_child_env(),
        )
        return _parse_version_output(result.stdout)
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return None


def install_railway_cli() -> bool:
    """
    Install Railway CLI via npm.

    Returns
    -------
        True if installation successful, False otherwise

    """
    try:
        result = subprocess.run(
            ["npm", "install", "-g", "@railway/cli"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=180,  # npm install can take a while
        )
        return result.returncode == 0
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def upgrade_railway_cli() -> bool:
    """
    Upgrade Railway CLI to the latest version via npm.

    Returns
    -------
        True if upgrade successful, False otherwise

    """
    try:
        result = subprocess.run(
            ["npm", "update", "-g", "@railway/cli"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=180,  # npm update can take a while
        )
        return result.returncode == 0
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def login_railway_cli_browserless() -> bool:
    """
    Login to Railway using browserless mode.

    This will prompt the user to visit a URL and enter a pairing code.

    Returns
    -------
        True if login successful, False otherwise

    """
    try:
        # Run interactively so user can see the authentication URL and instructions
        result = subprocess.run(
            ["railway", "login", "--browserless"],  # noqa: S607 - PATH-resolved executable by design
            timeout=300,  # Give user 5 minutes to complete auth
            env=_railway_child_env(),
        )
        return result.returncode == 0
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def is_railway_cli_installed() -> bool:
    """Check if Railway CLI is installed."""
    try:
        subprocess.run(
            ["railway", "--version"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            check=True,
            timeout=5,
            env=_railway_child_env(),
        )
        return True
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


def check_railway_cli_version(
    minimum: str = MINIMUM_RAILWAY_CLI_VERSION,
) -> bool:
    """Check if Railway CLI meets the minimum version requirement.

    The CLI prints ``railway X.Y.Z``; a version that cannot be parsed is
    treated as unsupported so the deploy fails closed before remote setup.
    """
    current_version = get_railway_cli_version()
    if not current_version:
        return False
    return _compare_versions(current_version, minimum) >= 0


def _compare_versions(version1: str, version2: str) -> int:
    """Compare two semantic version strings."""
    v1_parts = [int(x) for x in version1.split(".")]
    v2_parts = [int(x) for x in version2.split(".")]

    for v1, v2 in zip(v1_parts, v2_parts):
        if v1 > v2:
            return 1
        elif v1 < v2:
            return -1
    return 0


def is_railway_authenticated() -> bool:
    """Check if user is authenticated with Railway."""
    try:
        result = subprocess.run(
            ["railway", "whoami"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            check=True,
            timeout=5,
        )
        return result.returncode == 0
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        return False


class RailwayLinkState(StrEnum):
    """The live link state of one project directory at Railway.

    ``LINKED`` and ``UNLINKED`` are the only states the provider confirmed;
    ``UNKNOWN`` covers every read that proved neither (an unavailable CLI
    beside legacy marker evidence, a timeout, a failed status without an
    unlinked report, or unreadable status output).  Callers that may submit
    a deployment stop on ``UNKNOWN`` instead of guessing.
    """

    LINKED = "linked"
    UNLINKED = "unlinked"
    UNKNOWN = "unknown"


def _read_railway_link_state(
    project_path: Path | None,
) -> tuple[RailwayLinkState, str]:
    """Read the live link state at *project_path* (the process directory when ``None``).

    Returns the state and a diagnostic naming why an ``UNKNOWN`` read
    proved nothing.  Only an explicit unlinked report is confirmed
    absence: a missing or unauthenticated CLI proves nothing either way,
    because the link record survives both in the CLI's user configuration.
    """
    try:
        if project_path is None:
            result = run_railway_command(["status", "--json"], timeout=10)
        else:
            result = run_railway_command(
                ["status", "--json"], timeout=10, cwd=project_path
            )
    except FileNotFoundError as exc:
        return (
            RailwayLinkState.UNKNOWN,
            f"Railway CLI is not available to read the live link state ({exc})",
        )
    except TimeoutError as exc:
        return (
            RailwayLinkState.UNKNOWN,
            f"Railway status timed out without reporting the live link state ({exc})",
        )
    except OSError as exc:
        return (
            RailwayLinkState.UNKNOWN,
            f"Railway CLI is not available to read the live link state ({exc})",
        )

    if result.returncode != 0:
        detail = f"{result.stderr or ''}\n{result.stdout or ''}".casefold()
        if "no linked project" in detail or "not linked" in detail:
            return RailwayLinkState.UNLINKED, ""
        return (
            RailwayLinkState.UNKNOWN,
            "Railway status failed without reporting an unlinked directory. "
            f"Output: {(result.stderr or result.stdout or '').strip()[:200]}",
        )

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return (
            RailwayLinkState.UNKNOWN,
            "Railway status succeeded but its JSON output could not be parsed",
        )

    if not isinstance(payload, dict):
        return (
            RailwayLinkState.UNKNOWN,
            "Railway status succeeded but its JSON output was not an object "
            f"(got {type(payload).__name__})",
        )

    if not payload:
        return (
            RailwayLinkState.UNKNOWN,
            "Railway status succeeded but reported an empty object",
        )

    return RailwayLinkState.LINKED, ""


def get_railway_link_state(
    project_path: Path | None = None,
) -> RailwayLinkState:
    """Return the provider-confirmed link state for *project_path*.

    This is the one status read apply shares across intent, execution and
    recovery: it asks the CLI at the actual project path, never the process
    directory or a local ``.railway`` marker.  Only an explicit unlinked
    report from the CLI is confirmed absence: a missing or unauthenticated
    CLI is ``UNKNOWN``, because the CLI 5.x link record lives in user
    configuration and survives both — absence cannot be confirmed without
    the CLI answering.  Every other unreadable read is ``UNKNOWN`` too, so
    callers that may submit stop with guidance instead of guessing.
    """
    state, _detail = _read_railway_link_state(project_path)
    return state


def is_railway_project_initialized(project_path: Path | None = None) -> bool:
    """Check whether *project_path* is linked to a Railway project.

    Railway CLI 5.x records directory links in its user configuration
    (``~/.railway/config.json``) and writes no ``.railway`` marker, so the
    filesystem check this function used to perform reported a linked directory
    as unlinked.  Ask the CLI for the live link state instead; the deploy flow
    only runs ``railway init`` when this returns ``False``.

    Args:
        project_path: The directory whose link state is read; the process
            directory when ``None``.

    Returns
    -------
        True when ``railway status --json`` reports a linked project.  False
        only when the CLI explicitly reports that no project is linked.

    Raises
    ------
        ValueError: If the live link state cannot be read as a linked or an
            unlinked directory: the CLI is unavailable, the status call times
            out or fails without an unlinked report, or the output is not a
            non-empty JSON object.  Treating any of those as unlinked would
            re-initialize a linked directory and create a second project.

    """
    state, detail = _read_railway_link_state(project_path)
    if state is RailwayLinkState.LINKED:
        return True
    if state is RailwayLinkState.UNLINKED:
        return False
    raise ValueError(f"{detail}; refusing to treat the directory as unlinked.")


def get_railway_project_info() -> dict[str, Any] | None:
    """Get current Railway project information."""
    if not is_railway_project_initialized():
        return None

    try:
        result = subprocess.run(
            ["railway", "status"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
            env=_railway_child_env(),
        )

        # Parse status output for project information
        info = {"status": result.stdout.strip()}
        return info
    except subprocess.SubprocessError, subprocess.TimeoutExpired:
        return None


def run_railway_command(
    args: list[str],
    timeout: int = 60,
    interactive: bool = False,
    cwd: str | Path | None = None,
    input_data: str | None = None,
) -> subprocess.CompletedProcess:
    """
    Execute Railway CLI command with error handling.

    Args:
    ----
        args: Command arguments to pass to railway CLI
        timeout: Command timeout in seconds
        interactive: If True, run command interactively without capturing output
        cwd: Working directory for the command (if None, uses current directory)
        input_data: String data to pipe to stdin (non-interactive only)

    Returns:
    -------
        CompletedProcess result

    """
    cmd = ["railway"] + args
    child_env = _railway_child_env()

    try:
        if interactive:
            if input_data is not None:
                raise ValueError("input_data is not supported in interactive mode.")
            # Run interactively - let user see prompts and provide input
            result = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
                cmd,
                text=True,
                timeout=timeout,
                cwd=cwd,
                env=child_env,
            )
        else:
            # Run non-interactively - capture output
            run_kwargs: dict[str, Any] = {
                "capture_output": True,
                "text": True,
                "timeout": timeout,
                "cwd": cwd,
                "env": child_env,
            }
            if input_data is not None:
                run_kwargs["input"] = input_data
            result = subprocess.run(cmd, **run_kwargs)  # noqa: S603 - fixed argv list, shell disabled
        return result
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(
            f"Railway command timed out after {timeout}s: {' '.join(cmd)}"
        ) from e
    except FileNotFoundError as e:
        raise FileNotFoundError(
            "Railway CLI not found. Install with: npm install -g @railway/cli"
        ) from e


def deploy_railway_service(
    project_path: str | Path,
    service_name: str,
    timeout: int = 60,
    *,
    project_id: str | None = None,
    environment_id: str | None = None,
    service_id: str | None = None,
) -> subprocess.CompletedProcess:
    """Deploy the application at *project_path* to Railway as a detached trigger.

    This is a **non-interactive** shared seam intended for use by the
    apply step pipeline as well as the ``quickscale deploy railway`` CLI
    command.  It does **not** call ``sys.exit`` or ``click`` — callers
    are responsible for converting the return value into appropriate
    user-facing behaviour.

    Both production callers pass the project, environment and service IDs
    they proved before dispatch — the deploy command before applying the
    service settings, and the apply step from the target its intent bound
    and step 14 re-proved — so the upload cannot follow an inherited or
    concurrently changed link.

    Args:
    ----
        project_path: Absolute or relative path to the project root.
        service_name: The Railway service name to deploy when no ID is given.
        timeout: Command timeout in seconds (default 60).
        project_id: The verified Railway project ID (optional).
        environment_id: The verified Railway environment ID (optional).
        service_id: The verified Railway service ID (optional).

    Returns:
    -------
        The :class:`subprocess.CompletedProcess` from the Railway CLI
        ``up --detach`` invocation.  Callers should check ``returncode``.

    Raises:
    ----
        FileNotFoundError: If the Railway CLI is not installed.
        TimeoutError: If the command times out.

    """
    args = ["up", "--service", service_id or service_name, "--detach"]
    if project_id is not None:
        args.extend(["--project", project_id])
    if environment_id is not None:
        args.extend(["--environment", environment_id])
    return run_railway_command(
        args,
        timeout=timeout,
        cwd=project_path,
    )


def set_railway_variable(
    key: str,
    value: str,
    service: str | None = None,
    environment: str | None = None,
    skip_deploy: bool = False,
) -> bool:
    """
    Set Railway environment variable via stdin.

    The value is piped through stdin (``railway variable set KEY --stdin``)
    rather than passed on the command line, avoiding secret exposure in
    ``ps``/``/proc`` on shared hosts.

    Args:
    ----
        key: Environment variable name
        value: Environment variable value
        service: Service name to set variable for (optional)
        environment: Railway environment name to target (optional)
        skip_deploy: If True, pass ``--skip-deploys`` to avoid triggering a
            deployment (used by batch callers to reduce deploy churn)

    """
    try:
        cmd = ["variable", "set", key, "--stdin"]
        if service:
            cmd.extend(["--service", service])
        if environment:
            cmd.extend(["--environment", environment])
        if skip_deploy:
            cmd.append("--skip-deploys")
        result = run_railway_command(cmd, timeout=30, input_data=value)
        return result.returncode == 0
    except Exception:
        return False


def set_railway_variables_batch(
    variables: dict[str, str],
    service: str | None = None,
    environment: str | None = None,
    verify: Callable[[], None] | None = None,
) -> tuple[bool, list[str]]:
    """
    Set multiple Railway environment variables via per-variable stdin calls.

    Railway CLI does **not** support batch-stdin or env-file input
    (confirmed 2026-07-05).  Each variable is set individually through
    ``railway variable set KEY --stdin``, which keeps the value off
    process argv.      ``--skip-deploys`` is forced on **all** writes so
    that an auto-deploy is never triggered after a partial failure.
    Callers are responsible for triggering a deploy
    after confirming 100% success.

    Args:
    ----
        variables: Dictionary of environment variable names and values
        service: Service name to set variables for (optional)
        environment: Railway environment name to target (optional)

    Returns:
    -------
        Tuple of (success, failed_keys)
        - success: True if all variables were set successfully
        - failed_keys: List of variable keys that failed to set

    """
    if not variables:
        return True, []

    failed_keys: list[str] = []
    for key, value in variables.items():
        if verify is not None:
            verify()
        if not set_railway_variable(
            key,
            value,
            service=service,
            environment=environment,
            skip_deploy=True,
        ):
            failed_keys.append(key)
    return len(failed_keys) == 0, failed_keys
