"""Hermetic PATH-shim tests for the PostgreSQL provisioning contract."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts/provision_ci_postgres.sh"
ISOLATION_HELPER = ROOT / "scripts/test_isolation_conformance.sh"


def _invoke_environment(env: dict[str, str] | None = None) -> dict[str, str]:
    variables = os.environ.copy()
    # The suite is also run inside the restricted local-CI lease. Each case
    # must start with an intentionally independent lifecycle environment so a
    # parent lease cannot alter its missing-client, hosted, or fake-Docker
    # boundary assertions.
    for key in (
        "_QS_POSTGRES_LEASE",
        "_QS_POSTGRES_LEASE_TOKEN",
        "_QS_POSTGRES_LEASE_VALIDATED",
        "_QS_POSTGRES_PROFILE",
        "PGHOST",
        "PGPORT",
        "PGUSER",
        "_QS_PROVISION_SCOPE",
        # Hosted-runner markers; cases that model GitHub set them explicitly.
        "GITHUB_ACTIONS",
        "RUNNER_TEMP",
        "GITHUB_ENV",
        "GITHUB_PATH",
        "GITHUB_RUN_ID",
    ):
        variables.pop(key, None)
    for key in tuple(variables):
        if (key.startswith("QS_") and "_DB_" in key) or key == "QS_ALLOW_BYPASSRLS":
            variables.pop(key, None)
    variables.update({"PYTHON": sys.executable, "PYTHONPATH": str(ROOT / "quickscale_core/src")})
    if env:
        variables.update(env)
    return variables


def invoke(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["/bin/bash", str(HELPER), *args],
        cwd=ROOT,
        env=_invoke_environment(env),
        text=True,
        capture_output=True,
        check=False,
    )


def spawn(*args: str, env: dict[str, str] | None = None) -> subprocess.Popen[str]:
    return subprocess.Popen(
        ["/bin/bash", str(HELPER), *args],
        cwd=ROOT,
        env=_invoke_environment(env),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def executable(path: Path, body: str) -> None:
    path.write_text(f"#!/usr/bin/env bash\nset -eu\n{body}\n")
    path.chmod(stat.S_IRUSR | stat.S_IWUSR | stat.S_IXUSR)


def fake_local_lifecycle_tools(tmp_path: Path) -> tuple[Path, Path]:
    tools = tmp_path / "tools"
    tools.mkdir()
    docker_log = tmp_path / "docker.log"
    image_id = "a" * 64
    executable(
        tools / "docker",
        f'''printf "%s\\n" "$*" >> "{docker_log}"
case " $* " in
  *" image inspect "*) echo "sha256:{image_id}" ;;
  *" create "*) echo "container-id" ;;
  *" port "*) echo "127.0.0.1:55432" ;;
  *"Config.Labels"*) echo "quickscale|integration|${{_QS_PROVISION_SCOPE}}" ;;
  *" inspect --type container "*) echo "sha256:{image_id}" ;;
esac''',
    )
    for tool in ("pg_dump", "pg_restore"):
        executable(tools / tool, f'echo "{tool} (PostgreSQL) 18.1"')
    executable(
        tools / "psql",
        """if [[ " $* " == *" --version "* ]]; then
  echo "psql (PostgreSQL) 18.1"
elif [[ " $* " == *" -At "* && " $* " == *" role_name=quickscale_test_role "* ]]; then
  echo "t|t|f|f|f|f"
elif [[ " $* " == *" -At "* && " $* " == *" role_name=quickscale_bypassrls_test_role "* ]]; then
  echo "t|t|f|t|f|f"
elif [[ " $* " == *" -At "* && " $* " == *" inner_role="* ]]; then
  cat >/dev/null
  echo "f|f|f|f|f|f"
elif [[ " $* " == *" current_setting("* ]]; then
  echo "180000"
fi""",
    )
    return tools, docker_log


@pytest.mark.parametrize(
    ("command", "expected_status"),
    [(["/bin/true"], 0), (["/bin/bash", "-c", "exit 37"], 37)],
    ids=["success", "failure"],
)
def test_immediate_children_preserve_status_and_cleanup(
    tmp_path: Path, command: list[str], expected_status: int
) -> None:
    tools, docker_log = fake_local_lifecycle_tools(tmp_path)
    obsolete_record = tmp_path / "obsolete-record.json"
    obsolete_record_environment = {
        "_QS_PROVISION_" + "LIFECYCLE_RECORD": str(obsolete_record),
        "QUICKSCALE_POSTGRES_" + "LIFECYCLE_RECORD": str(obsolete_record),
    }
    ps_count = tmp_path / "ps-count"
    executable(
        tools / "ps",
        f'''count=0
if [[ -f "{ps_count}" ]]; then count=$(<"{ps_count}"); fi
count=$((count + 1))
printf "%s" "$count" > "{ps_count}"
if [[ "$count" -eq 1 ]]; then
  echo "424242"
  exit 0
fi
for _attempt in {{1..1000}}; do
  if [[ ! -r "/proc/$4/stat" ]]; then break; fi
  read -r _pid _command state _rest < "/proc/$4/stat"
  [[ "$state" == Z ]] && break
  /bin/sleep 0.01
done
exit 1''',
    )

    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        *command,
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": f"immediate_{expected_status}",
            **obsolete_record_environment,
        },
    )

    assert result.returncode == expected_status, result.stderr
    assert "cannot verify the process group of a live child" not in result.stderr
    assert any("rm -f container-id" in call for call in docker_log.read_text().splitlines())
    assert not any(path.name.startswith("quickscale-postgres.") for path in tmp_path.iterdir())
    assert not obsolete_record.exists()
    assert "LIFECYCLE_" + "RECORD=" not in result.stderr


def test_local_lease_security_does_not_leak_restrictive_umask_to_child(
    tmp_path: Path,
) -> None:
    """Lease permissions stay private without making generated files unreadable."""
    tools, _ = fake_local_lifecycle_tools(tmp_path)
    expected_umask = subprocess.run(
        ["/bin/bash", "-c", "umask"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "/bin/bash",
        "-c",
        "umask",
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "umask_child",
        },
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == expected_umask


def test_local_run_exports_the_tooling_backups_view(tmp_path: Path) -> None:
    """_QS_BACKUPS_DB_* mirrors the product mapping for repo tooling."""
    tools, _ = fake_local_lifecycle_tools(tmp_path)
    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "/usr/bin/env",
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "tooling_view",
        },
    )

    assert result.returncode == 0, result.stderr
    lines = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    assert lines["_QS_BACKUPS_DB_HOST"] == lines["QS_BACKUPS_DB_HOST"]
    assert lines["_QS_BACKUPS_DB_NAME"] == lines["QS_BACKUPS_DB_NAME"]


def test_live_child_probe_failure_still_fails_distinct_group_verification(
    tmp_path: Path,
) -> None:
    tools, docker_log = fake_local_lifecycle_tools(tmp_path)
    ps_count = tmp_path / "ps-count"
    ps_calls = tmp_path / "ps-calls"
    executable(
        tools / "ps",
        f'''count=0
if [[ -f "{ps_count}" ]]; then count=$(<"{ps_count}"); fi
count=$((count + 1))
printf "%s" "$count" > "{ps_count}"
printf "%s\\n" "$*" >> "{ps_calls}"
if [[ "$count" -eq 1 ]]; then
  echo "424242"
  exit 0
fi
kill -PIPE "$4"
exit 1''',
    )

    started = time.monotonic()
    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "/bin/sleep",
        "10",
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "live_probe",
        },
    )

    assert result.returncode == 1
    assert time.monotonic() - started < 5
    assert "cannot verify the process group of a live child" in result.stderr
    assert any("rm -f container-id" in call for call in docker_log.read_text().splitlines())
    calls = ps_calls.read_text().splitlines()
    assert len(calls) == 2
    assert calls[0].startswith("-o pgid= -p ")
    assert calls[1].startswith("-o pgid=,sid= -p ")


def test_active_child_probe_race_preserves_explicit_high_normal_exit(tmp_path: Path) -> None:
    """A failed identity probe does not reinterpret explicit exit 200 as a signal."""
    tools, docker_log = fake_local_lifecycle_tools(tmp_path)
    release_child = tmp_path / "release-child"
    ps_count = tmp_path / "ps-count"
    executable(
        tools / "ps",
        f'''count=0
if [[ -f "{ps_count}" ]]; then count=$(<"{ps_count}"); fi
count=$((count + 1))
printf "%s" "$count" > "{ps_count}"
if [[ "$count" -eq 1 ]]; then
  echo "424242"
  exit 0
fi
: > "{release_child}"
for _attempt in {{1..100}}; do
  if [[ ! -r "/proc/$4/stat" ]]; then break; fi
  read -r _pid _command state _rest < "/proc/$4/stat"
  [[ "$state" == Z ]] && break
  /bin/sleep 0.01
done
exit 1''',
    )

    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "/bin/bash",
        "-c",
        f'while [[ ! -f "{release_child}" ]]; do /bin/sleep 0.01; done; exit 200',
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "high_normal_exit",
        },
    )

    assert result.returncode == 200, result.stderr
    assert "cannot verify the process group of a live child" not in result.stderr
    assert any("rm -f container-id" in call for call in docker_log.read_text().splitlines())
    assert not any(path.name.startswith("quickscale-postgres.") for path in tmp_path.iterdir())


def test_verified_child_signal_preserves_signal_status_and_cleanup(tmp_path: Path) -> None:
    """The supervisor reports an actual child signal without flattening its status."""
    tools, docker_log = fake_local_lifecycle_tools(tmp_path)
    release_child = tmp_path / "release-child"
    ps_count = tmp_path / "ps-count"
    executable(
        tools / "ps",
        f'''count=0
if [[ -f "{ps_count}" ]]; then count=$(<"{ps_count}"); fi
count=$((count + 1))
printf "%s" "$count" > "{ps_count}"
/usr/bin/ps "$@"
if [[ "$count" -eq 2 ]]; then : > "{release_child}"; fi''',
    )

    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "/bin/bash",
        "-c",
        f'while [[ ! -f "{release_child}" ]]; do /bin/sleep 0.01; done; kill -KILL $$',
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "verified_signal",
        },
    )

    assert result.returncode == 128 + signal.SIGKILL, result.stderr
    assert "cannot verify the process group of a live child" not in result.stderr
    assert any("rm -f container-id" in call for call in docker_log.read_text().splitlines())
    assert not any(path.name.startswith("quickscale-postgres.") for path in tmp_path.iterdir())


@pytest.mark.parametrize(
    ("signal_number", "signal_name", "expected_status"),
    [
        (signal.SIGHUP, "HUP", 129),
        (signal.SIGINT, "INT", 130),
        (signal.SIGTERM, "TERM", 143),
    ],
)
def test_pre_readiness_signal_reaps_child_group_and_preserves_status(
    tmp_path: Path,
    signal_number: signal.Signals,
    signal_name: str,
    expected_status: int,
) -> None:
    tools, docker_log = fake_local_lifecycle_tools(tmp_path)
    probe_started = tmp_path / "probe-started"
    release_probe = tmp_path / "release-probe"
    ps_count = tmp_path / "ps-count"
    executable(
        tools / "ps",
        f'''count=0
if [[ -f "{ps_count}" ]]; then count=$(<"{ps_count}"); fi
count=$((count + 1))
printf "%s" "$count" > "{ps_count}"
if [[ "$count" -eq 2 ]]; then
  : > "{probe_started}"
  while [[ ! -f "{release_probe}" ]]; do /bin/sleep 0.01; done
fi
exec /usr/bin/ps "$@"''',
    )
    descendant_pid_file = tmp_path / "descendant.pid"
    process = spawn(
        "run",
        "--profile",
        "restricted",
        "--",
        "/bin/bash",
        "-c",
        (
            'trap \'kill "$descendant" 2>/dev/null; '
            f'wait "$descendant" 2>/dev/null; exit {expected_status}\' {signal_name}; '
            f"sleep 120 & descendant=$!; printf '%s\\n' \"$descendant\" > {descendant_pid_file!s}; "
            'wait "$descendant"'
        ),
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": f"signal_barrier_{signal_name.lower()}",
        },
    )
    try:
        # The registered script suite runs this under a saturated xdist pool.
        # Keep the child alive and allow process-start scheduling headroom while
        # retaining a hard bound for a genuinely missing ownership probe.
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if probe_started.exists() and descendant_pid_file.exists():
                break
            time.sleep(0.05)
        assert probe_started.exists(), "child-group probe did not reach its deterministic barrier"
        assert descendant_pid_file.exists(), (
            "child descendant did not start before the probe barrier"
        )
        descendant_pid = int(descendant_pid_file.read_text())
        process_group = os.getpgid(descendant_pid)
        process.send_signal(signal_number)
        release_probe.touch()
        stdout, stderr = process.communicate(timeout=30)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == expected_status, stderr
    assert stdout == ""
    assert subprocess.run(["kill", "-0", str(descendant_pid)], check=False).returncode != 0
    process_table = subprocess.run(
        ["ps", "-eo", "pid=,pgid=,stat="], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert not any(
        fields[1] == str(process_group) and not fields[2].startswith("Z")
        for line in process_table
        if (fields := line.split()) and len(fields) >= 3
    )
    assert any("rm -f container-id" in call for call in docker_log.read_text().splitlines())
    assert not any(path.name.startswith("quickscale-postgres.") for path in tmp_path.iterdir())
    assert "LIFECYCLE_" + "RECORD=" not in stderr


@pytest.mark.parametrize(
    ("profile", "variable", "expected_value", "consumer"),
    [
        (
            "restricted",
            "QS_ANALYTICS_DB_NAME",
            "test_qs_restricted_reused_analytics",
            ROOT / "scripts/test_integration.sh",
        ),
        (
            "isolation",
            "QS_ORGS_DB_NAME",
            "test_qs_isolation_reused_orgs",
            ROOT / "scripts/test_isolation_conformance.sh",
        ),
    ],
    ids=["restricted", "isolation"],
)
def test_reused_local_lease_corrects_profile_environment_and_consumers_reject_repoisoning(
    tmp_path: Path,
    profile: str,
    variable: str,
    expected_value: str,
    consumer: Path,
) -> None:
    tools, _ = fake_local_lifecycle_tools(tmp_path)
    variable_prefix = variable.removesuffix("_NAME")
    corrected = invoke(
        "run",
        "--profile",
        profile,
        "--",
        "/usr/bin/env",
        f"{variable}=poisoned_database",
        f"{variable_prefix}_USER=poisoned_user",
        f"{variable_prefix}_HOST=poisoned.example.invalid",
        f"{variable_prefix}_PORT=1",
        "QS_ALLOW_BYPASSRLS=1",
        "/bin/bash",
        str(HELPER),
        "run",
        "--profile",
        profile,
        "--",
        "/bin/bash",
        "-c",
        (
            f'printf "%s|%s|%s|%s|%s" "${{{variable}}}" '
            f'"${{{variable_prefix}_USER}}" "${{{variable_prefix}_HOST}}" '
            f'"${{{variable_prefix}_PORT}}" "$QS_ALLOW_BYPASSRLS"'
        ),
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "reused",
        },
    )
    assert corrected.returncode == 0, corrected.stderr
    assert corrected.stdout.endswith(f"{expected_value}|quickscale_test_role|localhost|55432|0")
    assert "poisoned" not in corrected.stdout

    rejected = invoke(
        "run",
        "--profile",
        profile,
        "--",
        "/usr/bin/env",
        f"{variable}=repoisoned_database",
        "QS_ALLOW_BYPASSRLS=1",
        "/bin/bash",
        str(consumer),
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "rejected",
        },
    )
    assert rejected.returncode != 0
    assert f"{variable} does not match the validated PostgreSQL profile" in rejected.stderr

    bypass_rejected = invoke(
        "run",
        "--profile",
        profile,
        "--",
        "/usr/bin/env",
        "QS_ALLOW_BYPASSRLS=1",
        "/bin/bash",
        str(consumer),
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "bypass_rejected",
        },
    )
    assert bypass_rejected.returncode != 0
    assert (
        "QS_ALLOW_BYPASSRLS does not match the validated PostgreSQL profile"
        in bypass_rejected.stderr
    )


def _authoritative_modules(python: str = sys.executable) -> list[str]:
    """Return the validated discovery roster the generic projections follow."""
    shim = ROOT / "quickscale_core/src/quickscale_core/contracts/module_discovery.py"
    result = subprocess.run(
        [python, str(shim), "--list-modules"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.splitlines()


def test_describe_is_pure_and_binds_discovery_once(tmp_path: Path) -> None:
    result = invoke(
        "describe",
        "--profile",
        "restricted",
        "--format",
        "json",
        env={"TMPDIR": str(tmp_path)},
    )
    assert result.returncode == 0, result.stderr
    description = json.loads(result.stdout)
    modules = description["discovery"]["modules"]
    assert modules == _authoritative_modules()
    assert description["discovery"]["command"][-1] == "--list-modules"
    assert [item["key"] for item in description["databases"]] == ["smoke", *modules]
    assert not list(tmp_path.iterdir())


def test_describe_uses_sibling_catalog_without_importable_package(
    tmp_path: Path,
) -> None:
    """Direct-file discovery still recognizes repository placeholders."""
    python_no_site = tmp_path / "python-no-site"
    executable(python_no_site, f'exec {sys.executable} -S "$@"')

    result = invoke(
        "describe",
        "--profile",
        "restricted",
        "--format",
        "json",
        env={"PYTHON": str(python_no_site), "PYTHONPATH": ""},
    )

    assert result.returncode == 0, result.stderr
    modules = json.loads(result.stdout)["discovery"]["modules"]
    assert modules == _authoritative_modules(str(python_no_site))
    assert "teams" not in modules


def _assert_backups_profile_contract(data: dict[str, Any]) -> None:
    assert [entry["key"] for entry in data["databases"]] == ["backups"]
    assert set(data["environment"]) == {
        "QS_BACKUPS_DB_" + suffix for suffix in ("NAME", "USER", "HOST", "PORT")
    }


def _assert_client_only_profile_contract(data: dict[str, Any]) -> None:
    assert data["databases"] == [] and data["environment"] == {}


def _assert_module_profile_contract(profile: str, data: dict[str, Any]) -> None:
    modules = data["discovery"]["modules"]
    expected = ["smoke", *modules]
    if profile == "isolation":
        expected = [key for key in expected if key != "backups"]
    assert [entry["key"] for entry in data["databases"]] == expected
    if profile == "isolation":
        mapped = sorted(
            {
                key.removeprefix("QS_").split("_DB_", 1)[0].lower()
                for key in data["environment"]
                if key.startswith("QS_") and "_DB_" in key
            }
        )
        # The mapping covers exactly the suites the isolation gate runs:
        # orgs' conformance gate plus every module that ships an RLS
        # boundary suite (rule 37 discovery, so social is enrolled).
        rls_suite_modules = sorted(
            path.parent.parent.name
            for path in (ROOT / "quickscale_modules").glob("*/tests/test_rls_boundary.py")
        )
        assert mapped == sorted({"orgs", *rls_suite_modules})
        assert "social" in mapped
        assert "backups" not in mapped
    else:
        mapped = [entry["module"] for entry in data["databases"] if entry["module"]]
    assert set(data["environment"]) == {
        f"QS_{module.upper()}_DB_{suffix}"
        for module in mapped
        for suffix in ("NAME", "USER", "HOST", "PORT")
    } | {"QS_ALLOW_BYPASSRLS"}


def _assert_profile_role_contract(profile: str, data: dict[str, Any]) -> None:
    if profile == "bypassrls":
        assert data["role"]["name"] == "quickscale_bypassrls_test_role"
        assert data["environment"]["QS_ALLOW_BYPASSRLS"] == "1"
    elif profile in {"restricted", "isolation"}:
        assert data["role"]["name"] == "quickscale_test_role"
        assert data["environment"]["QS_ALLOW_BYPASSRLS"] == "0"


@pytest.mark.parametrize(
    "profile", ["backups", "restricted", "isolation", "bypassrls", "client-only"]
)
def test_all_profiles_have_exact_database_and_environment_contract(profile: str) -> None:
    result = invoke(
        "describe",
        "--profile",
        profile,
        "--format",
        "json",
        env={"_QS_PROVISION_HOSTED": "1"},
    )
    assert result.returncode == 0, result.stderr
    data = json.loads(result.stdout)
    if profile == "backups":
        _assert_backups_profile_contract(data)
    elif profile == "client-only":
        _assert_client_only_profile_contract(data)
    else:
        _assert_module_profile_contract(profile, data)
    _assert_profile_role_contract(profile, data)


def test_profile_descriptions_are_complete_source_bindings() -> None:
    """Every hosted profile exposes all facts consumed by workflow callers."""
    expected_modules = _authoritative_modules()
    for profile in ("backups", "restricted", "isolation", "bypassrls", "client-only"):
        result = invoke(
            "describe",
            "--profile",
            profile,
            "--format",
            "json",
            env={"_QS_PROVISION_HOSTED": "1"},
        )
        assert result.returncode == 0, result.stderr
        data = json.loads(result.stdout)
        assert data["profile"] == profile
        assert data["discovery"]["modules"] == expected_modules
        if profile == "client-only":
            assert data["databases"] == []
            assert data["environment"] == {}
        else:
            assert data["databases"]
            assert data["role"]["flags"]


def test_local_profile_names_are_qualified_and_disjoint() -> None:
    restricted = invoke(
        "describe",
        "--profile",
        "restricted",
        "--format",
        "json",
        env={"_QS_PROVISION_SCOPE": "alpha"},
    )
    bypass = invoke(
        "describe",
        "--profile",
        "bypassrls",
        "--format",
        "json",
        env={"_QS_PROVISION_SCOPE": "beta"},
    )
    assert restricted.returncode == bypass.returncode == 0
    left = {entry["name"] for entry in json.loads(restricted.stdout)["databases"]}
    right = {entry["name"] for entry in json.loads(bypass.stdout)["databases"]}
    assert all("restricted_alpha" in name for name in left)
    assert all("bypassrls_beta" in name for name in right)
    assert left.isdisjoint(right)


def test_discovery_failure_empty_unsafe_duplicate_and_drift_fail_closed(tmp_path: Path) -> None:
    cases = {
        "failure": "exit 7",
        "empty": "exit 0",
        "unsafe": "printf 'analytics\\nnot-safe!\\n'",
        "duplicate": "printf 'analytics\\nanalytics\\n'",
        "unsorted": "printf 'auth\\nanalytics\\n'",
    }
    for name, body in cases.items():
        shim = tmp_path / name
        executable(shim, body)
        result = invoke(
            "describe",
            "--profile",
            "restricted",
            "--format",
            "json",
            env={"PYTHON": str(shim)},
        )
        assert result.returncode != 0, name


def test_discovery_accepts_an_approved_extra_module(tmp_path: Path) -> None:
    """The validated roster owns the count; provisioning adds no second count."""
    modules = [
        "analytics",
        "auth",
        "backups",
        "billing",
        "blog",
        "crm",
        "forms",
        "listings",
        "notifications",
        "orgs",
        "reports",
        "social",
        "storage",
    ]
    shim = tmp_path / "extra-member"
    executable(shim, "printf '%s\\n' " + " ".join(modules))
    result = invoke(
        "describe",
        "--profile",
        "restricted",
        "--format",
        "json",
        env={"PYTHON": str(shim)},
    )
    assert result.returncode == 0, result.stderr
    description = json.loads(result.stdout)
    assert description["discovery"]["modules"] == modules
    assert [item["key"] for item in description["databases"]] == ["smoke", *modules]


def test_discovery_accepts_an_approved_extra_module_through_the_real_shim(
    tmp_path: Path,
) -> None:
    """A copied real shim with an approved thirteenth module drives provisioning."""
    root = tmp_path / "repo"
    helper = root / "scripts/provision_ci_postgres.sh"
    helper.parent.mkdir(parents=True)
    shutil.copy2(HELPER, helper)
    shim = root / "quickscale_core/src/quickscale_core/contracts/module_discovery.py"
    shim.parent.mkdir(parents=True)
    shutil.copy2(
        ROOT / "quickscale_core/src/quickscale_core/contracts/module_discovery.py",
        shim,
    )
    modules = [
        "analytics",
        "auth",
        "backups",
        "billing",
        "blog",
        "crm",
        "forms",
        "listings",
        "notifications",
        "orgs",
        "reports",
        "social",
        "storage",
    ]
    shim.write_text(
        re.sub(
            r"AUTHORITATIVE_MODULE_COUNT: Final\[int\] = \d+",
            f"AUTHORITATIVE_MODULE_COUNT: Final[int] = {len(modules)}",
            shim.read_text(),
        )
    )
    # A self-contained catalog declaring exactly the fixture roster: the
    # no-site interpreter below cannot resolve the parent checkout's
    # editable install, so the copied shim must use this catalog.
    entries = ",\n".join(f'    ModuleCatalogEntry(name="{name}")' for name in modules)
    (shim.parent / "module_catalog.py").write_text(
        "from dataclasses import dataclass\n\n\n"
        "@dataclass(frozen=True)\n"
        "class ModuleCatalogEntry:\n"
        '    name: str\n    description: str = ""\n    ready: bool = True\n'
        "    experimental: bool = False\n\n\n"
        f"MODULE_CATALOG = (\n{entries},\n)\n"
    )
    python_no_site = tmp_path / "python-no-site"
    executable(python_no_site, f'exec {sys.executable} -S "$@"')
    for name in modules:
        module_dir = root / "quickscale_modules" / name
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(f"name: {name}\n")

    def describe() -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["/bin/bash", str(helper), "describe", "--profile", "restricted", "--format", "json"],
            cwd=root,
            env=_invoke_environment({"PYTHON": str(python_no_site), "PYTHONPATH": ""}),
            text=True,
            capture_output=True,
            check=False,
        )

    accepted = describe()
    assert accepted.returncode == 0, accepted.stderr
    assert json.loads(accepted.stdout)["discovery"]["modules"] == modules

    shutil.rmtree(root / "quickscale_modules" / "reports")
    missing = describe()
    assert missing.returncode != 0, missing.stdout + missing.stderr


def test_describe_rejects_an_absent_module_workspace(tmp_path: Path) -> None:
    """A missing source workspace fails closed instead of using the fallback."""
    root = tmp_path / "repo"
    helper = root / "scripts/provision_ci_postgres.sh"
    helper.parent.mkdir(parents=True)
    shutil.copy2(HELPER, helper)
    shim_path = root / "quickscale_core/src/quickscale_core/contracts/module_discovery.py"
    shim_path.parent.mkdir(parents=True)
    shutil.copy2(
        ROOT / "quickscale_core/src/quickscale_core/contracts/module_discovery.py",
        shim_path,
    )
    shim = tmp_path / "list-modules"
    executable(shim, "printf 'analytics\\nauth\\n'")
    result = subprocess.run(
        ["/bin/bash", str(helper), "describe", "--profile", "restricted", "--format", "json"],
        cwd=root,
        env=_invoke_environment({"PYTHON": str(shim), "PYTHONPATH": ""}),
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "module workspace is absent" in result.stderr


@pytest.mark.parametrize(
    "variables",
    [{"PGHOST": "bad host"}, {"PGHOST": "bad\nhost"}, {"PGPORT": "0"}, {"PGPORT": "5432;"}],
)
def test_host_and_port_are_validated_before_mutation(variables: dict[str, str]) -> None:
    result = invoke("describe", "--profile", "restricted", "--format", "json", env=variables)
    assert result.returncode != 0


def test_local_never_installs_clients_and_requires_docker(tmp_path: Path) -> None:
    """The Docker prerequisite is checked after clients, without host fallbacks."""
    only_bash = tmp_path / "only-bash"
    only_bash.mkdir()
    (only_bash / "dirname").symlink_to("/usr/bin/dirname")
    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "true",
        env={"PATH": str(only_bash), "TMPDIR": str(tmp_path)},
    )
    assert result.returncode != 0 and "required PostgreSQL client" in result.stderr
    tools = tmp_path / "tools"
    tools.mkdir()
    # Keep this branch hermetic: the host has both Docker and apt-get, so a
    # PATH containing /usr/bin would turn a negative prerequisite test into a
    # real allocation or an installation attempt.  The client scripts use an
    # env-based shebang, while the helper needs dirname before it reaches its
    # Docker guard; expose only those utilities and the PostgreSQL shims.
    (tools / "bash").symlink_to("/bin/bash")
    (tools / "dirname").symlink_to("/usr/bin/dirname")
    for tool in ("psql", "pg_dump", "pg_restore"):
        executable(tools / tool, f'echo "{tool} (PostgreSQL) 18.1"')
    docker_log = tmp_path / "docker.log"
    apt_log = tmp_path / "apt-get.log"
    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "true",
        env={
            "PATH": str(tools),
            "TMPDIR": str(tmp_path),
            "_QS_DOCKER_LOG": str(docker_log),
            "_QS_APT_LOG": str(apt_log),
        },
    )
    assert result.returncode != 0
    assert result.stderr == "ERROR: Docker is required for local PostgreSQL\n"
    assert not docker_log.exists()
    assert not apt_log.exists()
    assert not any(path.name.startswith("quickscale-postgres.") for path in tmp_path.iterdir())


def test_hosted_setup_is_github_only_and_client_only_writes_lease(tmp_path: Path) -> None:
    outside = invoke("hosted-setup", "--profile", "client-only", env={"RUNNER_TEMP": str(tmp_path)})
    assert outside.returncode != 0 and "GitHub-only" in outside.stderr
    tools = tmp_path / "tools"
    tools.mkdir()
    for tool in ("psql", "pg_dump", "pg_restore"):
        executable(tools / tool, f'echo "{tool} (PostgreSQL) 18.2"')
    github_env = tmp_path / "GITHUB_ENV"
    result = invoke(
        "hosted-setup",
        "--profile",
        "client-only",
        env={
            "GITHUB_ACTIONS": "true",
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_ENV": str(github_env),
            "PATH": f"{tools}:/usr/bin",
        },
    )
    assert result.returncode == 0, result.stderr
    lines = github_env.read_text().splitlines()
    assert any(line.startswith("_QS_POSTGRES_LEASE=") for line in lines)
    assert any(line.startswith("_QS_POSTGRES_LEASE_TOKEN=") for line in lines)
    assert "_QS_PROVISION_HOSTED=1" in lines
    assert "_QS_POSTGRES_PROFILE=client-only" in lines
    token = next(
        line.split("=", 1)[1] for line in lines if line.startswith("_QS_POSTGRES_LEASE_TOKEN=")
    )
    assert f"_QS_POSTGRES_LEASE_VALIDATED={token}" in lines
    lease_dirs = [
        path for path in tmp_path.iterdir() if path.name.startswith("quickscale-postgres.")
    ]
    assert len(lease_dirs) == 1
    assert lease_dirs[0].stat().st_mode & 0o777 == 0o700
    assert (lease_dirs[0] / "lease").stat().st_mode & 0o777 == 0o600


def test_hosted_bypassrls_setup_keeps_authorization_step_scoped(tmp_path: Path) -> None:
    """Provisioning persists its role mapping, but not the privileged escape hatch."""
    tools, _ = fake_local_lifecycle_tools(tmp_path)
    github_env = tmp_path / "GITHUB_ENV"

    result = invoke(
        "hosted-setup",
        "--profile",
        "bypassrls",
        env={
            "GITHUB_ACTIONS": "true",
            "RUNNER_TEMP": str(tmp_path),
            "GITHUB_ENV": str(github_env),
            "PATH": f"{tools}:/usr/bin",
        },
    )

    assert result.returncode == 0, result.stderr
    lines = github_env.read_text().splitlines()
    assert "QS_ANALYTICS_DB_USER=quickscale_bypassrls_test_role" in lines
    assert not any(line.startswith("QS_ALLOW_BYPASSRLS=") for line in lines)
    assert any(line.startswith("_QS_POSTGRES_LEASE=") for line in lines)
    assert any(line.startswith("_QS_POSTGRES_LEASE_TOKEN=") for line in lines)
    assert "_QS_PROVISION_HOSTED=1" in lines
    assert "_QS_POSTGRES_PROFILE=bypassrls" in lines
    token = next(
        line.split("=", 1)[1] for line in lines if line.startswith("_QS_POSTGRES_LEASE_TOKEN=")
    )
    assert f"_QS_POSTGRES_LEASE_VALIDATED={token}" in lines


@pytest.mark.parametrize("kind", ["forged", "stale", "mismatched"])
def test_forged_stale_and_profile_mismatched_leases_fail_closed(tmp_path: Path, kind: str) -> None:
    directory = tmp_path / "lease-dir"
    directory.mkdir(mode=0o700)
    token = "a" * 64
    lease = directory / "lease"
    lease.write_text(
        "mode=local\nprofile=restricted\nendpoint_host=localhost\nendpoint_port=5432\n"
        "scope=scope\ncontainer_id=cid\nhelper_pid=99999999\ndescription_digest="
        + "d" * 64
        + "\n"
        + f"token={token}\n"
    )
    lease.chmod(0o600)
    supplied = {"_QS_POSTGRES_LEASE": str(lease), "_QS_POSTGRES_LEASE_TOKEN": token}
    if kind == "forged":
        supplied["_QS_POSTGRES_LEASE_TOKEN"] = "b" * 64
    elif kind == "mismatched":
        lease.write_text(lease.read_text().replace("profile=restricted", "profile=bypassrls"))
    result = invoke("run", "--profile", "restricted", "--", "true", env=supplied)
    assert result.returncode != 0
    assert any(word in result.stderr for word in ("forged", "stale", "mismatched"))


def test_equal_validation_markers_cannot_bypass_live_lease_validation(tmp_path: Path) -> None:
    token = "a" * 64
    environment = os.environ.copy()
    environment.pop("GITHUB_ACTIONS", None)
    environment.update(
        {
            "_QS_POSTGRES_LEASE": str(tmp_path / "missing-lease"),
            "_QS_POSTGRES_LEASE_TOKEN": token,
            "_QS_POSTGRES_LEASE_VALIDATED": token,
            "_QS_POSTGRES_PROFILE": "restricted",
        }
    )
    result = subprocess.run(
        ["/bin/bash", str(ROOT / "scripts/test_integration.sh")],
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "malformed or stale PostgreSQL lease" in result.stderr


def test_lease_description_digest_is_bound_to_current_profile(tmp_path: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    executable(tools / "docker", "echo 'quickscale|integration|scope'")
    directory = tmp_path / "lease-dir"
    directory.mkdir(mode=0o700)
    token = "a" * 64
    lease = directory / "lease"
    lease.write_text(
        "mode=local\nprofile=restricted\nendpoint_host=localhost\nendpoint_port=5432\n"
        f"scope=scope\ncontainer_id=cid\nhelper_pid={os.getpid()}\n"
        f"description_digest={'d' * 64}\ntoken={token}\n"
    )
    lease.chmod(0o600)
    result = invoke(
        "validate",
        "--profile",
        "restricted",
        env={
            "_QS_POSTGRES_LEASE": str(lease),
            "_QS_POSTGRES_LEASE_TOKEN": token,
            "_QS_PROVISION_SCOPE": "scope",
            "PATH": f"{tools}:/usr/bin",
        },
    )
    assert result.returncode != 0
    assert "description digest does not match" in result.stderr


def test_label_visible_before_id_return_is_cleaned_by_exact_scope(tmp_path: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    log = tmp_path / "docker.log"
    for tool in ("psql", "pg_dump", "pg_restore"):
        executable(tools / tool, f'echo "{tool} (PostgreSQL) 18.1"')
    image_id = "a" * 64
    executable(
        tools / "docker",
        f'''printf "%s\\n" "$*" >> "{log}"
case " $* " in
  *"image inspect"*) echo "sha256:{image_id}" ;;
  *" create "*) ;;
  *"ps -aq"*) ;;
esac''',
    )
    result = invoke(
        "run",
        "--profile",
        "restricted",
        "--",
        "true",
        env={
            "PATH": f"{tools}:/usr/bin",
            "TMPDIR": str(tmp_path),
            "_QS_PROVISION_SCOPE": "preid",
        },
    )
    assert result.returncode != 0
    calls = log.read_text().splitlines()
    assert any("create" in call for call in calls)
    assert any("ps -aq" in call and "com.quickscale.scope=preid" in call for call in calls)
    create_index = next(i for i, call in enumerate(calls) if "create" in call)
    cleanup_index = next(i for i, call in enumerate(calls) if "ps -aq" in call)
    assert create_index < cleanup_index


def test_roles_sql_and_safety_contracts_are_explicit() -> None:
    roles = (ROOT / "scripts/provision_test_roles.sh").read_text()
    helper = HELPER.read_text()
    assert "LOGIN CREATEDB NOINHERIT NOBYPASSRLS NOSUPERUSER NOCREATEROLE" in roles
    assert "NOBYPASSRLS NOINHERIT NOLOGIN NOSUPERUSER NOCREATEROLE" in roles
    assert "LOGIN CREATEDB BYPASSRLS NOINHERIT NOSUPERUSER NOCREATEROLE" in roles
    assert "ON_ERROR_STOP=1" in roles and "ON_ERROR_STOP=1" in helper
    assert "eval " not in helper and "source " not in helper
    assert "image-contract" in helper and "label=com.quickscale.scope" in helper
    assert "apt.postgresql.org" in helper and "postgresql-client-18" in helper
    assert "GITHUB_PATH" in helper
    assert "_QS_PROVISION_" + "LIFECYCLE_RECORD" not in helper
    assert "QUICKSCALE_POSTGRES_" + "LIFECYCLE_RECORD" not in helper
    assert "LIFECYCLE_" + "RECORD=" not in helper


def test_hyphenated_docker_container_name_remains_supported(tmp_path: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    executable(
        tools / "docker",
        r"""if [[ " $* " == *" -At "* ]]; then
  case " $* " in
    *"role_name=quickscale_test_role"*) echo "t|t|f|f|f|f" ;;
    *) echo "f|f|f|f|f|f" ;;
  esac
fi""",
    )
    environment = os.environ.copy()
    environment["PATH"] = f"{tools}:/usr/bin"
    result = subprocess.run(
        [
            "/bin/bash",
            str(ROOT / "scripts/provision_test_roles.sh"),
            "--docker",
            "--container",
            "quickscale-postgres-1",
        ],
        cwd=ROOT,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_make_local_lifecycle_keeps_hosted_callers_compatible() -> None:
    makefile = (ROOT / "Makefile").read_text()
    integration = (ROOT / "scripts/test_integration.sh").read_text()
    isolation = (ROOT / "scripts/test_isolation_conformance.sh").read_text()
    assert makefile.count('$${GITHUB_ACTIONS:-}" = "true') >= 3
    assert (
        "scripts/provision_ci_postgres.sh run --profile restricted -- "
        "scripts/check_ci_locally.sh --e2e"
    ) in makefile
    assert '[[ "${GITHUB_ACTIONS:-}" != true ]]' in integration
    assert '[[ "${GITHUB_ACTIONS:-}" != true ]]' in isolation


def _run_isolation_classifier(
    tmp_path: Path, testcase_names: tuple[str, ...]
) -> subprocess.CompletedProcess[str]:
    """Run the production isolation classifier against synthetic JUnit XML."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    tools = tmp_path / "tools"
    tools.mkdir()
    xml_cases = "".join(
        f'<testcase classname="synthetic" name="{name}">'
        '<skipped message="got empty parameter set [entry]"/>'
        "</testcase>"
        for name in testcase_names
    )
    xml = f'<testsuite name="synthetic">{xml_cases}</testsuite>'
    xml_literal = shlex.quote(xml)
    executable(
        tools / "poetry",
        f"""xml={xml_literal}
xml_file=""
for argument in "$@"; do
  case "$argument" in
    --junitxml=*) xml_file="${{argument#--junitxml=}}" ;;
  esac
done
printf '%s' "$xml" > "$xml_file"
""",
    )
    return subprocess.run(
        ["/bin/bash", str(ISOLATION_HELPER)],
        cwd=ROOT,
        env={
            "PATH": f"{tools}:/usr/bin",
            "GITHUB_ACTIONS": "true",
            "PYTHONPATH": str(ROOT / "quickscale_core/src"),
        },
        text=True,
        capture_output=True,
        check=False,
    )


def test_isolation_empty_parameter_skips_fail_closed(
    tmp_path: Path,
) -> None:
    """Even empty-parameter skips fail the zero-skip isolation gate."""
    clean = _run_isolation_classifier(tmp_path / "clean", ())
    assert clean.returncode == 0, clean.stdout + clean.stderr
    assert "No isolation tests skipped" in clean.stdout

    empty_parameter = _run_isolation_classifier(
        tmp_path / "empty-parameter",
        ("test_completed_remediation_child_is_enrolled[form-field]",),
    )
    assert empty_parameter.returncode != 0
    assert "Some isolation tests were skipped" in empty_parameter.stdout
    assert "test_completed_remediation_child_is_enrolled[form-field]" in empty_parameter.stdout
