#!/usr/bin/env python3
"""
Run Django's deployment checks against a freshly generated project (SA200).

The station renders one fresh ``showcase_react`` project and runs the real
``manage.py check --deploy`` in both forwarding cells the generated production
settings support:

* ``USE_X_FORWARDED_FOR=True`` — the proxied deployment default, and
* ``USE_X_FORWARDED_FOR=False`` — the single-host deployment.

Any deploy warning outside the recorded baseline fails the gate, so a
settings-template regression that changes the deployment posture is caught
before it ships.  The single-host cell additionally asserts the invariant
Django's own checks do not cover: ``SECURE_PROXY_SSL_HEADER`` must be unset
when forwarding trust is off, so a client-supplied ``X-Forwarded-Proto``
cannot suppress the HTTPS redirect or set secure cookies on a plaintext
response.

The maintainer venv does not lock ``dj-database-url`` (only generated projects
declare it), so the gate renders a minimal ``parse`` shim for the generated
settings import and runs the generated ``manage.py`` under the repository
interpreter.  The shim is a gate fixture, never deployment code: the check
command and the settings it loads are the real generated artifacts.

Exit codes:
    0 - both forwarding cells are clean
    1 - a deploy warning, a check failure, or a posture invariant failed
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from quickscale_core.generator import ProjectGenerator

SLUG = "deploy-posture-probe"
PACKAGE = SLUG.replace("-", "_")

# An entry belongs here only with a recorded reason; a template change that
# introduces a new warning fails the gate until this baseline is deliberately
# amended.
#
# django_vite.W001: this probe runs `check --deploy` on a freshly generated
# project before any frontend build, so Vite's production manifest does not
# exist yet. A real deployment builds the frontend in the Dockerfile and copies
# the built manifest beside the assets, so the warning is a probe-only artifact;
# no generated-tree check can replace that Dockerfile copy.
ALLOWED_DEPLOY_WARNINGS: frozenset[str] = frozenset({"django_vite.W001"})

# Cell name -> the USE_X_FORWARDED_FOR value the generated production settings
# read from the environment.
FORWARDING_CELLS: tuple[tuple[str, str], ...] = (
    ("forwarded", "True"),
    ("single-host", "False"),
)

_WARNING_LINE = re.compile(r"^\?: \(([\w.]+)\)", re.MULTILINE)
_PROXY_HEADER_EXPECTED = ("HTTP_X_FORWARDED_PROTO", "https")

_SERVING_BOUNDARY_PROBE = """\
from quickscale_core.dr_engine._connection import resolve_guarded_backup_connection

DEFAULT = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": "probe",
    "USER": "probe",
    "PASSWORD": "",
    "HOST": "localhost",
    "PORT": "5432",
}
resolved = resolve_guarded_backup_connection(
    DEFAULT,
    operation="restore",
    verify_role=False,
)
print(f"resolved: {resolved.source}")
"""

_DJ_DATABASE_URL_SHIM = '''"""Minimal dj_database_url stand-in for the deploy-posture gate."""

from urllib.parse import urlsplit


def parse(url, conn_max_age=0, conn_health_checks=False, engine=None, **kwargs):
    """Parse a database URL the way generated settings consume it."""
    parts = urlsplit(url)
    return {
        "ENGINE": engine or "django.db.backends.postgresql",
        "NAME": (parts.path or "/").lstrip("/"),
        "USER": parts.username or "",
        "PASSWORD": parts.password or "",
        "HOST": parts.hostname or "",
        "PORT": str(parts.port or ""),
        "CONN_MAX_AGE": conn_max_age,
        "CONN_HEALTH_CHECKS": conn_health_checks,
    }
'''


class DeployPostureError(RuntimeError):
    """A failed deploy-posture assertion with an actionable diagnostic."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DeployPostureError(message)


def _generate_project(root: Path) -> Path:
    _require(
        os.environ.get("QS_SKIP_POETRY_LOCK") == "1",
        "deploy-posture fixture generation must disable real Poetry lock execution",
    )
    project = root / SLUG
    ProjectGenerator(theme="showcase_react").generate(SLUG, project)
    # STATICFILES_DIRS points at <project>/static; creating the empty directory
    # keeps the staticfiles.W004 warning out of the baseline so every warning
    # observed by the check is a new one.
    (project / "static").mkdir(exist_ok=True)
    return project


def _install_dj_database_url_shim(root: Path) -> Path:
    shim_dir = root / "dj-database-url-shim"
    shim_dir.mkdir()
    (shim_dir / "dj_database_url.py").write_text(_DJ_DATABASE_URL_SHIM, encoding="utf-8")
    return shim_dir


def _cell_environment(project: Path, shim_dir: Path, *, use_x_forwarded_for: str) -> dict[str, str]:
    environment = dict(os.environ)
    for variable in (
        "QS_PRIVILEGED_COMMAND",
        "QS_NON_DB_COMMAND",
        "QS_ALLOW_BYPASSRLS",
    ):
        environment.pop(variable, None)
    environment.update(
        {
            "ALLOWED_HOSTS": "example.com",
            "DJANGO_SETTINGS_MODULE": f"{PACKAGE}.settings.production",
            "SECRET_KEY": ("deploy-posture-probe-secret-0123456789abcdefghijklmnopqrstuvwxyz"),
            "QS_RUNTIME_DB_URL": "postgresql://probe:probe@localhost:5432/probe",
            "USE_X_FORWARDED_FOR": use_x_forwarded_for,
            # This probe boots production settings without object storage; it
            # explicitly accepts container-local media as a test deployment.
            "QS_ALLOW_LOCAL_MEDIA": "1",
        }
    )
    # The shim comes first so the station behaves identically whether or not an
    # ad-hoc ``dj_database_url`` install happens to exist in the venv.
    environment["PYTHONPATH"] = os.pathsep.join(
        part for part in (str(shim_dir), str(project), environment.get("PYTHONPATH")) if part
    )
    return environment


_PROBE_DATABASE_URL = "postgresql://probe:probe@localhost:5432/probe"
_SCRUBBED_BOUNDARY_VARIABLES = (
    "DATABASE_URL",
    "DATABASE_PUBLIC_URL",
    "QS_BACKUPS_DB_URL",
    "QS_BACKUPS_SOURCE_DB_URL",
    "QS_BACKUP_DATABASE_URL",
    "QS_MAINTENANCE_JOB",
    "QS_SERVING_PROCESS",
    "QUICKSCALE_BACKUP_DATABASE_URL",
)


def _run_credential_boundary_probe(
    project: Path,
    environment: dict[str, str],
    *,
    serving: bool,
    maintenance_job: str | None,
    database_in_environment: bool,
) -> subprocess.CompletedProcess[str]:
    """Run the DR resolver in the generated project's process context."""
    probe_environment = dict(environment)
    # The probe passes its default connection directly; unset the setting module
    # so the dotenv-path fallback uses the generated project directory.
    probe_environment.pop("DJANGO_SETTINGS_MODULE", None)
    # Never let the caller's shell decide this cell: scrub every scope selector
    # and maintenance credential before the cell sets its intended values.
    for variable in _SCRUBBED_BOUNDARY_VARIABLES:
        probe_environment.pop(variable, None)
    if serving:
        probe_environment["QS_SERVING_PROCESS"] = "1"
    if maintenance_job is not None:
        probe_environment["QS_MAINTENANCE_JOB"] = maintenance_job
    if database_in_environment:
        probe_environment["DATABASE_URL"] = _PROBE_DATABASE_URL
    return subprocess.run(
        [sys.executable, "-c", _SERVING_BOUNDARY_PROBE],
        cwd=project,
        env=probe_environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


_SERVING_ENVIRONMENT_KEYS = (
    "marker",
    "database",
    "public_database",
    "backup_database",
    "source_database",
    "runtime",
)


def _require_serving_environment(observed: str) -> None:
    """
    Assert the server inherited the serving marker and only its runtime URL.

    Read exact ``key=value`` lines instead of substrings: ``database=absent``
    is a substring of ``public_database=absent``, and a substring assertion
    would accept a surviving ``DATABASE_URL``.  Presence is tested with the
    POSIX set-ness expansion ``${VAR+x}``, which works on the Bash 3.2 that
    macOS ships and still reports an exported empty value as present; the
    launcher must unset the variable, not merely blank it.
    """
    lines = observed.splitlines()
    _require(
        len(lines) == len(_SERVING_ENVIRONMENT_KEYS),
        "the launcher probe reported an unexpected shape:\n" + observed,
    )
    entries: dict[str, str] = {}
    for line in lines:
        key, separator, value = line.partition("=")
        _require(
            bool(separator),
            "the launcher probe reported an unparseable line:\n" + observed,
        )
        entries[key] = value
    _require(
        set(entries) == set(_SERVING_ENVIRONMENT_KEYS),
        "the launcher probe reported unexpected keys:\n" + observed,
    )
    _require(
        entries["marker"] == "1",
        "the generated start.sh did not deliver QS_SERVING_PROCESS=1 to the server:\n" + observed,
    )
    # The launcher owns the credential boundary: the server must inherit only
    # the restricted runtime URL, never the platform's superuser connection.
    _require(
        entries["database"] == "absent",
        "the generated start.sh left DATABASE_URL in the serving environment:\n" + observed,
    )
    _require(
        entries["public_database"] == "absent",
        "the generated start.sh left DATABASE_PUBLIC_URL in the serving environment:\n" + observed,
    )
    _require(
        entries["backup_database"] == "absent",
        "the generated start.sh left QS_BACKUPS_DB_URL in the serving environment:\n" + observed,
    )
    _require(
        entries["source_database"] == "absent",
        "the generated start.sh left QS_BACKUPS_SOURCE_DB_URL in the serving environment:\n"
        + observed,
    )
    _require(
        entries["runtime"] == "present",
        "the generated start.sh did not leave QS_RUNTIME_DB_URL in the serving environment:\n"
        + observed,
    )


def _assert_launcher_marks_the_server(
    project: Path,
    environment: dict[str, str],
) -> None:
    """Run the generated start.sh and prove the server only holds the serving URL."""
    probe_bin = project / ".boundary-probe-bin"
    probe_bin.mkdir()
    gunicorn = probe_bin / "gunicorn"
    gunicorn.write_text(
        "#!/usr/bin/env bash\n"
        '{ if [[ -n "${QS_SERVING_PROCESS+x}" ]]; then '
        'echo "marker=${QS_SERVING_PROCESS}"; else echo "marker=absent"; fi; } '
        '> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        '{ if [[ -n "${DATABASE_URL+x}" ]]; then echo "database=present"; '
        'else echo "database=absent"; fi; } >> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        '{ if [[ -n "${DATABASE_PUBLIC_URL+x}" ]]; then '
        'echo "public_database=present"; else echo "public_database=absent"; fi; } '
        '>> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        '{ if [[ -n "${QS_BACKUPS_DB_URL+x}" ]]; then echo "backup_database=present"; '
        'else echo "backup_database=absent"; fi; } >> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        '{ if [[ -n "${QS_BACKUPS_SOURCE_DB_URL+x}" ]]; then echo "source_database=present"; '
        'else echo "source_database=absent"; fi; } >> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        '{ if [[ -n "${QS_RUNTIME_DB_URL+x}" ]]; then echo "runtime=present"; '
        'else echo "runtime=absent"; fi; } >> "$QS_BOUNDARY_PROBE_OUTPUT"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    gunicorn.chmod(0o755)
    probe_output = project / ".boundary-probe-result"

    launcher_environment = dict(environment)
    for variable in _SCRUBBED_BOUNDARY_VARIABLES:
        launcher_environment.pop(variable, None)
    launcher_environment["PATH"] = os.pathsep.join(
        [str(probe_bin), launcher_environment.get("PATH", "")]
    )
    launcher_environment["QS_BOUNDARY_PROBE_OUTPUT"] = str(probe_output)
    # Leave the superuser steps to their own paths; the probe only needs the
    # environment check, the settings import and the WSGI import.
    launcher_environment["QS_RUNTIME_DB_PASSWORD"] = ""
    for variable in (
        "DJANGO_SUPERUSER_USERNAME",
        "DJANGO_SUPERUSER_EMAIL",
        "DJANGO_SUPERUSER_PASSWORD",
    ):
        launcher_environment.pop(variable, None)
    launcher_environment["DATABASE_URL"] = _PROBE_DATABASE_URL
    launcher_environment["DATABASE_PUBLIC_URL"] = _PROBE_DATABASE_URL
    launcher_environment["QS_BACKUPS_DB_URL"] = (
        "postgresql://backup-sentinel@example.invalid/backup"
    )
    launcher_environment["QS_BACKUPS_SOURCE_DB_URL"] = (
        "postgresql://source-sentinel@example.invalid/source"
    )
    launcher_environment["QS_RUNTIME_DB_URL"] = _PROBE_DATABASE_URL

    result = subprocess.run(
        ["bash", "start.sh"],
        cwd=project,
        env=launcher_environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    launcher_output = f"{result.stdout}\n{result.stderr}"
    _require(
        result.returncode == 0,
        "the generated start.sh did not reach Gunicorn:\n" + launcher_output,
    )
    _require_serving_environment(probe_output.read_text(encoding="utf-8"))


def _assert_serving_credential_boundary(
    project: Path,
    environment: dict[str, str],
) -> None:
    """Prove a serving worker refuses inherited and dotenv credentials."""
    (project / ".env").write_text(
        f"DATABASE_URL={_PROBE_DATABASE_URL}\n",
        encoding="utf-8",
    )

    inherited = _run_credential_boundary_probe(
        project,
        environment,
        serving=True,
        maintenance_job="inherited-job-label",
        database_in_environment=True,
    )
    inherited_output = f"{inherited.stdout}\n{inherited.stderr}"
    _require(
        inherited.returncode != 0,
        "a serving worker resolved an inherited maintenance credential:\n" + inherited_output,
    )
    _require(
        "serving web service" in inherited_output and "QS_MAINTENANCE_JOB" in inherited_output,
        "the serving credential refusal did not name the inherited job label:\n" + inherited_output,
    )

    dotenv_only = _run_credential_boundary_probe(
        project,
        environment,
        serving=True,
        maintenance_job="inherited-job-label",
        database_in_environment=False,
    )
    dotenv_output = f"{dotenv_only.stdout}\n{dotenv_only.stderr}"
    _require(
        dotenv_only.returncode != 0,
        "a serving worker resolved a dotenv maintenance credential:\n" + dotenv_output,
    )
    _require(
        "serving web service" in dotenv_output,
        "the dotenv refusal did not name the serving boundary:\n" + dotenv_output,
    )

    operator = _run_credential_boundary_probe(
        project,
        environment,
        serving=False,
        maintenance_job="generated-boundary-probe",
        database_in_environment=False,
    )
    operator_output = f"{operator.stdout}\n{operator.stderr}"
    _require(
        operator.returncode == 0,
        "a separate operator process could not resolve the maintenance "
        "credential:\n" + operator_output,
    )
    _require(
        "resolved: DATABASE_URL" in operator_output,
        "the separate operator job did not resolve the dotenv database URL:\n" + operator_output,
    )


def _run_deploy_check(project: Path, environment: dict[str, str]) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, "manage.py", "check", "--deploy"],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return result.returncode, f"{result.stdout}\n{result.stderr}"


def _deploy_warning_ids(output: str) -> set[str]:
    return set(_WARNING_LINE.findall(output))


def _assert_proxy_header_cell(
    project: Path, environment: dict[str, str], *, expected_trusted: bool
) -> None:
    probe = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "from importlib import import_module; "
                f"settings = import_module('{PACKAGE}.settings.production'); "
                "print(repr(settings.SECURE_PROXY_SSL_HEADER)); "
                "print(repr(settings.USE_X_FORWARDED_FOR))"
            ),
        ],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    _require(
        probe.returncode == 0,
        "generated production settings failed an isolated import probe:\n"
        f"stdout:\n{probe.stdout}\nstderr:\n{probe.stderr}",
    )
    header_line, _, forwarding_line = probe.stdout.strip().partition("\n")
    header = ast.literal_eval(header_line)
    expected_header = _PROXY_HEADER_EXPECTED if expected_trusted else None
    _require(
        header == expected_header,
        "SECURE_PROXY_SSL_HEADER deploy posture is wrong: "
        f"expected {expected_header!r} with forwarding trust "
        f"{'enabled' if expected_trusted else 'disabled'}, got {header!r}",
    )
    _require(
        forwarding_line == ("True" if expected_trusted else "False"),
        f"USE_X_FORWARDED_FOR cell did not take effect: got {forwarding_line!r}",
    )


def main() -> int:
    previous_skip = os.environ.get("QS_SKIP_POETRY_LOCK")
    os.environ["QS_SKIP_POETRY_LOCK"] = "1"
    try:
        with tempfile.TemporaryDirectory(prefix="quickscale-deploy-posture-") as temp_name:
            root = Path(temp_name)
            project = _generate_project(root)
            shim_dir = _install_dj_database_url_shim(root)
            boundary_environment = _cell_environment(
                project,
                shim_dir,
                use_x_forwarded_for="True",
            )
            _assert_launcher_marks_the_server(project, boundary_environment)
            print("✓ Generated start.sh marks its Gunicorn process as serving")
            _assert_serving_credential_boundary(project, boundary_environment)
            print("✓ Generated serving worker refuses inherited and dotenv credentials")
            for cell_name, use_x_forwarded_for in FORWARDING_CELLS:
                environment = _cell_environment(
                    project, shim_dir, use_x_forwarded_for=use_x_forwarded_for
                )
                returncode, output = _run_deploy_check(project, environment)
                _require(
                    returncode == 0,
                    f"[{cell_name}] manage.py check --deploy exited {returncode}:\n{output}",
                )
                warning_ids = _deploy_warning_ids(output)
                _require(
                    not ("WARNINGS:" in output and not warning_ids),
                    f"[{cell_name}] deploy-check warnings were reported in an "
                    f"unrecognized format, so the baseline cannot be trusted:\n{output}",
                )
                unexpected = sorted(warning_ids - ALLOWED_DEPLOY_WARNINGS)
                _require(
                    not unexpected,
                    f"[{cell_name}] new Django deploy warning(s) {unexpected}:\n{output}",
                )
                _assert_proxy_header_cell(
                    project,
                    environment,
                    expected_trusted=use_x_forwarded_for == "True",
                )
                print(
                    "✓ Generated deploy posture clean in the "
                    f"{cell_name} cell (USE_X_FORWARDED_FOR={use_x_forwarded_for})"
                )
        print("✓ Generated-project deploy posture is clean in both forwarding cells")
        return 0
    except (
        DeployPostureError,
        OSError,
        SyntaxError,
        subprocess.SubprocessError,
        ValueError,
    ) as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 1
    finally:
        if previous_skip is None:
            os.environ.pop("QS_SKIP_POETRY_LOCK", None)
        else:
            os.environ["QS_SKIP_POETRY_LOCK"] = previous_skip


if __name__ == "__main__":
    raise SystemExit(main())
