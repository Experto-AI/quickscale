"""
End-to-end tests for QuickScale CLI development commands.

These tests verify the complete development workflow with real Docker containers:
1. Generate Django project
2. Start services with 'quickscale up'
3. Verify containers with 'quickscale ps'
4. Run Django commands with 'quickscale manage'
5. Access shell with 'quickscale shell'
6. View logs with 'quickscale logs'
7. Stop services with 'quickscale down'

Run with: pytest -m e2e
Note: Requires Docker to be running
"""

from collections.abc import Callable
import contextvars
import fcntl
import hashlib
import quickscale_cli.commands._types as _types
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from unittest.mock import Mock, call

import pytest
import yaml
from click.testing import CliRunner

from quickscale_cli.commands._runtime import _start_docker_impl
from quickscale_cli.main import cli
from quickscale_core.utils import git_tags as _git_tags
from quickscale_cli.utils._compose_start_lock import _owner_path
from quickscale_cli.utils.docker_utils import (
    ContainerStatus,
    DockerContainerStatusError,
    DockerComposePluginRequiredError,
    compose_project_name,
    get_container_status,
    get_docker_compose_command,
    is_port_available,
    wait_for_port_release,
)
from quickscale_core.generator import ProjectGenerator

# Bypass the apply command's destructive/remote confirmation gate so
# that E2E tests do not require interactive input for that prompt.
# Docker and migration steps still execute normally after bypass.

_types._AF5_DESTRUCTIVE_CONFIRM_BYPASS = True

# Capture the real seal-tag resolver before the CLI conftest autouse stub
# replaces it with a fixed SHA for update-unit hermeticity.
_REAL_RESOLVE_REMOTE_TAG = _git_tags.resolve_remote_tag


def _retain_e2e_resources() -> bool:
    """Return whether diagnostics intentionally retain Docker resources."""
    return os.environ.get("_QS_E2E_NO_CLEANUP", "0") == "1"


def _stage_module_split_refs(
    output_dir: Path, module_names: list[str]
) -> tuple[Path, dict[str, str]]:
    """Build a hermetic Git remote whose split refs hold current module bytes."""
    repo_root = Path(__file__).resolve().parents[2]
    artifact_repo = output_dir / "module-artifacts"
    artifact_repo.mkdir(parents=True, exist_ok=True)

    def git(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=artifact_repo,
            capture_output=True,
            text=True,
            check=True,
        )

    git("init", "--initial-branch=artifact-staging")
    git("config", "user.name", "QuickScale E2E")
    git("config", "user.email", "quickscale-e2e@example.invalid")

    split_refs: dict[str, str] = {}
    for module_name in module_names:
        for entry in artifact_repo.iterdir():
            if entry.name == ".git":
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
        shutil.copytree(
            repo_root / "quickscale_modules" / module_name,
            artifact_repo,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(
                "__pycache__",
                ".venv",
                "build",
                "dist",
                "*.egg-info",
                ".pytest_cache",
                "htmlcov",
                ".coverage*",
            ),
        )
        git("add", "-A")
        git("commit", "--allow-empty", "-m", f"Stage current {module_name} module")
        # Stage at the canonical split branch with its seal tag, exactly as a
        # sealed delivery arrives: the sealed-module adoption proof refuses a
        # receipt on any other branch name.
        split_ref = f"splits/{module_name}-module"
        git("branch", "--force", split_ref, "HEAD")
        seal_version = (repo_root / "VERSION").read_text(encoding="utf-8").strip()
        git(
            "tag",
            "-a",
            f"{split_ref}/{seal_version}",
            "-m",
            f"Seal {module_name} {seal_version} E2E fixture",
            "HEAD",
        )
        split_refs[module_name] = split_ref
    return artifact_repo, split_refs


def _stable_test_project_slug() -> str:
    """Return stable generated-project input independent of run resources."""
    return os.environ.get("_QS_E2E_PROJECT_SLUG", "e2e_cli_test")


def _worker_resource_scope() -> str:
    """Derive a worker-specific resource scope without changing project inputs."""
    base = os.environ.get(
        "_QS_E2E_RESOURCE_SCOPE",
        os.environ.get("_QS_E2E_CONTAINER_PREFIX", "e2e_cli_test"),
    )
    worker = os.environ.get("PYTEST_XDIST_WORKER")
    if worker and not base.endswith(f"-{worker}"):
        return f"{base}-{worker}"[:63]
    return base


_E2E_NODE_SCOPE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "e2e_node_resource_scope", default=None
)


def _node_resource_scope(base: str, node_id: str) -> str:
    """Give one Docker test node its own namespace inside its lane scope."""
    digest = hashlib.sha256(f"{base}\0{node_id}".encode("utf-8")).hexdigest()[:8]
    prefix = base[: 63 - len(digest) - 1].rstrip("-_") or "e2e"
    return f"{prefix}-{digest}"


def _bounded_project_name(scope: str, purpose: str) -> str:
    """Return a unique project name within PostgreSQL's 63-byte identifier limit.

    The generated Compose file uses the project name as the database name, and
    Django refuses a longer identifier. The time stamp keeps repeated runs
    distinct; the scope head is truncated to fit.
    """
    stamp = str(int(time.time()))
    tail = f"_{purpose}_{stamp}"
    head = scope[: 63 - len(tail)].rstrip("_-") or "e2e"
    return f"{head}{tail}"


def _retire_namespace_owner(scope: str) -> None:
    """Remove the namespace's owner record once its Docker resources are gone."""
    try:
        _owner_path(scope).unlink()
    except FileNotFoundError:
        return


def _retained_port_lock_path() -> Path:
    """Return the run-scoped lock that serializes retained port selection."""
    configured = os.environ.get("_QS_E2E_PORT_LOCK_PATH")
    if configured:
        return Path(configured)
    scope = os.environ.get("_QS_E2E_RUN_SCOPE") or f"local-{os.getppid()}"
    return Path(tempfile.gettempdir()) / f"quickscale-e2e-ports-{scope}.lock"


def _retained_host_ports(find_free_port: Callable[[], int]) -> tuple[str, str]:
    """Return a fresh pair that no concurrent retained node has recorded.

    A retained stack keeps its sockets bound, so each node must use a fresh
    pair. Concurrent workers can otherwise receive the same just-released
    ephemeral port; the run-scoped lock makes the probe-and-record exclusive,
    and the reserved endpoints of every lane are excluded.
    """
    lock_path = _retained_port_lock_path()
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        used = {line.strip() for line in lock if line.strip()}
        used.update(os.environ.get("_QS_E2E_RESERVED_HOST_PORTS", "").split())
        while True:
            app_port = str(find_free_port())
            frontend_port = str(find_free_port())
            if app_port == frontend_port:
                continue
            if app_port in used or frontend_port in used:
                continue
            lock.seek(0, os.SEEK_END)
            lock.write(f"{app_port}\n{frontend_port}\n")
            lock.flush()
            return app_port, frontend_port


def _reserved_port(prefix: str, worker: str) -> str | None:
    """Return the runner's port for one worker, failing closed when missing."""
    worker_port = os.environ.get(f"{prefix}_{worker}")
    if worker_port:
        return worker_port
    if any(key.startswith(f"{prefix}_GW") for key in os.environ):
        raise RuntimeError(
            f"no {prefix.lower()} reservation for pytest-xdist worker {worker!r}; "
            "the E2E runner allocated a different worker set"
        )
    return os.environ.get(prefix)


def _reserved_ports(docker_env: dict[str, str]) -> set[str]:
    """Return this node's pair plus every runner-reserved endpoint."""
    return {
        docker_env["PORT"],
        docker_env["QS_FRONTEND_HOST_PORT"],
        *os.environ.get("_QS_E2E_RESERVED_HOST_PORTS", "").split(),
    }


def _unreserved_port(find_free_port: Callable[[], int], reserved: set[str]) -> int:
    """Return a port outside every runner-reserved endpoint."""
    port = find_free_port()
    while str(port) in reserved:
        port = find_free_port()
    return port


def _retained_blocked_port(
    find_free_port: Callable[[], int], reserved: set[str]
) -> int:
    """Reserve the intentional blocker's port through the retained-port lock.

    A retained node records its pair before Compose binds it, so probing
    outside the lock could hand the blocker a sibling's recorded port and make
    that sibling fail to bind. The blocker records its own pick under the same
    lock so the allocator skips it too.
    """
    if not _retain_e2e_resources():
        return _unreserved_port(find_free_port, reserved)
    lock_path = _retained_port_lock_path()
    with lock_path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.seek(0)
        used = {line.strip() for line in lock if line.strip()}
        used.update(reserved)
        port = find_free_port()
        while str(port) in used:
            port = find_free_port()
        lock.seek(0, os.SEEK_END)
        lock.write(f"{port}\n")
        lock.flush()
        return port


def _e2e_host_ports(
    find_free_port: Callable[[], int], *, retain_resources: bool | None = None
) -> tuple[str, str]:
    """Return distinct app/frontend ports for one E2E node.

    The runner reserves one pair per lane and xdist worker, so concurrent
    classes never share a host socket; a node falls back to the lane pair for
    a direct serial pytest run. A direct parallel run with explicit lane ports
    is unsupported: use the runner. A retained run keeps its Docker stack for
    diagnosis, so it uses the run-scoped lock to pick a fresh pair no other
    retained node has recorded.
    """
    if retain_resources is None:
        retain_resources = _retain_e2e_resources()
    if retain_resources:
        return _retained_host_ports(find_free_port)
    worker = os.environ.get("PYTEST_XDIST_WORKER", "gw0").upper()
    configured_app_port = _reserved_port("_QS_E2E_APP_PORT", worker)
    configured_frontend_port = _reserved_port("_QS_E2E_FRONTEND_PORT", worker)
    app_port = configured_app_port or str(find_free_port())
    frontend_port = configured_frontend_port or str(find_free_port())
    if configured_frontend_port and frontend_port == app_port:
        raise ValueError("_QS_E2E_FRONTEND_PORT must differ from _QS_E2E_APP_PORT")
    while frontend_port == app_port:
        frontend_port = str(find_free_port())
    return app_port, frontend_port


def _cleanup_labelled_resources(scope: str) -> None:
    """Fail-closed cleanup for one exact QuickScale owner/lifecycle/scope tuple."""
    if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", scope) is None:
        raise ValueError(f"invalid Docker resource scope: {scope!r}")
    selectors = [
        "--filter",
        "label=com.quickscale.owner=quickscale",
        "--filter",
        "label=com.quickscale.lifecycle=e2e",
        "--filter",
        f"label=com.quickscale.scope={scope}",
    ]
    resources = {
        "container": (
            ["docker", "ps", "-aq", *selectors],
            ["docker", "container", "inspect"],
        ),
        "volume": (
            ["docker", "volume", "ls", "-q", *selectors],
            ["docker", "volume", "inspect"],
        ),
        "network": (
            ["docker", "network", "ls", "-q", *selectors],
            ["docker", "network", "inspect"],
        ),
    }
    selected: dict[str, list[str]] = {}
    expected = {
        "com.quickscale.owner": "quickscale",
        "com.quickscale.lifecycle": "e2e",
        "com.quickscale.scope": scope,
    }
    for resource_type, (list_argv, inspect_argv) in resources.items():
        listed = subprocess.run(list_argv, capture_output=True, text=True, check=True)
        ids = listed.stdout.split()
        selected[resource_type] = ids
        for resource_id in ids:
            inspected = subprocess.run(
                [
                    *inspect_argv,
                    "--format",
                    "{{json .Config.Labels}}"
                    if resource_type == "container"
                    else "{{json .Labels}}",
                    resource_id,
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            labels = json.loads(inspected.stdout)
            if any(labels.get(key) != value for key, value in expected.items()):
                raise RuntimeError(f"refusing mismatched {resource_type} {resource_id}")
    remove_argv = {
        "container": ["docker", "rm", "-f"],
        "volume": ["docker", "volume", "rm", "-f"],
        "network": ["docker", "network", "rm"],
    }
    for resource_type in ("container", "volume", "network"):
        if selected[resource_type]:
            subprocess.run(
                [*remove_argv[resource_type], *selected[resource_type]],
                check=True,
                capture_output=True,
                text=True,
            )
    for resource_type, (list_argv, _inspect_argv) in resources.items():
        leftovers = subprocess.run(
            list_argv,
            capture_output=True,
            text=True,
            check=True,
        )
        if leftovers.stdout.split():
            raise RuntimeError(
                f"labelled {resource_type} resources remain in scope {scope}"
            )
    _retire_namespace_owner(scope)


def _prepare_e2e_resource_scope(scope: str, port: int) -> None:
    """Remove prior-test resources even when the next failure will be retained."""
    _cleanup_labelled_resources(scope)
    wait_for_port_release(port, timeout=5.0)


def _last_container_logs(container_name: str) -> str:
    """Return the last twenty log lines, retaining a useful failure fallback."""
    try:
        result = subprocess.run(
            ["docker", "logs", "--tail", "20", container_name],
            capture_output=True,
            text=True,
            check=False,
            timeout=5,
        )
    except (subprocess.SubprocessError, FileNotFoundError) as error:
        return f"<unable to read container logs: {error}>"
    if result.returncode == 0:
        logs = "\n".join(
            stream.strip()
            for stream in (result.stdout, result.stderr)
            if stream.strip()
        )
        return logs or "<no container logs>"
    detail = result.stderr.strip() or f"docker logs exited with {result.returncode}"
    return f"<unable to read container logs: {detail}>"


@pytest.mark.e2e
def test_wait_for_container_running_diagnostics_include_stderr(monkeypatch):
    """Successful Docker log capture retains both container output streams."""
    monkeypatch.setattr(
        subprocess,
        "run",
        Mock(
            return_value=subprocess.CompletedProcess(
                ["docker", "logs"],
                0,
                stdout="ordinary output\n",
                stderr="traceback output\n",
            )
        ),
    )

    logs = _last_container_logs("backend")

    assert logs == "ordinary output\ntraceback output"


@pytest.mark.e2e
def test_wait_for_container_running_exited_state_fails_immediately(monkeypatch):
    """A crashed container reports its code/logs without another poll or sleep."""
    status = ContainerStatus(
        "exited", exit_code=1, display_status="Exited (1) 3 seconds ago"
    )
    statuses = [status]
    monkeypatch.setattr(
        __name__ + ".get_container_status",
        lambda _name: statuses.pop(0),
    )
    monkeypatch.setattr(
        __name__ + "._last_container_logs",
        lambda _name: "backend failed to start",
    )
    monkeypatch.setattr(
        __name__ + ".time.sleep",
        lambda _interval: (_ for _ in ()).throw(
            AssertionError("sleep must not follow an exited state")
        ),
    )

    with pytest.raises(RuntimeError, match="exited with code 1") as error:
        TestDevelopmentCommandsE2E._wait_for_container_running("backend")

    assert "backend failed to start" in str(error.value)
    assert statuses == []


@pytest.mark.e2e
def test_wait_for_container_running_query_failure_fails_immediately(monkeypatch):
    """A Docker query error is surfaced without treating it as an absent state."""
    monkeypatch.setattr(
        __name__ + ".get_container_status",
        Mock(side_effect=DockerContainerStatusError("daemon unavailable")),
    )
    monkeypatch.setattr(
        __name__ + ".time.sleep",
        lambda _interval: (_ for _ in ()).throw(
            AssertionError("sleep must not follow a query failure")
        ),
    )

    with pytest.raises(RuntimeError, match="status query failed"):
        TestDevelopmentCommandsE2E._wait_for_container_running("backend")


@pytest.mark.e2e
def test_wait_for_container_running_timeout_reports_last_structured_state(
    monkeypatch, capsys
):
    """A timeout reports the last state while retaining bounded polling behavior."""
    get_status = Mock(return_value=ContainerStatus("created", display_status="Created"))
    sleep = Mock()
    monkeypatch.setattr(
        __name__ + ".get_container_status",
        get_status,
    )
    monkeypatch.setattr(__name__ + ".time.sleep", sleep)
    assert not TestDevelopmentCommandsE2E._wait_for_container_running(
        "backend", timeout=2.0, interval=1.0
    )

    assert get_status.call_count == 2
    assert sleep.call_count == 2
    assert "last observed state: created" in capsys.readouterr().out


def test_emit_container_diagnostics_includes_frontend_logs(monkeypatch, tmp_path):
    """Diagnostics request bounded logs for both generated services."""
    workflow = TestDevelopmentWorkflowCommandsE2E()
    run = Mock()
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(workflow, "_container_prefix", lambda: "diagnostics-scope")
    monkeypatch.setattr(
        __name__ + ".get_docker_compose_command", lambda: ["docker", "compose"]
    )

    workflow._emit_container_diagnostics(str(tmp_path), 43123)

    assert run.call_args_list == [
        call(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                "name=diagnostics-scope",
                "--format",
                "table {{.Names}}\t{{.Status}}\t{{.Ports}}",
            ],
            check=False,
            timeout=5,
        ),
        call(
            ["docker", "compose", "ps"],
            cwd=str(tmp_path),
            check=False,
            timeout=5,
        ),
        call(
            ["docker", "logs", "--tail", "20", "diagnostics-scope_backend"],
            check=False,
            timeout=5,
        ),
        call(
            ["docker", "logs", "--tail", "20", "diagnostics-scope_frontend"],
            check=False,
            timeout=5,
        ),
    ]


def test_emit_container_diagnostics_continues_after_probe_timeout(
    monkeypatch, tmp_path, capsys
):
    """One unavailable probe must not suppress the remaining diagnostics."""
    workflow = TestDevelopmentWorkflowCommandsE2E()
    run = Mock(
        side_effect=[
            subprocess.TimeoutExpired(["docker", "ps"], 5),
            None,
            None,
            None,
        ]
    )
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(workflow, "_container_prefix", lambda: "diagnostics-scope")
    monkeypatch.setattr(
        __name__ + ".get_docker_compose_command", lambda: ["docker", "compose"]
    )

    workflow._emit_container_diagnostics(str(tmp_path), 43123)

    assert run.call_count == 4
    assert run.call_args_list[-1] == call(
        ["docker", "logs", "--tail", "20", "diagnostics-scope_frontend"],
        check=False,
        timeout=5,
    )
    assert "diagnostic command failed" in capsys.readouterr().out


def test_emit_container_diagnostics_continues_when_compose_unavailable(
    monkeypatch, tmp_path, capsys
):
    """Unavailable Compose diagnostics must not mask the failed-up assertion."""

    class FakeRunner:
        def invoke(self, _command, _args, env):
            return Mock(exit_code=1, output="up failed")

    workflow = TestDevelopmentWorkflowCommandsE2E()
    run = Mock()
    get_compose_command = Mock(
        side_effect=DockerComposePluginRequiredError("compose unavailable")
    )
    monkeypatch.setattr(__name__ + ".CliRunner", FakeRunner)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(workflow, "_container_prefix", lambda: "diagnostics-scope")
    monkeypatch.setattr(__name__ + ".get_docker_compose_command", get_compose_command)

    with pytest.raises(AssertionError, match="up failed"):
        workflow.test_full_development_workflow(
            tmp_path,
            object(),
            {"PORT": "43123"},
        )

    get_compose_command.assert_called_once_with()
    assert run.call_args_list == [
        call(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                "name=diagnostics-scope",
                "--format",
                "table {{.Names}}\t{{.Status}}\t{{.Ports}}",
            ],
            check=False,
            timeout=5,
        ),
        call(
            ["docker", "logs", "--tail", "20", "diagnostics-scope_backend"],
            check=False,
            timeout=5,
        ),
        call(
            ["docker", "logs", "--tail", "20", "diagnostics-scope_frontend"],
            check=False,
            timeout=5,
        ),
    ]
    assert (
        "<compose diagnostics unavailable: compose unavailable>"
        in capsys.readouterr().out
    )


def test_full_development_workflow_emits_diagnostics_before_up_assertion(
    monkeypatch, tmp_path
):
    """A failed ``up`` records diagnostics before the failure assertion runs."""
    events: list[tuple[str, object]] = []

    class FakeRunner:
        def invoke(self, _command, args, env):
            events.append(("invoke", args))
            return Mock(exit_code=1, output="up failed")

    workflow = TestDevelopmentWorkflowCommandsE2E()
    monkeypatch.setattr(__name__ + ".CliRunner", FakeRunner)
    monkeypatch.setattr(
        workflow,
        "_emit_container_diagnostics",
        lambda project_path, port: events.append(("diagnostics", (project_path, port))),
    )

    with pytest.raises(AssertionError, match="up failed"):
        workflow.test_full_development_workflow(
            tmp_path,
            object(),
            {"PORT": "43123"},
        )

    assert events == [
        ("invoke", ["up"]),
        ("diagnostics", (str(tmp_path), 43123)),
    ]


def test_full_development_workflow_skips_diagnostics_after_successful_up(
    monkeypatch, tmp_path
):
    """A successful ``up`` advances without failure-only diagnostics."""
    events: list[tuple[str, object]] = []

    class StopAfterUp(RuntimeError):
        pass

    class FakeRunner:
        def invoke(self, _command, args, env):
            events.append(("invoke", args))
            return Mock(exit_code=0, output="Services started successfully!")

    workflow = TestDevelopmentWorkflowCommandsE2E()
    diagnostics = Mock()
    wait_for_running = Mock(side_effect=StopAfterUp)
    monkeypatch.setattr(__name__ + ".CliRunner", FakeRunner)
    monkeypatch.setattr(workflow, "_container_prefix", lambda: "diagnostics-scope")
    monkeypatch.setattr(workflow, "_emit_container_diagnostics", diagnostics)
    monkeypatch.setattr(workflow, "_wait_for_container_running", wait_for_running)

    with pytest.raises(StopAfterUp):
        workflow.test_full_development_workflow(
            tmp_path,
            object(),
            {"PORT": "43123"},
        )

    assert events == [("invoke", ["up"])]
    diagnostics.assert_not_called()
    wait_for_running.assert_called_once_with("diagnostics-scope_backend", timeout=40.0)


@pytest.mark.e2e
def test_retention_mode_still_precleans_prior_test_resources(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Diagnostic retention must not feed one successful test's state to the next."""
    cleanup = Mock()
    wait = Mock()
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
    monkeypatch.setattr(__name__ + "._cleanup_labelled_resources", cleanup)
    monkeypatch.setattr(__name__ + ".wait_for_port_release", wait)

    _prepare_e2e_resource_scope("run-scope-gw0", 43123)

    assert _retain_e2e_resources()
    cleanup.assert_called_once_with("run-scope-gw0")
    wait.assert_called_once_with(43123, timeout=5.0)


def _clear_worker_reservations(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("_QS_E2E_APP_PORT_GW") or key.startswith(
            "_QS_E2E_FRONTEND_PORT_GW"
        ):
            monkeypatch.delenv(key, raising=False)


def test_e2e_host_ports_preserve_parent_reservations_under_xdist(monkeypatch):
    """A worker without a per-worker pair keeps the lane's reserved pair."""
    _clear_worker_reservations(monkeypatch)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
    monkeypatch.setenv("_QS_E2E_APP_PORT", "41001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT", "41002")

    def unexpected_allocation() -> int:
        raise AssertionError("parent-reserved ports must not be replaced")

    assert _e2e_host_ports(unexpected_allocation) == ("41001", "41002")


def test_e2e_host_ports_use_the_worker_reservation(monkeypatch):
    """Concurrent workers take the runner's per-worker port pairs."""
    _clear_worker_reservations(monkeypatch)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw1")
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
    monkeypatch.setenv("_QS_E2E_APP_PORT", "41001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT", "41002")
    monkeypatch.setenv("_QS_E2E_APP_PORT_GW1", "41003")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT_GW1", "41004")

    def unexpected_allocation() -> int:
        raise AssertionError("worker-reserved ports must not be replaced")

    assert _e2e_host_ports(unexpected_allocation) == ("41003", "41004")


def test_e2e_host_ports_refuse_a_worker_without_a_reservation(monkeypatch):
    """A worker outside the runner's table fails closed, not to slot zero."""
    _clear_worker_reservations(monkeypatch)
    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw2")
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
    monkeypatch.setenv("_QS_E2E_APP_PORT_GW0", "41001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT_GW0", "41002")

    with pytest.raises(RuntimeError, match="no _qs_e2e_app_port reservation"):
        _e2e_host_ports(lambda: 1)


def test_e2e_host_ports_retry_a_duplicate_fallback(monkeypatch):
    """Direct pytest runs allocate distinct app and frontend ports."""
    _clear_worker_reservations(monkeypatch)
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
    monkeypatch.delenv("PYTEST_XDIST_WORKER", raising=False)
    monkeypatch.delenv("_QS_E2E_APP_PORT", raising=False)
    monkeypatch.delenv("_QS_E2E_FRONTEND_PORT", raising=False)
    ports = iter((43123, 43123, 45173))

    assert _e2e_host_ports(lambda: next(ports)) == ("43123", "45173")


def test_e2e_host_ports_allocate_fresh_ports_when_retaining(monkeypatch, tmp_path):
    """A retained stack must not pin the next node to its occupied ports."""
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
    monkeypatch.setenv("_QS_E2E_PORT_LOCK_PATH", str(tmp_path / "ports.lock"))
    monkeypatch.delenv("_QS_E2E_RESERVED_HOST_PORTS", raising=False)
    monkeypatch.setenv("_QS_E2E_APP_PORT", "41001")
    monkeypatch.setenv("_QS_E2E_FRONTEND_PORT", "41002")
    ports = iter((42101, 42102))
    try:
        assert _e2e_host_ports(lambda: next(ports)) == ("42101", "42102")
    finally:
        _retained_port_lock_path().unlink(missing_ok=True)


def test_e2e_host_ports_retained_runs_share_a_reservation(monkeypatch, tmp_path):
    """Retained nodes skip pairs another retained node already recorded."""
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
    monkeypatch.setenv("_QS_E2E_PORT_LOCK_PATH", str(tmp_path / "ports.lock"))
    monkeypatch.delenv("_QS_E2E_RESERVED_HOST_PORTS", raising=False)
    ports = iter((42101, 42102, 42101, 42102, 42103, 42104))
    try:
        assert _e2e_host_ports(lambda: next(ports)) == ("42101", "42102")
        assert _e2e_host_ports(lambda: next(ports)) == ("42103", "42104")
    finally:
        _retained_port_lock_path().unlink(missing_ok=True)


def test_e2e_host_ports_retained_runs_skip_reserved_endpoints(monkeypatch, tmp_path):
    """A retained CLI node must not take another lane's reserved pair."""
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
    monkeypatch.setenv("_QS_E2E_PORT_LOCK_PATH", str(tmp_path / "ports.lock"))
    monkeypatch.setenv("_QS_E2E_RESERVED_HOST_PORTS", "42101 42102")
    ports = iter((42101, 42102, 42103, 42104))
    try:
        assert _e2e_host_ports(lambda: next(ports)) == ("42103", "42104")
    finally:
        _retained_port_lock_path().unlink(missing_ok=True)


def test_unreserved_port_skips_sibling_reservations():
    """The intentional blocker never takes a sibling worker's reservation."""
    reserved = {"42101", "42102"}
    ports = iter((42101, 42102, 42103))

    assert _unreserved_port(lambda: next(ports), reserved) == 42103


def test_reserved_ports_include_runner_siblings(monkeypatch):
    """The blocker path reads the runner's sibling reservations."""
    monkeypatch.setenv("_QS_E2E_RESERVED_HOST_PORTS", "42101 42104")
    reserved = _reserved_ports({"PORT": "42102", "QS_FRONTEND_HOST_PORT": "42103"})

    assert reserved == {"42101", "42102", "42103", "42104"}
    ports = iter((42101, 42102, 42103, 42104, 42105))
    assert _unreserved_port(lambda: next(ports), reserved) == 42105


def test_retained_blocked_port_skips_recorded_sibling_ports(monkeypatch, tmp_path):
    """The blocker never takes a retained node's recorded-but-unbound port."""
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
    monkeypatch.setenv("_QS_E2E_PORT_LOCK_PATH", str(tmp_path / "ports.lock"))
    lock_path = tmp_path / "ports.lock"
    lock_path.write_text("42101\n", encoding="utf-8")
    ports = iter((42101, 42102))
    try:
        assert _retained_blocked_port(lambda: next(ports), set()) == 42102
        assert lock_path.read_text(encoding="utf-8").split() == ["42101", "42102"]
    finally:
        lock_path.unlink(missing_ok=True)


def test_blocked_port_outside_retained_mode_keeps_the_static_exclusions(monkeypatch):
    """Without retained mode the blocker still skips the runner's reservations."""
    monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
    ports = iter((42101, 42102))

    assert _retained_blocked_port(lambda: next(ports), {"42101"}) == 42102


def test_node_resource_scopes_are_unique_and_docker_safe():
    """Per-node suffixes stay distinct and within Docker's scope limits."""
    base = f"e2e-{'lane' * 16}"
    first = _node_resource_scope(base, "tests/test_e2e.py::test_first")
    second = _node_resource_scope(base, "tests/test_e2e.py::test_second")

    assert first != second
    for scope in (first, second):
        assert len(scope) <= 63
        assert re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", scope)


def test_bounded_project_names_fit_postgres_identifiers():
    """A maximum-length runner scope keeps both fixture database names under 63."""
    scope = "e2e_" + "a" * 59
    assert len(scope) == 63
    names = [_bounded_project_name(scope, purpose) for purpose in ("opt", "apply")]

    for name in names:
        assert len(name) <= 63
    assert len(set(names)) == 2
    assert _bounded_project_name("short", "opt").startswith("short_opt_")


class TestDevelopmentCommandsE2E:
    """Shared fixtures and helpers for the development-command E2E classes.

    ``--dist loadscope`` keeps one class on one worker, so a single class
    serialized the whole CLI lane. The cases live in the independent
    subclasses below, balanced by their measured durations; each inherits the
    per-node Docker namespace and cleanup fixtures from here.
    """

    @staticmethod
    def _get_free_port() -> int:
        """Return an available host port for isolated e2e runs."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    @staticmethod
    def _wait_for_container_running(
        container_name: str, timeout: float = 30.0, interval: float = 1.0
    ) -> bool:
        """Wait for running state, failing promptly on an actionable failure."""
        elapsed = 0.0
        last_status: ContainerStatus | None = None
        while elapsed < timeout:
            try:
                status = get_container_status(container_name)
            except DockerContainerStatusError as error:
                raise RuntimeError(
                    f"Container {container_name!r} status query failed: {error}"
                ) from error
            last_status = status
            if status.state == "running":
                return True
            if status.state == "exited":
                logs = _last_container_logs(container_name)
                raise RuntimeError(
                    f"Container {container_name!r} exited with code {status.exit_code}. "
                    f"Last 20 log lines:\n{logs}"
                )
            time.sleep(interval)
            elapsed += interval
        observed = last_status.state if last_status is not None else "absent"
        print(
            f"Container {container_name!r} did not become running within {timeout:g}s; "
            f"last observed state: {observed}",
            flush=True,
        )
        return False

    @staticmethod
    def _wait_for_http_text(
        url: str,
        timeout: float = 30.0,
        interval: float = 1.0,
        expected: str | None = None,
    ) -> str:
        """Return one generated-project response after a bounded readiness poll.

        When ``expected`` is given, a 200 response is not enough on its own:
        a resource whose bytes depend on a just-written file (Vite's watched
        stylesheet) can still be served from the previous compilation, so keep
        polling until the body contains ``expected``.  Without it the helper
        keeps its original readiness-only behavior.
        """
        elapsed = 0.0
        last_error: Exception | None = None
        last_body = ""
        while elapsed < timeout:
            try:
                with urllib.request.urlopen(url, timeout=5.0) as response:
                    assert response.status == 200
                    body = response.read().decode()
                    if expected is None or expected in body:
                        return body
                    last_body = body
            except (AssertionError, OSError, urllib.error.URLError) as error:
                last_error = error
            time.sleep(interval)
            elapsed += interval
        if expected is not None and last_body:
            raise RuntimeError(
                f"{url} did not contain {expected!r} within {timeout:g}s"
            )
        raise RuntimeError(f"{url} did not return HTTP 200: {last_error}")

    @staticmethod
    def _container_prefix() -> str:
        """Return the per-node resource prefix for this E2E test."""
        return _E2E_NODE_SCOPE.get() or _worker_resource_scope()

    def _backend_container_name(self) -> str:
        """Return the generated backend container name for this E2E lane."""
        return f"{self._container_prefix()}_backend"

    def _frontend_container_name(self) -> str:
        """Return the generated frontend container name for this E2E lane."""
        return f"{self._container_prefix()}_frontend"

    @staticmethod
    def _run_diagnostic_command(command: list[str], *, cwd: str | None = None) -> None:
        """Run one bounded best-effort diagnostic without masking test failure."""
        try:
            if cwd is None:
                subprocess.run(command, check=False, timeout=5)
            else:
                subprocess.run(command, cwd=cwd, check=False, timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"<diagnostic command failed: {error}>", flush=True)

    def _emit_container_diagnostics(
        self, project_path: str, port: int | None = None
    ) -> None:
        """Emit container/compose status and service logs for debugging."""
        container_prefix = self._container_prefix()

        print(f"\n--- Container diagnostics (PORT={port}) ---", flush=True)
        # Show all containers for this project
        self._run_diagnostic_command(
            [
                "docker",
                "ps",
                "-a",
                "--filter",
                f"name={container_prefix}",
                "--format",
                "table {{.Names}}\t{{.Status}}\t{{.Ports}}",
            ],
        )
        # Show docker compose ps if project path is given
        if os.path.isdir(project_path):
            try:
                self._run_diagnostic_command(
                    [*get_docker_compose_command(), "ps"],
                    cwd=project_path,
                )
            except DockerComposePluginRequiredError as error:
                print(f"<compose diagnostics unavailable: {error}>", flush=True)
        # Show backend logs (last 20 lines)
        self._run_diagnostic_command(
            ["docker", "logs", "--tail", "20", self._backend_container_name()],
        )
        # Show frontend logs (last 20 lines)
        self._run_diagnostic_command(
            ["docker", "logs", "--tail", "20", self._frontend_container_name()],
        )
        print("--- End diagnostics ---\n", flush=True)

    @pytest.fixture(autouse=True)
    def per_node_docker_namespace(self, request: pytest.FixtureRequest):
        """Isolate each Docker node's namespace and retire its owner record.

        Cleanup runs from fixture teardown, so a hard-killed worker can leave
        its labelled resources and owner record behind. The node's scope is
        deterministic, so the next run of the same node pre-cleans it, and an
        operator can remove the exact labelled scope with the runner's
        ``--cleanup-scope`` option.
        """
        if request.node.name == "test_stable_project_inputs_and_retention_mode":
            yield
            return
        scope = _node_resource_scope(_worker_resource_scope(), request.node.nodeid)
        token = _E2E_NODE_SCOPE.set(scope)
        try:
            yield
        finally:
            _E2E_NODE_SCOPE.reset(token)
            if not _retain_e2e_resources():
                try:
                    _cleanup_labelled_resources(scope)
                except Exception as error:
                    raise RuntimeError(
                        f"labelled per-node cleanup failed for {scope}: {error}"
                    ) from error

    @pytest.fixture
    def e2e_ports(self) -> tuple[str, str]:
        """Return this node's runner-reserved app/frontend port pair."""
        return _e2e_host_ports(self._get_free_port)

    @pytest.fixture(autouse=True)
    def cleanup_before_test(
        self,
        request: pytest.FixtureRequest,
        per_node_docker_namespace: None,
        e2e_ports: tuple[str, str],
    ):
        """Ensure this node's containers are stopped before each test."""
        if request.node.name == "test_stable_project_inputs_and_retention_mode":
            return
        container_prefix = self._container_prefix()
        app_port, _frontend_port = e2e_ports
        try:
            _prepare_e2e_resource_scope(container_prefix, int(app_port))
        except Exception as error:
            raise RuntimeError(f"labelled pre-test cleanup failed: {error}") from error

    @pytest.fixture
    def test_project(
        self, tmp_path, pin_generated_project_core, per_node_docker_namespace: None
    ):
        """Generate a test project and return its path."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = _stable_test_project_slug()
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)

        # The development checkout's core version is unpublished, so the
        # generated lockstep pin cannot resolve from PyPI.  Pin it to the local
        # wheel the way a development install does, or `up` cannot build the
        # project's image.
        pin_generated_project_core(project_path)

        # Verify project was created
        assert (project_path / "manage.py").exists()
        assert (project_path / "docker-compose.yml").exists()

        yield project_path

        # Cleanup: ensure containers are stopped
        if _retain_e2e_resources():
            return
        try:
            _cleanup_labelled_resources(self._container_prefix())
        except Exception as error:
            raise RuntimeError(f"labelled fixture cleanup failed: {error}") from error

    @pytest.fixture
    def ensure_docker_running(self):
        """Ensure Docker is running before tests."""
        result = subprocess.run(
            ["docker", "info"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            pytest.skip("Docker is not running")

        try:
            get_docker_compose_command()
        except DockerComposePluginRequiredError as error:
            pytest.skip(str(error))

    @pytest.fixture
    def docker_env(
        self, per_node_docker_namespace: None, e2e_ports: tuple[str, str]
    ) -> dict[str, str]:
        """Provide isolated environment for Docker e2e commands"""
        app_port, frontend_port = e2e_ports
        return {
            "PORT": app_port,
            "QS_FRONTEND_HOST_PORT": frontend_port,
            "QS_FRONTEND_ORIGIN": f"http://127.0.0.1:{frontend_port}",
            "_QS_E2E_CONTAINER_PREFIX": self._container_prefix(),
            "_QS_E2E_RESOURCE_SCOPE": self._container_prefix(),
            "QS_RESOURCE_PREFIX": self._container_prefix(),
            "COMPOSE_PROJECT_NAME": self._container_prefix(),
            "_QS_E2E_PROJECT_SLUG": _stable_test_project_slug(),
        }


@pytest.mark.e2e
class TestDevelopmentWorkflowCommandsE2E(TestDevelopmentCommandsE2E):
    """Up, logs, teardown and full-workflow cases."""

    def test_up_reconciles_own_running_backend(
        self, test_project, ensure_docker_running, docker_env, monkeypatch
    ):
        """Own running backend and foreign resources survive an up --build."""
        runner = CliRunner()
        project_path = test_project
        stamp = int(time.time())
        foreign_container = f"{self._container_prefix()}-foreign-{stamp}"
        foreign_volume = f"{self._container_prefix()}-foreign-volume-{stamp}"
        original_cwd = os.getcwd()
        for name, value in docker_env.items():
            monkeypatch.setenv(name, value)
        os.chdir(project_path)

        try:
            result = runner.invoke(cli, ["up"], env=docker_env)
            assert result.exit_code == 0, f"initial up failed: {result.output}"
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            backend_image = subprocess.run(
                [
                    "docker",
                    "inspect",
                    self._backend_container_name(),
                    "--format",
                    "{{.Config.Image}}",
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            subprocess.run(
                ["docker", "volume", "create", foreign_volume],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    foreign_container,
                    "--label",
                    "com.quickscale.owner=foreign",
                    "--label",
                    "com.quickscale.scope=foreign-scope",
                    "--entrypoint",
                    "python",
                    backend_image,
                    "-c",
                    "import time; time.sleep(900)",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            # This project's own backend is reconcilable, not a conflict.
            result = runner.invoke(cli, ["up", "--build"], env=docker_env)
            assert result.exit_code == 0, f"up --build failed: {result.output}"
            assert "Services started successfully!" in result.output
            assert "already in use" not in result.output
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Reconciled backend did not become running"

            # Apply reaches Docker through this adapter; with the stack already
            # running it must reconcile instead of refusing its own port.
            assert _start_docker_impl(project_path, build=True, verbose=False) is True

            # An unrelated process on the requested port keeps its refusal.
            # Exclude every runner-reserved endpoint, not just this node's
            # pair: the kernel can hand back a sibling worker's reservation.
            reserved_ports = _reserved_ports(docker_env)
            blocked_port = _retained_blocked_port(self._get_free_port, reserved_ports)
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as blocker:
                blocker.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                blocker.bind(("0.0.0.0", blocked_port))
                blocker.listen(1)
                assert is_port_available(blocked_port) is False
                result = runner.invoke(
                    cli,
                    ["up"],
                    env={**docker_env, "PORT": str(blocked_port)},
                )
            assert result.exit_code == 1, result.output
            assert f"Port {blocked_port} is already in use" in result.output

            # Neither container nor volume belonging to another owner is touched.
            foreign_state = subprocess.run(
                [
                    "docker",
                    "inspect",
                    "--format",
                    "{{.State.Running}}",
                    foreign_container,
                ],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
            assert foreign_state == "true"
            assert (
                subprocess.run(
                    ["docker", "volume", "inspect", foreign_volume],
                    check=False,
                    capture_output=True,
                    text=True,
                ).returncode
                == 0
            )

        finally:
            subprocess.run(
                ["docker", "rm", "-f", foreign_container],
                check=False,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                ["docker", "volume", "rm", "-f", foreign_volume],
                check=False,
                capture_output=True,
                text=True,
            )
            if not _retain_e2e_resources():
                runner.invoke(cli, ["down"], env=docker_env)
            os.chdir(original_cwd)

    def test_full_development_workflow(
        self, test_project, ensure_docker_running, docker_env
    ):
        """
        Test complete development workflow end-to-end.

        This test verifies:
        - quickscale up starts containers
        - quickscale ps shows running containers
        - quickscale manage runs Django commands (migrate, test)
        - quickscale shell executes commands in container
        - quickscale logs retrieves service logs
        - quickscale down stops containers
        """
        runner = CliRunner()
        project_path = test_project

        # Change to project directory for commands
        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # Step 1: Start services
            result = runner.invoke(cli, ["up"], env=docker_env)
            if result.exit_code != 0:
                self._emit_container_diagnostics(
                    str(project_path), int(docker_env["PORT"])
                )
            assert result.exit_code == 0, f"up failed: {result.output}"
            assert "Services started successfully!" in result.output

            # Wait for backend container to be running (bounded poll)
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            # The frontend service must build the SPA JavaScript before it starts Vite.
            # Prove the Django entrypoint uses the live token source and both compiled
            # assets remain available for production.
            app_url = f"http://127.0.0.1:{docker_env['PORT']}"
            root_html = self._wait_for_http_text(f"{app_url}/")
            assert "<!doctype html>" in root_html.lower()
            assert "Welcome to" in root_html
            assert (
                "frontend/assets/index.css" in root_html
                or "/static/frontend/src/index.css" in root_html
            )
            assert "frontend/assets/index.js" not in root_html
            assert self._wait_for_http_text(
                f"{app_url}/static/frontend/assets/index.css"
            )

            live_token_url = (
                f"{docker_env['QS_FRONTEND_ORIGIN']}/static/frontend/src/index.css"
            )
            assert live_token_url in root_html
            token_css = self._wait_for_http_text(live_token_url)
            assert "--primary:" in token_css

            token_probe = "--quickscale-live-token-probe: 192 100% 50%;"
            token_source = project_path / "frontend" / "src" / "index.css"
            token_source.write_text(
                f"{token_source.read_text()}\n:root {{ {token_probe} }}\n"
            )
            assert token_probe in self._wait_for_http_text(
                live_token_url, expected=token_probe
            )

            rendered_shell = runner.invoke(
                cli,
                [
                    "manage",
                    "shell",
                    "-c",
                    (
                        "from django.conf import settings; "
                        "from django.template.loader import render_to_string; "
                        "print(render_to_string('base.html', {'settings': settings}))"
                    ),
                ],
                env=docker_env,
            )
            assert rendered_shell.exit_code == 0, rendered_shell.output
            assert live_token_url in rendered_shell.output

            # Step 2: Check service status
            result = runner.invoke(cli, ["ps"], env=docker_env)
            assert result.exit_code == 0, f"ps failed: {result.output}"

            # Step 3: Run migrations (backend + compose already waited for db health)
            result = runner.invoke(
                cli, ["manage", "migrate", "--noinput"], env=docker_env
            )
            assert result.exit_code == 0, f"manage migrate failed: {result.output}"

            # Step 4: Run generated project tests (verifies pytest is available)
            result = runner.invoke(cli, ["manage", "test"], env=docker_env)
            assert result.exit_code == 0, f"manage test failed: {result.output}"
            # Verify test command ran (generated project may not have tests yet)
            assert (
                "passed" in result.output.lower()
                or "ok" in result.output.lower()
                or "ran 0 tests" in result.output.lower()
            ), f"Test command didn't run properly: {result.output}"

            # Step 5: Execute shell command
            result = runner.invoke(
                cli, ["shell", "-c", "echo 'E2E test'"], env=docker_env
            )
            assert result.exit_code == 0, f"shell failed: {result.output}"

            # Step 6: Retrieve logs
            result = runner.invoke(cli, ["logs", "--tail", "10"], env=docker_env)
            assert result.exit_code == 0, f"logs failed: {result.output}"

            # Step 7: Stop services
            result = runner.invoke(cli, ["down"], env=docker_env)
            assert result.exit_code == 0, f"down failed: {result.output}"
            assert "Services stopped successfully!" in result.output

        finally:
            # Restore original directory
            os.chdir(original_cwd)

    def test_logs_with_options(self, test_project, ensure_docker_running, docker_env):
        """Test logs command with various options."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # Start services
            runner.invoke(cli, ["up"], env=docker_env)
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            # Test logs with tail
            result = runner.invoke(cli, ["logs", "--tail", "5"], env=docker_env)
            assert result.exit_code == 0

            # Test logs with timestamps
            result = runner.invoke(cli, ["logs", "--timestamps"], env=docker_env)
            assert result.exit_code == 0

            # Test logs for specific service
            result = runner.invoke(cli, ["logs", "backend"], env=docker_env)
            assert result.exit_code == 0

            # Cleanup (retained in no-cleanup mode)
            if not _retain_e2e_resources():
                runner.invoke(cli, ["down"], env=docker_env)

        finally:
            os.chdir(original_cwd)

    def test_down_with_volumes(self, test_project, ensure_docker_running, docker_env):
        """Test down command with --volumes flag."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # Start services
            runner.invoke(cli, ["up"], env=docker_env)
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            # Down with volumes
            result = runner.invoke(cli, ["down", "--volumes"], env=docker_env)
            assert result.exit_code == 0
            assert "Services stopped successfully!" in result.output

        finally:
            os.chdir(original_cwd)

    def test_manage_command_no_args_reports_stopped_stack(
        self, test_project, ensure_docker_running, docker_env
    ):
        """Test manage command reports a clear message while the stack is down."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            result = runner.invoke(cli, ["manage"], env=docker_env)
            assert result.exit_code == 1
            assert (
                "Could not prove a running persistent 'backend' container"
                in result.output
            )
            assert "quickscale up" in result.output

        finally:
            os.chdir(original_cwd)


@pytest.mark.e2e
class TestDevelopmentApplyAndBuildE2E(TestDevelopmentCommandsE2E):
    """Apply option changes, build and manage cases."""

    def test_option_change_apply_reconciles_running_backend(
        self,
        tmp_path,
        ensure_docker_running,
        local_core_wheelhouse_env,
        e2e_ports,
        monkeypatch,
    ):
        """A mutable option change applies while this stack keeps its port."""
        # This in-process apply proves sealed adoption against the fixture
        # remote, so restore the real seal-tag resolver the conftest stub
        # replaced; the redirect in env resolves it to the staged seal tag.
        monkeypatch.setattr(
            "quickscale_core.utils.git_tags.resolve_remote_tag",
            _REAL_RESOLVE_REMOTE_TAG,
        )
        runner = CliRunner()
        scope = self._container_prefix()
        project_slug = _bounded_project_name(scope, "opt").replace("-", "_")
        app_port, frontend_port = e2e_ports
        original_cwd = os.getcwd()

        with runner.isolated_filesystem(temp_dir=tmp_path):
            base_env = {
                "PORT": app_port,
                "QS_FRONTEND_HOST_PORT": frontend_port,
                "QS_FRONTEND_ORIGIN": f"http://127.0.0.1:{frontend_port}",
                "_QS_E2E_CONTAINER_PREFIX": scope,
                "_QS_E2E_RESOURCE_SCOPE": scope,
                "QS_RESOURCE_PREFIX": scope,
                "COMPOSE_PROJECT_NAME": scope,
            }
            result = runner.invoke(
                cli,
                [
                    "plan",
                    project_slug,
                    "--package",
                    project_slug,
                    "--configure-modules",
                ],
                input=(
                    "1\nanalytics\ny\ny\nn\n"
                    "y\n\n\nhttps://eu.i.posthog.com\ny\nn\ny\n"
                    "y\n"
                ),
                env=base_env,
            )
            assert result.exit_code == 0, f"plan failed: {result.output}"

            project_path = Path(project_slug).resolve()
            config_path = project_path / "quickscale.yml"
            config = yaml.safe_load(config_path.read_text())
            module_names = sorted(config["modules"])
            artifact_repo, split_refs = _stage_module_split_refs(tmp_path, module_names)
            env = {
                **base_env,
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_KEY_0": (
                    f"url.{artifact_repo.resolve().as_uri()}.insteadOf"
                ),
                "GIT_CONFIG_VALUE_0": "https://github.com/Experto-AI/quickscale.git",
                "GIT_CONFIG_KEY_1": "protocol.file.allow",
                "GIT_CONFIG_VALUE_1": "always",
            }
            os.chdir(project_path)
            try:
                apply_args = ["apply"]
                for module_name in module_names:
                    apply_args.extend(
                        ["--split-ref", f"{module_name}={split_refs[module_name]}"]
                    )
                result = runner.invoke(cli, apply_args, input="n\ny\n", env=env)
                if result.exit_code != 0:
                    git_status = subprocess.run(
                        ["git", "status", "--porcelain"],
                        cwd=project_path,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    git_log = subprocess.run(
                        ["git", "log", "--oneline", "-3"],
                        cwd=project_path,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    print("GIT STATUS:\n" + git_status.stdout)
                    print("GIT LOG:\n" + git_log.stdout)
                assert result.exit_code == 0, f"first apply failed: {result.output}"
                if not self._wait_for_container_running(
                    self._backend_container_name(), timeout=60.0
                ):
                    self._emit_container_diagnostics(str(project_path))
                    assert False, "Backend container did not start within 60s"

                config = yaml.safe_load(config_path.read_text())
                analytics_options = config["modules"]["analytics"] or {}
                analytics_options["enabled"] = False
                config["modules"]["analytics"] = analytics_options
                config_path.write_text(yaml.safe_dump(config, sort_keys=False))

                result = runner.invoke(cli, ["apply"], input="n\ny\n", env=env)
                assert result.exit_code == 0, (
                    f"option-change apply failed: {result.output}"
                )
                assert "Starting Docker services" in result.output
                assert "Nothing to do" not in result.output

                runtime = runner.invoke(
                    cli,
                    [
                        "manage",
                        "shell",
                        "-c",
                        (
                            "from django.conf import settings; "
                            "print('QS_ANALYTICS=%s' "
                            "% settings.QS_ANALYTICS_ENABLED)"
                        ),
                    ],
                    env=env,
                )
                assert runtime.exit_code == 0, runtime.output
                assert "QS_ANALYTICS=False" in runtime.output
            finally:
                if not _retain_e2e_resources():
                    runner.invoke(cli, ["down", "--volumes"], env=env)
                os.chdir(original_cwd)

    def test_up_with_build_flag(self, test_project, ensure_docker_running, docker_env):
        """Test up command with --build flag."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # Up with build
            result = runner.invoke(cli, ["up", "--build"], env=docker_env)
            assert result.exit_code == 0
            assert "Services started successfully!" in result.output
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            # Cleanup (retained in no-cleanup mode)
            if not _retain_e2e_resources():
                runner.invoke(cli, ["down"], env=docker_env)

        finally:
            os.chdir(original_cwd)

    def test_manage_test_command(self, test_project, ensure_docker_running, docker_env):
        """Test that generated project tests can run (verifies pytest is installed)."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # Start services
            result = runner.invoke(cli, ["up"], env=docker_env)
            assert result.exit_code == 0

            # Wait for backend container to be running (bounded poll)
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(test_project))
                assert False, "Backend container did not become running within 40s"

            # Listing needs no command argument once the stack is up.
            result = runner.invoke(cli, ["manage"], env=docker_env)
            assert result.exit_code == 0, result.output
            assert "Django management commands, grouped by app:" in result.output
            assert "migrate" in result.output

            # Run migrations first (up already ran initial migrate, but
            # this verifies the manage command can apply pending migrations)
            result = runner.invoke(
                cli, ["manage", "migrate", "--noinput"], env=docker_env
            )
            assert result.exit_code == 0

            # Run the generated project's tests
            result = runner.invoke(cli, ["manage", "test"], env=docker_env)
            assert result.exit_code == 0, f"Tests failed: {result.output}"
            # Verify test command ran (generated project may not have tests yet)
            assert (
                "pytest" in result.output.lower()
                or "passed" in result.output.lower()
                or "ran 0 tests" in result.output.lower()
                or "ok" in result.output.lower()
            ), f"Test command didn't run properly: {result.output}"

            # Cleanup (retained in no-cleanup mode)
            if not _retain_e2e_resources():
                runner.invoke(cli, ["down"], env=docker_env)

        finally:
            os.chdir(original_cwd)

    def test_stable_project_inputs_and_retention_mode(self, monkeypatch):
        """Synthetic proof separates project inputs from retained resources."""
        monkeypatch.setenv("_QS_E2E_PROJECT_SLUG", "stable-e2e-project")
        monkeypatch.setenv("_QS_E2E_RESOURCE_SCOPE", "run-scope")
        monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "1")
        assert _stable_test_project_slug() == "stable-e2e-project"
        worker = os.environ.get("PYTEST_XDIST_WORKER")
        expected_scope = f"run-scope-{worker}" if worker else "run-scope"
        assert self._container_prefix() == expected_scope
        assert _retain_e2e_resources()
        monkeypatch.setenv("_QS_E2E_NO_CLEANUP", "0")
        assert not _retain_e2e_resources()

    def test_error_when_not_in_project(self, tmp_path):
        """Test commands fail gracefully when not in a QuickScale project."""
        runner = CliRunner()

        import os

        original_cwd = os.getcwd()
        os.chdir(tmp_path)  # Empty directory, not a project

        try:
            # All development commands should fail with helpful error
            commands = [
                ["up"],
                ["down"],
                ["ps"],
                ["shell"],
                ["manage", "help"],
                ["logs"],
            ]

            for cmd in commands:
                result = runner.invoke(cli, cmd)
                assert result.exit_code == 1
                assert "Not in a QuickScale project directory" in result.output

        finally:
            os.chdir(original_cwd)


@pytest.mark.e2e
class TestDevelopmentApplyAndLifecycleE2E(TestDevelopmentCommandsE2E):
    """Apply and up/down lifecycle cases."""

    def test_apply_with_docker_runs_migrations_in_container(
        self,
        tmp_path,
        ensure_docker_running,
        local_core_wheelhouse_env,
        e2e_ports,
    ):
        """Apply with Docker auto-start should run migrations via backend container."""
        runner = CliRunner()
        project_name = _bounded_project_name(self._container_prefix(), "apply")
        port, frontend_port = e2e_ports
        resource_scope = self._container_prefix()
        env = {
            "PORT": port,
            "QS_FRONTEND_HOST_PORT": frontend_port,
            "_QS_E2E_CONTAINER_PREFIX": resource_scope,
            "_QS_E2E_RESOURCE_SCOPE": resource_scope,
            "QS_RESOURCE_PREFIX": resource_scope,
            "COMPOSE_PROJECT_NAME": resource_scope,
        }
        env["QS_FRONTEND_ORIGIN"] = f"http://127.0.0.1:{env['QS_FRONTEND_HOST_PORT']}"

        with runner.isolated_filesystem(temp_dir=tmp_path):
            # package(default) -> theme=1(showcase_react) -> modules(skip)
            # -> docker.start=Y -> docker.build=Y -> create_superuser=Y -> save=Y
            plan_input = "\n1\n\nY\nY\nY\nY\n"
            result = runner.invoke(cli, ["plan", project_name], input=plan_input)
            assert result.exit_code == 0, f"plan failed: {result.output}"

            original_cwd = os.getcwd()
            os.chdir(project_name)

            try:
                # show_docker_output=N -> proceed=Y
                apply_input = "n\ny\n"
                result = runner.invoke(
                    cli,
                    ["apply"],
                    input=apply_input,
                    env=env,
                )

                assert result.exit_code == 0, f"apply failed: {result.output}"
                assert "Running migrations (Docker)" in result.output
                assert 'localhost" (127.0.0.1), port 5432' not in result.output
                assert "Migrations failed" not in result.output

            finally:
                if not _retain_e2e_resources():
                    runner.invoke(cli, ["down", "--volumes"], env=env)
                os.chdir(original_cwd)

    def test_up_down_lifecycle(self, test_project, ensure_docker_running, docker_env):
        """Test container lifecycle: up → down → up again."""
        runner = CliRunner()
        project_path = test_project

        import os

        original_cwd = os.getcwd()
        os.chdir(project_path)

        try:
            # First up
            result = runner.invoke(cli, ["up"], env=docker_env)
            assert result.exit_code == 0
            # Bounded poll instead of fixed sleep
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container did not become running within 40s"

            # Down
            result = runner.invoke(cli, ["down"], env=docker_env)
            assert result.exit_code == 0
            wait_for_port_release(int(docker_env.get("PORT", "8000")), timeout=5.0)

            # Second up (verify can restart)
            result = runner.invoke(cli, ["up"], env=docker_env)
            assert result.exit_code == 0
            if not self._wait_for_container_running(
                self._backend_container_name(), timeout=40.0
            ):
                self._emit_container_diagnostics(str(project_path))
                assert False, "Backend container (2nd up) did not become running"

            # Final cleanup (retained in no-cleanup mode)
            if not _retain_e2e_resources():
                result = runner.invoke(cli, ["down"], env=docker_env)
                assert result.exit_code == 0

        finally:
            os.chdir(original_cwd)


@pytest.mark.e2e
class TestDevelopmentCommandsIntegration:
    """Integration tests for development commands with Docker."""

    @pytest.fixture
    def generated_project(self, tmp_path):
        """Generate and prepare a project for testing."""
        generator = ProjectGenerator(theme="showcase_react")
        project_name = "integration_test"
        project_path = tmp_path / project_name

        generator.generate(project_name, project_path)
        yield project_path

        # Cleanup
        if _retain_e2e_resources():
            return
        try:
            _cleanup_labelled_resources(_worker_resource_scope())
        except Exception as error:
            raise RuntimeError(
                f"labelled integration cleanup failed: {error}"
            ) from error

    def test_docker_compose_configuration_valid(self, generated_project):
        """Verify docker-compose.yml is valid and parseable."""
        result = subprocess.run(
            [*get_docker_compose_command(), "config"],
            cwd=generated_project,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, f"docker compose config invalid: {result.stderr}"

    def test_compose_project_name_matches_compose(self, tmp_path):
        """The CLI resolves the same default project name Docker Compose does."""
        project = tmp_path / "Some.Project"
        project.mkdir()
        (project / "docker-compose.yml").write_text(
            "services:\n  probe:\n    image: alpine\n"
        )
        # The E2E runner exports COMPOSE_PROJECT_NAME for lane isolation.  A
        # directory-default comparison must not inherit that override.
        compose_environment = {
            key: value
            for key, value in os.environ.items()
            if key != "COMPOSE_PROJECT_NAME"
        }
        result = subprocess.run(
            [*get_docker_compose_command(), "config", "--format", "json"],
            cwd=project,
            capture_output=True,
            text=True,
            check=True,
            env=compose_environment,
        )

        assert json.loads(result.stdout)["name"] == compose_project_name(project)

    def test_project_structure_supports_docker_workflow(self, generated_project):
        """Verify project has all files needed for Docker workflow."""
        required_files = [
            "docker-compose.yml",
            "Dockerfile",
            ".dockerignore",
            "manage.py",
        ]

        for file in required_files:
            assert (generated_project / file).exists(), f"Missing required file: {file}"

    def test_environment_files_present(self, generated_project):
        """Verify environment configuration files exist."""
        # Should have example env file
        env_example = generated_project / ".env.example"
        if env_example.exists():
            content = env_example.read_text()
            # Should have essential config
            assert len(content) > 0
