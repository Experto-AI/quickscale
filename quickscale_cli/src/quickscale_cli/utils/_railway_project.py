"""Railway project checks and environment-variable helpers.

Implementation detail of :mod:`quickscale_cli.utils.railway_utils`;
that module re-exports every name defined here (Module Conventions
rule 28), so existing import paths and test patch targets keep working.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import time
import tomllib
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import cast


import quickscale_cli.utils._railway_cli as _railway_cli
import quickscale_core.utils.poetry_env as _poetry_env
from quickscale_core.utils.regular_file import (
    ProjectInputError,
    read_regular_bytes,
)


def generate_django_secret_key() -> str:
    """Generate a secure Django SECRET_KEY."""
    import secrets
    import string

    # Ensure we include at least one of each required character type
    chars = string.ascii_letters + string.digits + "!@#$%^&*(-_=+)"

    # Generate a key with guaranteed character diversity
    key_chars = []

    # Add at least one lowercase
    key_chars.append(secrets.choice(string.ascii_lowercase))
    # Add at least one uppercase
    key_chars.append(secrets.choice(string.ascii_uppercase))
    # Add at least one digit
    key_chars.append(secrets.choice(string.digits))

    # Fill the rest randomly
    for _ in range(47):  # 50 - 3 = 47
        key_chars.append(secrets.choice(chars))

    # Shuffle to avoid predictable pattern
    secrets.SystemRandom().shuffle(key_chars)

    return "".join(key_chars)


def get_deployment_url(service: str | None = None) -> str | None:
    """
    Get deployment URL from Railway project.

    Args:
    ----
        service: Service name (unused - kept for compatibility)

    Note:
    ----
        Railway CLI v4's `status` command does not accept --service flag.
        This function returns the first deployment URL found.

    """
    try:
        result = _railway_cli.run_railway_command(["status"], timeout=10)

        if result.returncode == 0:
            # Parse output for deployment URL
            found_https = False
            for line in result.stdout.split("\n"):
                if "https://" in line:
                    found_https = True
                    # Extract URL from line
                    parts = line.split()
                    for part in parts:
                        if part.startswith("https://") and len(part) > len("https://"):
                            return str(part)
            if found_https:
                raise ValueError(
                    f"Found https:// in Railway status output but could not "
                    f"extract a valid URL. Output format may have changed: "
                    f"{result.stdout.strip()[:200]}"
                )
        return None
    except TimeoutError, FileNotFoundError:
        return None


def get_app_service_name(project_name: str | None = None) -> str:
    """
    Determine the app service name for Railway deployment.

    Args:
    ----
        project_name: Project name (must be provided)

    Returns:
    -------
        Service name to use for the app

    Raises:
    ------
        ValueError: If *project_name* is ``None`` or empty

    """
    if project_name:
        return project_name

    raise ValueError(
        "project_name is required for get_app_service_name(). "
        "Pass an explicit project slug instead of relying on CWD."
    )


def generate_railway_domain(service: str) -> str | None:
    """
    Generate Railway public domain for a service.

    Args:
    ----
        service: Service name to generate domain for

    Returns:
    -------
        Generated domain URL or None if failed

    """
    try:
        result = _railway_cli.run_railway_command(
            ["domain", "--service", service], timeout=30
        )

        if result.returncode == 0:
            # Parse output for generated domain
            # Railway outputs something like: "Generated domain: https://myapp-production-abc123.up.railway.app"
            output: str = result.stdout.strip()

            # Look for URLs in the output
            import re

            url_pattern = r"https://[a-zA-Z0-9.-]+\.up\.railway\.app"
            match = re.search(url_pattern, output)

            if match:
                return match.group(0)

            # If no match, check if entire output is a URL
            if output.startswith("https://") and ".railway.app" in output:
                return output

            # Detect Railway domain pattern that couldn't be parsed — format drift
            if "https://" in output and (
                ".up.railway.app" in output or ".railway.app" in output
            ):
                raise ValueError(
                    f"Found Railway domain pattern in status output but could not "
                    f"parse a valid URL. Output format may have changed: "
                    f"{output[:200]}"
                )

        return None
    except TimeoutError, FileNotFoundError:
        return None


def check_uncommitted_changes() -> tuple[bool, str]:
    """
    Check if there are uncommitted changes in the Git repository.

    Returns
    -------
        Tuple of (has_changes, status_output)
        - has_changes: True if there are uncommitted changes
        - status_output: Git status output string

    """
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        status_output = result.stdout.strip()
        has_changes = bool(status_output)
        return has_changes, status_output
    except (
        subprocess.SubprocessError,
        FileNotFoundError,
        subprocess.TimeoutExpired,
    ):
        # If git is not available or not a git repo, return False
        return False, ""


#: Files the Railway CLI writes beside its IaC authoring file.  Their
#: presence alone proves nothing about a link: ``railway config init``
#: creates the README with the authoring file, a Config-as-Code migration
#: records its cutover snapshot in ``.cac-migration.json``, and evaluating
#: the Python authoring file writes a ``__pycache__`` bytecode directory
#: beside it.  Archived cutover snapshots keep the same suffix under their
#: environment/service IDs (``<environment-id>-<app-service-id>.cac-migration.json``),
#: so the documented archive layout beside the authoring file is support
#: evidence too, never a link marker.
_RAILWAY_IAC_SUPPORT_FILES = frozenset(
    {
        "railway.py",
        "railway.ts",
        "railway.go",
        "README.md",
        ".cac-migration.json",
        "__pycache__",
    }
)

#: The suffix every archived Config-as-Code cutover snapshot keeps.
_RAILWAY_CUTOVER_SNAPSHOT_SUFFIX = ".cac-migration.json"


def _is_railway_iac_support_entry(name: str) -> bool:
    """Return whether one ``.railway`` entry is IaC support, not a link."""
    return name in _RAILWAY_IAC_SUPPORT_FILES or name.endswith(
        _RAILWAY_CUTOVER_SNAPSHOT_SUFFIX
    )


def has_railway_iac_file(project_path: Path) -> bool:
    """Return whether *project_path* carries the generated IaC file.

    A project with ``.railway/railway.py`` deploys only through the guarded
    ``quickscale deploy railway`` sequence (plan, apply, live readback), so
    ``quickscale apply`` never submits an upload for it, even when a legacy
    link entry also remains in the same directory.
    """
    return (project_path / ".railway" / "railway.py").is_file()


def has_railway_link_marker(project_path: Path) -> bool:
    """Return whether *project_path* carries a legacy Railway link marker.

    A ``.railway`` directory holding only IaC authoring/support files is
    not a link: every fresh project now generates ``.railway/railway.py``,
    and its presence must not by itself make ``quickscale apply`` submit a
    deploy.  Any other entry — including the empty directory earlier CLI
    versions left behind — keeps the historical meaning.
    """
    railway_dir = project_path / ".railway"
    if not railway_dir.is_dir():
        return False
    entries = list(railway_dir.iterdir())
    if not entries:
        return True
    return any(not _is_railway_iac_support_entry(entry.name) for entry in entries)


def verify_no_railway_config_file(
    app_service: str | None = None,
    retry_flags: str = "",
) -> tuple[bool, str]:
    """
    Verify that the project carries no legacy Railway Config File.

    ``quickscale deploy railway`` applies the settings declared in
    ``.railway/railway.py``.  Railway refuses a Config File for new
    services, and a legacy root ``railway.json`` or ``railway.toml`` on an
    existing service still overrides the stored settings until 2027-01-01.
    The deploy refuses either file before its first cutover write or upload.

    Returns
    -------
        Tuple of (is_valid, error_message)
        - is_valid: True when neither legacy file exists
        - error_message: The refusal naming the file and the fix, empty otherwise

    """
    for name in ("railway.json", "railway.toml"):
        try:
            payload = read_regular_bytes(Path(name))
        except ProjectInputError as e:
            return False, f"Error reading {name}: {e}"
        if payload is not None:
            retry = (
                f"quickscale deploy railway --project-name {app_service}{retry_flags}"
                if app_service is not None
                else f"quickscale deploy railway{retry_flags}"
            )
            return False, (
                f"{name} is present in the project root. Railway refuses a "
                "Config File for new services, and a legacy file on an existing "
                "service still overrides the stored settings until 2027-01-01. "
                "Delete the root railway.json and "
                f"railway.toml, then re-run '{retry}' so it "
                "applies the settings declared in .railway/railway.py."
            )
    return True, ""


def verify_dockerfile() -> tuple[bool, str]:
    """
    Verify that Dockerfile exists in the project root.

    Returns
    -------
        Tuple of (exists, error_message)
        - exists: True if check succeeds
        - error_message: Error description if check fails, empty string otherwise

    """
    dockerfile_path = Path("Dockerfile")

    if not dockerfile_path.exists():
        return False, "Dockerfile not found in project root"

    return True, ""


def verify_railway_dependencies() -> tuple[bool, list[str]]:
    """
    Verify that pyproject.toml has required Railway dependencies.

    Required dependencies for Railway deployment:
    - gunicorn (WSGI server)
    - psycopg2-binary (PostgreSQL adapter)
    - dj-database-url (Database URL parsing)
    - whitenoise (Static file serving)

    Returns
    -------
        Tuple of (all_present, missing_deps)
        - all_present: True if all required dependencies are present
        - missing_deps: List of missing dependency names

    """
    pyproject_path = Path("pyproject.toml")

    try:
        payload = read_regular_bytes(pyproject_path)
    except ProjectInputError as e:
        return False, [f"Error reading pyproject.toml: {e}"]
    if payload is None:
        return False, ["pyproject.toml not found"]

    required_deps = ["gunicorn", "psycopg2-binary", "dj-database-url", "whitenoise"]
    missing_deps = []

    try:
        content = payload.decode("utf-8")

        # Simple check - look for dependency names in the file
        # This is a basic check and may have false positives/negatives
        for dep in required_deps:
            if dep not in content:
                missing_deps.append(dep)

        return len(missing_deps) == 0, missing_deps
    except UnicodeDecodeError as e:
        return False, [f"Error reading pyproject.toml: {e}"]


def check_poetry_lock_consistency(
    pyproject_bytes: bytes | None = None,
    lock_bytes: bytes | None = None,
    *,
    admitted: bool = False,
    metadata_bytes: Mapping[str, bytes | None] | None = None,
) -> tuple[bool, str]:
    """
    Check if poetry.lock is consistent with pyproject.toml.

    With *admitted*, *pyproject_bytes* and *lock_bytes* are the caller's
    admitted inputs (``None`` means admitted absent): Poetry checks a private
    copy of exactly those inputs and the live project is not reopened.
    *metadata_bytes* supplies the admitted bytes of the README/license files
    the pyproject declares, so Poetry's metadata verdict matches the admitted
    project instead of a fabricated file.  Without *admitted*, the live files
    are probed as regular files before the check.

    Returns
    -------
        Tuple of (is_consistent, message)
        - is_consistent: True if poetry.lock is consistent with pyproject.toml
        - message: Status message

    """
    if admitted:
        if pyproject_bytes is None:
            return False, "pyproject.toml not found"
        if lock_bytes is None:
            return False, "poetry.lock not found - run 'poetry lock' to create it"
        return _check_poetry_lock_bytes(
            pyproject_bytes, lock_bytes, metadata_bytes or {}
        )

    pyproject_path = Path("pyproject.toml")
    poetry_lock_path = Path("poetry.lock")

    for path in (pyproject_path, poetry_lock_path):
        try:
            present = read_regular_bytes(path) is not None
        except ProjectInputError as error:
            return False, f"Error reading {path.name}: {error}"
        if not present:
            if path == pyproject_path:
                return False, "pyproject.toml not found"
            return False, "poetry.lock not found - run 'poetry lock' to create it"

    try:
        # Run poetry check to verify lock file consistency
        result = subprocess.run(
            ["poetry", "check", "--lock"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=10,
            env=_poetry_env.build_isolated_poetry_env(),
        )

        if result.returncode == 0:
            return True, "poetry.lock is consistent with pyproject.toml"
        if result.returncode == 1 and _is_stale_lock_verdict(result):
            return False, "poetry.lock is inconsistent with pyproject.toml"
        return False, (
            "The poetry.lock consistency check did not complete "
            f"(exit {result.returncode}); re-run once the project is idle"
        )
    except subprocess.TimeoutExpired:
        # A check that cannot finish must fail closed, not report success.
        return False, (
            "The poetry.lock consistency check timed out; re-run once the "
            "project is idle"
        )
    except subprocess.SubprocessError, FileNotFoundError:
        # If poetry is not available, the check is unverified, not consistent
        return False, "Unable to verify poetry.lock consistency (poetry not found)"


def _check_poetry_lock_bytes(
    pyproject_bytes: bytes,
    lock_bytes: bytes,
    metadata_bytes: Mapping[str, bytes | None],
) -> tuple[bool, str]:
    """Run Poetry's lock check on a private copy of the admitted inputs."""
    with tempfile.TemporaryDirectory(prefix="quickscale-poetry-check-") as directory:
        root = Path(directory)
        (root / "pyproject.toml").write_bytes(pyproject_bytes)
        (root / "poetry.lock").write_bytes(lock_bytes)
        _write_poetry_context(root, pyproject_bytes, metadata_bytes)
        try:
            result = subprocess.run(
                ["poetry", "check", "--lock"],  # noqa: S607 - PATH-resolved executable by design
                capture_output=True,
                text=True,
                timeout=10,
                cwd=root,
                env=_poetry_env.build_isolated_poetry_env(),
            )
        except subprocess.TimeoutExpired:
            return False, (
                "The poetry.lock consistency check timed out; re-run once the "
                "project is idle"
            )
        except subprocess.SubprocessError, FileNotFoundError:
            return False, "Unable to verify poetry.lock consistency (poetry not found)"

    if result.returncode == 0:
        return True, "poetry.lock is consistent with pyproject.toml"
    if result.returncode == 1 and _is_stale_lock_verdict(result):
        return False, "poetry.lock is inconsistent with pyproject.toml"
    return False, (
        "The poetry.lock consistency check did not complete "
        f"(exit {result.returncode}); re-run once the project is idle"
    )


_STALE_LOCK_DIAGNOSTICS = (
    "pyproject.toml changed significantly since poetry.lock was last generated",
    "lock file is not up to date",
)


def _is_stale_lock_verdict(result: subprocess.CompletedProcess[str]) -> bool:
    """Return whether Poetry reported a completed stale-lock verdict."""
    output = f"{result.stdout}\n{result.stderr}".lower()
    return any(marker in output for marker in _STALE_LOCK_DIAGNOSTICS)


def _declared_metadata_paths(value: object, *, allow_string: bool = True) -> list[str]:
    """Return the declared metadata file paths, including Poetry's list form."""
    if allow_string and isinstance(value, str):
        return [value]
    if isinstance(value, dict) and isinstance(value.get("file"), str):
        return [cast(str, value["file"])]
    if isinstance(value, list):
        paths: list[str] = []
        for item in value:
            paths.extend(_declared_metadata_paths(item, allow_string=allow_string))
        return paths
    return []


def _poetry_metadata_paths(pyproject_bytes: bytes) -> tuple[str, ...]:
    """Return the metadata files the pyproject declares and Poetry validates."""
    try:
        data = tomllib.loads(pyproject_bytes.decode("utf-8"))
    except UnicodeDecodeError, tomllib.TOMLDecodeError:
        return ()
    candidates: list[str] = []
    for table in (data.get("tool", {}).get("poetry", {}), data.get("project", {})):
        if not isinstance(table, dict):
            continue
        for key, allow_string in (("readme", True), ("license", False)):
            candidates.extend(
                _declared_metadata_paths(table.get(key), allow_string=allow_string)
            )
    return tuple(
        dict.fromkeys(
            relative
            for relative in candidates
            if not Path(relative).is_absolute() and ".." not in Path(relative).parts
        )
    )


def _write_poetry_context(
    root: Path,
    pyproject_bytes: bytes,
    metadata_bytes: Mapping[str, bytes | None],
) -> None:
    """Write exactly the admitted metadata files Poetry validates."""
    for relative in _poetry_metadata_paths(pyproject_bytes):
        content = metadata_bytes.get(relative)
        if content is None:
            continue
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)


def fix_poetry_lock() -> tuple[bool, str]:
    """
    Fix poetry.lock by running poetry lock.

    Returns
    -------
        Tuple of (success, message)
        - success: True if lock file was fixed successfully
        - message: Status message

    """
    try:
        result = subprocess.run(
            ["poetry", "lock"],  # noqa: S607 - PATH-resolved executable by design
            capture_output=True,
            text=True,
            timeout=120,
            env=_poetry_env.build_isolated_poetry_env(),
        )

        if result.returncode == 0:
            return True, "poetry.lock updated successfully"

        return False, f"Failed to update poetry.lock: {result.stderr}"
    except subprocess.TimeoutExpired:
        return False, "poetry lock timed out"
    except (subprocess.SubprocessError, FileNotFoundError) as e:
        return False, f"Failed to run poetry lock: {e}"


def get_railway_variables(
    service: str | None = None,
    environment: str | None = None,
) -> dict[str, str | None] | None:
    """
    Get all environment variables for a Railway service.

    Tries JSON output first (--json flag) for reliable structured parsing,
    then falls back to KEY=VALUE line parsing for older CLI versions.
    JSON ``null`` values (sealed variables whose values the CLI cannot
    read) are preserved as ``None`` so callers can distinguish an
    unreadable value from a readable string.

    Args:
    ----
        service: Service name (optional)
        environment: Railway environment name (optional)

    Returns:
    -------
        Dictionary of variable names and values, or None if failed

    """
    try:
        cmd = ["variables"]
        if service:
            cmd.extend(["--service", service])
        if environment:
            cmd.extend(["--environment", environment])

        # Try JSON output first for reliable parsing
        json_vars = _get_railway_variables_json(cmd)
        if json_vars is not None:
            return json_vars

        # Fall back to text parsing for older CLI versions
        result = _railway_cli.run_railway_command(cmd, timeout=30)

        if result.returncode == 0:
            # Parse output to extract variables
            # Railway CLI outputs variables in format: KEY=VALUE
            variables = {}
            for line in result.stdout.split("\n"):
                line = line.strip()
                if "=" in line and not line.startswith("#"):
                    # Split only on first = to handle values with =
                    parts = line.split("=", 1)
                    if len(parts) == 2:
                        key, value = parts
                        variables[key.strip()] = value.strip()
            # Non-empty output with zero parseable KEY=VALUE pairs
            # is evidence of an unexpected output format — fail hard instead of
            # silently collapsing to {}. Truly empty output is benign.
            if not variables and result.stdout.strip():
                raise ValueError(
                    "Railway CLI returned success with non-empty output but no "
                    "KEY=VALUE pairs could be parsed. Output format may have changed."
                )
            return variables
        return None
    except TimeoutError, FileNotFoundError:
        return None


#: The unrendered variable-definition read.  ``railway variables`` returns
#: values with references already resolved, so only this GraphQL read can
#: prove a stored definition is the exact ``${{...}}`` reference a deploy
#: cares about rather than the connection string it resolves to today.
#: ``Query.variables`` is the scalar ``EnvironmentVariables!`` map, so the
#: selection carries no subfields.
_VARIABLE_DEFINITION_QUERY = (
    "query ServiceVariableDefinitions($projectId: String!,"
    " $environmentId: String!, $serviceId: String!)"
    " { variables(projectId: $projectId, environmentId: $environmentId,"
    " serviceId: $serviceId, unrendered: true) }"
)


def get_railway_variable_definition(
    project_id: str, environment_id: str, service_id: str, name: str
) -> str | None:
    """Return one variable's unrendered stored definition, or ``None``.

    ``None`` means the variable is absent or sealed (no readable value).
    Unreadable or malformed Railway output raises ``ValueError`` so a
    caller proving a reference fails closed instead of guessing.
    """
    try:
        result = _railway_cli.run_railway_command(
            [
                "api",
                "--variables",
                json.dumps(
                    {
                        "projectId": project_id,
                        "environmentId": environment_id,
                        "serviceId": service_id,
                    },
                    separators=(",", ":"),
                ),
                "--compact",
                _VARIABLE_DEFINITION_QUERY,
            ],
            timeout=60,
        )
    except (FileNotFoundError, TimeoutError) as error:
        raise ValueError(
            f"Unable to read Railway variable definitions: {error}"
        ) from error
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise ValueError(
            f"Unable to read Railway variable definitions: {detail or 'railway api failed'}"
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ValueError(
            "Unable to read Railway variable definitions: railway api returned non-JSON output."
        ) from error
    if not isinstance(payload, dict) or payload.get("errors"):
        raise ValueError(
            "Unable to read Railway variable definitions: unexpected payload."
        )
    data = payload.get("data")
    variables = data.get("variables") if isinstance(data, dict) else None
    if not isinstance(variables, dict):
        raise ValueError(
            "Unable to read Railway variable definitions: unexpected payload."
        )
    value = variables.get(name)
    return value if isinstance(value, str) and value else None


def _get_railway_variables_json(
    base_cmd: list[str],
) -> dict[str, str | None] | None:
    """Try to get variables using Railway CLI --json flag.

    Args:
    ----
        base_cmd: Base command list (e.g. ["variables", "--service", "myapp"])

    Returns:
    -------
        Dictionary of variable names and values, or None if JSON output unavailable

    """
    try:
        result = _railway_cli.run_railway_command(base_cmd + ["--json"], timeout=30)
        if result.returncode != 0:
            return None
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            raise ValueError(
                "Railway CLI returned success but JSON output could not be "
                "parsed. Output format may have changed."
            )
        # Railway JSON output can be a dict of {key: value} or a list of objects.
        # Sealed variables arrive as JSON null: preserve None instead of
        # stringifying it into a readable-looking "None" value.
        if isinstance(data, dict):
            return {k: (None if v is None else str(v)) for k, v in data.items()}
        if isinstance(data, list):
            if not data:
                return {}
            if not all(
                isinstance(item, dict) and "name" in item and "value" in item
                for item in data
            ):
                raise ValueError(
                    "Railway CLI returned a non-empty variables list with "
                    f"unrecognized entries ({len(data)} received). "
                    "Output format may have changed."
                )
            return {
                str(item["name"]): (
                    None if item["value"] is None else str(item["value"])
                )
                for item in data
            }
        raise ValueError(
            f"Railway CLI returned success but output format is unrecognized "
            f"(expected dict or list, got {type(data).__name__}). "
            "Output may have changed."
        )
    except TimeoutError:
        return None


def link_database_to_service(
    service: str,
    database_service: str,
    verify: Callable[[], None] | None = None,
) -> tuple[bool, str]:
    """
    Link PostgreSQL DATABASE_URL reference to app service.

    In Railway v4+, services need explicit variable references to connect.
    This creates a DATABASE_URL reference variable that points to the PostgreSQL service.

    Args:
    ----
        service: App service name to link database to
        database_service: Exact Railway PostgreSQL service name to reference

    Returns:
    -------
        Tuple of (success, message)
        - success: True if link was created successfully
        - message: Status or error message

    """
    max_attempts = 12
    retry_delay_seconds = 10
    max_wait_seconds = 180
    last_error: str = "Unknown error"
    start_time = time.monotonic()
    attempts_completed = 0

    for attempt in range(1, max_attempts + 1):
        if time.monotonic() - start_time >= max_wait_seconds:
            break

        attempts_completed = attempt
        if verify is not None:
            verify()
        try:
            result = _railway_cli.run_railway_command(
                [
                    "variable",
                    "set",
                    f"DATABASE_URL=${{{{{database_service}.DATABASE_URL}}}}",
                    "--service",
                    service,
                    "--skip-deploys",
                ],
                timeout=45,
            )
        except TimeoutError:
            last_error = (
                f"Timed out while waiting for {database_service}.DATABASE_URL reference"
            )
        except Exception as e:
            error_text = str(e).strip()
            if error_text:
                last_error = error_text
            if _is_non_retryable_database_link_error(error_text):
                return False, f"Error linking DATABASE_URL: {error_text}"
        else:
            if result.returncode == 0:
                return True, "DATABASE_URL reference linked successfully"

            error_text = (result.stderr or result.stdout or "").strip()
            if error_text:
                last_error = error_text

            if _is_non_retryable_database_link_error(error_text):
                return False, f"Failed to link DATABASE_URL: {error_text}"

        if attempt < max_attempts and time.monotonic() - start_time < max_wait_seconds:
            time.sleep(retry_delay_seconds)

    return (
        False,
        "Failed to link DATABASE_URL after "
        f"{attempts_completed} attempts (~{max_wait_seconds}s max wait): {last_error}",
    )


def _is_non_retryable_database_link_error(error_text: str) -> bool:
    """Return True if the DATABASE_URL link error should fail fast."""
    normalized = error_text.lower()
    if not normalized:
        return False

    non_retryable_markers = (
        "railway cli not found",
        "cli not found",
        "not authenticated",
        "unauthorized",
        "forbidden",
        "permission denied",
        "no project found",
        "project not found",
        "not linked to a project",
        "not in a project",
        "run railway link",
        "invalid token",
        "invalid argument",
        "unknown option",
        "unknown argument",
        "usage:",
    )
    return any(marker in normalized for marker in non_retryable_markers)
