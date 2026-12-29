"""Process-level controls for the same-home Compose admission guard."""

import json
import os
from pathlib import Path
import select
import shutil
import socket
import subprocess
import sys
import time
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import Mock, patch

import click
import pytest
from click.testing import CliRunner, Result

from quickscale_cli.commands import (
    _development_identity,
    _development_up_errors,
    _steps,
    _steps_docker,
    development_commands,
)
from quickscale_cli.commands._types import ApplyContext
from quickscale_cli.utils import _compose_start_lock
from quickscale_cli.utils._compose_start_lock import (
    NamespaceBusy,
    first_start_lock,
    record_docker_effect,
)
from quickscale_cli.utils.project_manager import ProjectContainerNotFoundError
from quickscale_core.apply import (
    APPLY_STEPS,
    LedgerManager,
    RecoveryLedger,
    ResumeCheckpoint,
    build_apply_intent,
)
from quickscale_core.generator import ProjectGenerator
from quickscale_core.schema.config_schema import (
    DockerConfig,
    ProjectConfig,
    QuickScaleConfig,
)
from quickscale_core.schema.state_schema import (
    ProjectState,
    QuickScaleState,
    StateManager,
)


def test_parent_exit_keeps_namespace_closed_to_another_checkout(tmp_path):
    """A contender refuses even after the owning process loses its flock."""
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    env = {**os.environ, "HOME": str(tmp_path)}
    effect = (
        "import sys; print('ready', flush=True); "
        "sys.stdin.readline(); print('settled', flush=True)"
    )
    owner = f"""
import subprocess, sys
from quickscale_cli.utils._compose_start_lock import first_start_lock, record_docker_effect
with first_start_lock('shared'):
    with record_docker_effect('shared'):
        subprocess.run([sys.executable, '-c', {effect!r}], check=True)
"""
    contender = """
from quickscale_cli.utils._compose_start_lock import NamespaceBusy, first_start_lock
try:
    with first_start_lock('shared', blocking=False):
        print('admitted')
except NamespaceBusy as error:
    print(error)
    raise SystemExit(3)
"""

    def contend() -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed test command
            [sys.executable, "-c", contender],
            cwd=second,
            env=env,
            text=True,
            capture_output=True,
            timeout=10,
        )

    with subprocess.Popen(  # noqa: S603 - fixed test command
        [sys.executable, "-c", owner],
        cwd=first,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    ) as parent:
        assert parent.stdout is not None and parent.stdin is not None
        try:
            assert select.select([parent.stdout], [], [], 10)[0]
            assert parent.stdout.readline().strip() == "ready"
            parent.kill()
            parent.wait(timeout=10)
            denied = contend()
            assert denied.returncode == 3
            assert "earlier apply may still be changing Docker" in denied.stdout
            parent.stdin.write("release\n")
            parent.stdin.flush()
            assert select.select([parent.stdout], [], [], 10)[0]
            assert parent.stdout.readline().strip() == "settled"
        finally:
            parent.stdin.close()
            if parent.poll() is None:
                parent.kill()
    # Only an operator who has confirmed the effect finished clears the marker.
    assert contend().returncode == 3
    (marker,) = (tmp_path / ".cache/quickscale/locks").glob("*.pending")
    marker.unlink()
    admitted = contend()
    assert (admitted.returncode, admitted.stdout.strip()) == (0, "admitted")


def test_successful_effect_releases_namespace(tmp_path: Path, monkeypatch):
    """Normal completion permits another apply without operator intervention."""
    monkeypatch.setenv("HOME", str(tmp_path))
    with first_start_lock("shared"):
        with record_docker_effect("shared"), pytest.raises(NamespaceBusy):
            with first_start_lock("shared", blocking=False):
                pytest.fail("Contender acquired the incumbent namespace")
    with first_start_lock("shared", blocking=False):
        assert not tuple(tmp_path.rglob("*.pending"))


def test_port_conflict_guidance_preserves_both_namespaces(capsys):
    """Preflight and Compose failure both offer inspection, not mutation."""
    _development_identity._show_port_conflict_error(8000)
    preflight = capsys.readouterr().err
    _development_up_errors._handle_up_error(
        subprocess.CalledProcessError(
            1,
            ["docker", "compose", "up"],
            stderr="Bind for 0.0.0.0:8000 failed: port is already allocated",
        )
    )
    assert capsys.readouterr().err == preflight
    assert "check for an interrupted apply in both namespaces" in preflight
    assert "Docker operations have settled" in preflight
    assert not any(command in preflight for command in ("kill", "down", "fuser"))


def _invoke_manage(*, evidence: bool) -> Result:
    """Invoke ``manage migrate`` with or without an apply-handed evidence env."""
    env = {}
    if evidence:
        env[_steps_docker._docker_evidence.DOCKER_EVIDENCE_ENV_VAR] = "{}"
    return CliRunner().invoke(development_commands.manage, ["migrate"], env=env)


def _patch_manage_failure(monkeypatch, failure) -> None:
    monkeypatch.setattr(
        development_commands, "_validate_project_and_docker", lambda: True
    )
    monkeypatch.setattr(
        development_commands, "_manage_backend_container", lambda: "backend"
    )
    monkeypatch.setattr(
        development_commands,
        "_run_docker_exec_command",
        Mock(side_effect=failure),
    )


def test_apply_migration_child_failure_does_not_recommend_startup(monkeypatch):
    """An unsuccessful Docker exec can leave work in flight after child exit."""
    _patch_manage_failure(
        monkeypatch, subprocess.CalledProcessError(1, ["docker", "exec"])
    )
    result = _invoke_manage(evidence=True)
    assert result.exit_code == 1
    assert (
        "have settled" in result.stderr
        and "pending-operation procedure" in result.stderr
    )
    assert "quickscale up" not in result.stderr


def test_apply_migration_child_nonone_exit_keeps_settlement_guidance(monkeypatch):
    """A non-1 Docker exec exit is normalized to a command failure."""
    _patch_manage_failure(
        monkeypatch, subprocess.CalledProcessError(125, ["docker", "exec"])
    )
    result = _invoke_manage(evidence=True)
    assert result.exit_code == 1
    assert "Command failed (exit code: 125)" in result.stderr
    assert (
        "have settled" in result.stderr
        and "pending-operation procedure" in result.stderr
    )
    assert "quickscale up" not in result.stderr


def test_apply_migration_child_interruption_keeps_settlement_guidance(monkeypatch):
    """An interrupted apply-owned exec can leave its Docker effect in flight."""
    _patch_manage_failure(monkeypatch, KeyboardInterrupt())
    result = _invoke_manage(evidence=True)
    assert result.exit_code == 130
    assert (
        "have settled" in result.stderr
        and "pending-operation procedure" in result.stderr
    )
    assert "quickscale up" not in result.stderr


def test_apply_migration_child_lookup_failure_keeps_settlement_guidance(monkeypatch):
    """The backend lookup path carries the same apply-owned guidance."""
    monkeypatch.setattr(
        development_commands, "_validate_project_and_docker", lambda: True
    )
    monkeypatch.setattr(
        development_commands,
        "_manage_backend_container",
        Mock(side_effect=ProjectContainerNotFoundError("backend container not found")),
    )
    result = _invoke_manage(evidence=True)
    assert result.exit_code == 1
    assert (
        "have settled" in result.stderr
        and "pending-operation procedure" in result.stderr
    )
    assert "quickscale up" not in result.stderr


def test_standalone_manage_nonone_exit_keeps_plain_failure(monkeypatch):
    """A standalone non-1 failure exits one and gains no startup advice."""
    _patch_manage_failure(
        monkeypatch, subprocess.CalledProcessError(125, ["docker", "exec"])
    )
    result = _invoke_manage(evidence=False)
    assert result.exit_code == 1
    assert "Command failed (exit code: 125)" in result.stderr
    assert "quickscale up" not in result.stderr


def test_migration_only_retry_refuses_pending_effect_before_verification(
    tmp_path, monkeypatch
):
    """A saved migration step participates in the same namespace admission."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        _steps_docker._docker_evidence, "is_current_evidence", Mock(return_value=True)
    )
    verify = Mock()
    monkeypatch.setattr(_steps_docker._docker_evidence, "verify_evidence", verify)
    abort = Mock(side_effect=InterruptedError)
    monkeypatch.setattr(
        _steps_docker._finalize, "_abort_after_post_embed_failure", abort
    )
    with first_start_lock("shared"), pytest.raises(InterruptedError):
        with record_docker_effect("shared"):
            raise InterruptedError
    checkpoint = Mock()
    with pytest.raises(InterruptedError):
        _steps_docker._run_migration_step(
            SimpleNamespace(output_path=tmp_path),
            post_embed_state=None,
            checkpoint_tree_id=None,
            should_auto_start_docker=True,
            docker_started=None,
            should_run_local_migrations=False,
            should_run=lambda step_id: step_id == "database migrations",
            checkpoint_step=checkpoint,
            saved_evidence={"compose": {"project": "shared"}, "database": {}},
        )
    verify.assert_not_called()
    checkpoint.assert_not_called()
    assert ".pending" in abort.call_args.kwargs["reason"]


def test_interrupted_startup_reports_marker_without_authorizing_attachment(
    tmp_path, monkeypatch
):
    """A plain retry reports the shared refusal before the checkout's own refusal."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(
        _steps_docker,
        "_resolve_startup_identity",
        lambda ctx: SimpleNamespace(identity=SimpleNamespace(project_name="shared")),
    )
    with first_start_lock("shared"), pytest.raises(InterruptedError):
        with record_docker_effect("shared"):
            raise InterruptedError

    def retry():
        with ExitStack() as lock:
            _steps_docker._startup_preflight(
                None, lock=lock, saved_evidence=None, startup_attempted=True
            )

    with pytest.raises(_steps_docker._StartupRefusal, match=r"Keep .*\.pending"):
        retry()
    (marker,) = tmp_path.rglob("*.pending")
    marker.unlink()
    with pytest.raises(
        _steps_docker._StartupRefusal, match="without saved target evidence"
    ):
        retry()


@pytest.mark.parametrize("mode", ["quiet-up", "verbose-up", "migration"])
def test_rendered_compose_child_preserves_refusal_after_parent_exit(tmp_path, mode):
    """Exercise the nested startup and migration commands without daemon effects."""
    migration = mode == "migration"
    docker = shutil.which("docker")
    if (
        not docker
        or subprocess.run(  # noqa: S603 - read-only Compose capability probe
            [docker, "compose", "version"], capture_output=True, timeout=10
        ).returncode
    ):
        pytest.skip("Docker Compose v2 is needed to render the stock model")
    first, second = tmp_path / "first", tmp_path / "second"
    ProjectGenerator(theme="showcase_react").generate("recovery", first)
    (first / "quickscale.yml").write_text(
        'version: "1"\nproject:\n  slug: recovery\n  package: recovery\n'
        "  theme: showcase_react\nmodules: {}\ndocker:\n  build: false\n"
    )
    shutil.copyfile(first / ".env.example", first / ".env")
    shutil.copytree(first, second)
    shim = tmp_path / "docker"
    shim.write_text(
        f"#!{sys.executable}\n"
        + f"""
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
root = Path({str(tmp_path)!r})
database_probe = {_steps_docker._docker_evidence._DJANGO_DATABASE_SCRIPT!r}
database_exists = {migration!r}
def hold_effect():
    (root / (Path.cwd().name + '.effect')).touch()
    for _ in range(1000):
        if (root / 'release').exists():
            (root / (Path.cwd().name + '.settled')).touch()
            return
        time.sleep(0.02)
    raise SystemExit('test did not release Docker effect')

compose_read = args in (['compose', 'version'], ['compose', 'config', '--format', 'json'])
db_probe = (args[:7] == ['exec', '-e', 'QS_RUNTIME_DB_URL=', '-e',
            'QS_PRIVILEGED_COMMAND=migrate', 'test_backend', 'python']
            and len(args) == 11 and args[7:10] == ['manage.py', 'shell', '-c']
            and args[10] == database_probe)
if compose_read:
    os.execv({docker!r}, [{docker!r}, *args])
project_filter = 'label=com.docker.compose.project=shared-recovery'
startup_ps = ['ps', '--all', '--quiet', '--filter', project_filter]
service_probes = [
    ['ps', '--filter', project_filter, '--filter', 'label=com.docker.compose.service=' + service,
     '--filter', 'label=com.docker.compose.oneoff=False', '--format', '{{{{.Names}}}}']
    for service in ('backend', 'db')
]
volume_probes = [
    ['volume', 'inspect', '--format', '{{{{json .}}}}', 'shared-recovery_' + volume]
    for volume in ('postgres_data', 'static_volume', 'media_volume')
]
container_probes = [['inspect', '--type', 'container', name] for name in ('test_db', 'test_backend')]
read_only = (args in (['info'], ['info', '--format', '{{{{.ID}}}}'], startup_ps)
    or args in service_probes or args in volume_probes or args in container_probes
    or args[:2] == ['volume', 'ls'] or (database_exists and db_probe))
if not read_only:
    with (root / (Path.cwd().name + '.mutations')).open('a') as log:
        log.write(json.dumps(args) + '\\n')
if args[:1] == ['info']:
    print('replacement-daemon' if (root / 'replace-daemon').exists() else 'isolated-daemon')
elif args[:1] == ['ps']:
    if database_exists:
        service = next(arg.split('=')[-1] for arg in args if arg.startswith('label=com.docker.compose.service='))
        print('test_' + service)
elif args[:2] == ['volume', 'ls']:
    print('')
elif args[:2] == ['volume', 'inspect']:
    if not database_exists:
        print('no such volume', file=sys.stderr)
        raise SystemExit(1)
    name = args[-1]
    print(json.dumps(dict(Name=name, Driver='local', CreatedAt='2026-01-01T00:00:00Z', Labels={{
        'com.docker.compose.project': 'shared-recovery',
        'com.docker.compose.volume': name.removeprefix('shared-recovery_'),
    }})))
elif database_exists and args[:1] == ['inspect']:
    name = args[-1]
    print(json.dumps([dict(Name='/' + name, Id=name + '-id',
        Mounts=[dict(Type='volume', Name='shared-recovery_postgres_data', Destination='/var/lib/postgresql')],
        NetworkSettings={{'Networks': {{'default': {{'IPAddress': '192.0.2.2'}}}}}},
    )]))
elif database_exists and db_probe:
    print('QSDATABASE=recovery', 'QSUSER=postgres', 'QSSYSTEM=123456789',
          ('QSDBOID=16385' if (root / 'replace-database').exists() else 'QSDBOID=16384'),
          'QSSERVER=192.0.2.2', 'QSDATADIR=/var/lib/postgresql/18/docker', sep='\\n')
elif database_exists and args[:1] == ['exec'] and args[-2:] == ['manage.py', 'migrate']:
    assert 'test_backend-id' in args
    hold_effect()
elif args[:1] == ['compose'] and 'up' in args:
    (root / (Path.cwd().name + '.startup')).touch()
    assert not database_exists
    assert args[args.index('--project-name') + 1] == 'shared-recovery'
    assert args[args.index('-f') + 1] == '-'
    assert os.environ['COMPOSE_DISABLE_ENV_FILE'] == '1'
    model = json.load(sys.stdin)
    assert {{'backend', 'db'}} <= model['services'].keys()
    hold_effect()
else:
    raise SystemExit(f'unexpected Docker command: {{args}}')
"""
    )
    shim.chmod(0o700)
    with socket.socket() as port_probe:
        port_probe.bind(("127.0.0.1", 0))
        port = port_probe.getsockname()[1]
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "COMPOSE_PROJECT_NAME": "shared-recovery",
        "PORT": str(port),
    }
    adapter = f"""
from contextlib import ExitStack
from pathlib import Path
import sys
from types import SimpleNamespace
import click
from quickscale_cli.commands import _steps, _steps_docker as steps
from quickscale_core.apply import APPLY_STEPS, LedgerManager, RecoveryLedger, ResumeCheckpoint, StepProgress, build_apply_intent
from quickscale_core.schema.config_schema import DockerConfig, ProjectConfig, QuickScaleConfig
from quickscale_core.schema.state_schema import ProjectState, QuickScaleState, StateManager
ctx = SimpleNamespace(output_path=Path.cwd(), qs_config=SimpleNamespace(docker=SimpleNamespace(build=False)))
try:
    if {migration!r}:
        config = QuickScaleConfig(version='1', project=ProjectConfig(
            slug='recovery', package='recovery', theme='showcase_react',
        ), docker=DockerConfig(start=True, build=False))
        states = StateManager(Path.cwd())
        if sys.argv[1:] == ['capture']:
            preflight = steps._resolve_startup_identity(ctx)
            evidence = steps._docker_evidence.build_evidence(
                preflight.identity, environment=preflight.environment, include_database=True,
            )
            assert steps._docker_evidence.is_current_evidence(evidence)
            states.save(QuickScaleState(version='1', project=ProjectState(
                slug='recovery', package='recovery', theme='showcase_react',
            )))
            LedgerManager(Path.cwd()).save(RecoveryLedger(
                git_index_checkpoint='abc123',
                resume_checkpoint=ResumeCheckpoint(checkpoint_tree_id='abc123', resume_step_id=APPLY_STEPS[12].step_id),
                step_progress={{step.step_id: StepProgress(step_id=step.step_id, status='completed') for step in APPLY_STEPS[:12]}},
                intent=build_apply_intent(config).to_record(), first_provision=False, docker_evidence=evidence,
            ))
            raise SystemExit(0)
        ctx.qs_config = config
        ctx.existing_state = states.load()
        ctx.delta = SimpleNamespace(modules_to_add=[])
        ctx.has_pending_post_embed_recovery = True
        # Stop at the next phase so the real checkpoint remains observable.
        _steps._run_final_apply_steps = lambda *args, **kwargs: None
        _steps._context._enforce_post_write_adoption = lambda ctx: None
        _steps._finalize._confirm_destructive_remote_phase = lambda **kwargs: None
        _steps._execute_apply_steps_locked(
            ctx, force=False, no_docker=False, no_modules=False, has_pending_post_embed_recovery=True,
        )
    else:
        steps._docker_evidence.build_evidence = lambda *args, **kwargs: {{}}
        with ExitStack() as lock:
            steps._start_under_namespace(
                ctx, lock=lock, saved_evidence=None,
                startup_attempted=False, verbose_docker={mode == "verbose-up"!r}, checkpoint_tree_id=None,
                checkpoint_step=lambda *args, **kwargs: None, mark_startup_attempted=None,
            )
except (steps._StartupRefusal, click.Abort) as error:
    print(error, end='')
    raise SystemExit(3)
"""

    def await_path(path, parent=None):
        for _ in range(400):
            if path.exists():
                return
            if parent is not None and parent.poll() is not None:
                pytest.fail(
                    f"Startup exited before the Docker effect: {log.read_text()}"
                )
            time.sleep(0.025)
        pytest.fail(f"Missing {path.name}: {log.read_text()}")

    def run_from(checkout, *args):
        return subprocess.run(  # noqa: S603 - fixed test command
            [sys.executable, "-c", adapter, *args],
            cwd=checkout,
            env=env,
            capture_output=True,
            text=True,
            timeout=30,
        )

    if migration:
        for checkout in (first, second):
            captured = run_from(checkout, "capture")
            assert captured.returncode == 0, captured.stdout + captured.stderr

    def assert_resume_step(checkout, step):
        if migration:
            ledger = LedgerManager(checkout).load()
            assert ledger is not None and ledger.resume_checkpoint is not None
            assert (
                ledger.resume_checkpoint.resume_step_id == APPLY_STEPS[step - 1].step_id
            )

    def assert_refusal_has_no_effect():
        assert not (tmp_path / "second.mutations").exists()
        assert not (tmp_path / "second.effect").exists()
        assert not (tmp_path / "second.startup").exists()
        assert_resume_step(second, 13)

    log = tmp_path / "owner.log"
    with (
        log.open("w") as output,
        subprocess.Popen(  # noqa: S603 - fixed test command
            [sys.executable, "-c", adapter],
            cwd=first,
            env=env,
            stdout=output,
            stderr=subprocess.STDOUT,
        ) as parent,
    ):
        try:
            await_path(tmp_path / "first.effect", parent)
            parent.kill()
            parent.wait(timeout=10)
            denied = run_from(second)
            assert denied.returncode == 3, denied.stderr
            assert "earlier apply may still be changing Docker" in denied.stdout
            assert_refusal_has_no_effect()
            assert_resume_step(first, 13)
        finally:
            (tmp_path / "release").touch()
            if parent.poll() is None:
                parent.kill()
    await_path(tmp_path / "first.settled")
    assert run_from(second).returncode == 3
    assert_refusal_has_no_effect()
    (marker,) = tmp_path.rglob("*.pending")
    marker.unlink()
    if migration:
        replacement = tmp_path / "replace-daemon"
        replacement.touch()
        mismatched = run_from(second)
        replacement.unlink()
        assert mismatched.returncode == 3, mismatched.stderr
        assert "Docker daemon changed" in mismatched.stdout
        assert_refusal_has_no_effect()
        replacement = tmp_path / "replace-database"
        replacement.touch()
        mismatched = run_from(second)
        replacement.unlink()
        assert mismatched.returncode == 3, mismatched.stderr
        assert "database target changed" in mismatched.stdout
        assert "pending-operation procedure" in mismatched.stdout
        assert "docker compose start" not in mismatched.stdout
        assert_refusal_has_no_effect()
    if migration:
        denied_owner = run_from(second)
        assert denied_owner.returncode == 3, denied_owner.stderr
        assert "claimed by the checkout" in (denied_owner.stdout + denied_owner.stderr)
        assert not (tmp_path / "second.startup").exists()
        assert not (tmp_path / "second.mutations").exists()
        admitted = run_from(first)
        assert admitted.returncode == 0, admitted.stdout + admitted.stderr
        assert (tmp_path / "first.settled").is_file()
        assert not (tmp_path / "first.startup").exists()
        assert_resume_step(first, 14)
        mutations = (tmp_path / "first.mutations").read_text().splitlines()
        assert json.loads(mutations[-1]) == [
            "exec",
            "-e",
            "QS_RUNTIME_DB_URL=",
            "-e",
            "QS_PRIVILEGED_COMMAND=migrate",
            "test_backend-id",
            "python",
            "manage.py",
            "migrate",
        ]
    else:
        denied_owner = run_from(second)
        assert denied_owner.returncode == 3, denied_owner.stderr
        assert "claimed by the checkout" in (denied_owner.stdout + denied_owner.stderr)
        assert not (tmp_path / "second.startup").exists()
        assert not (tmp_path / "second.mutations").exists()
        owner_admitted = run_from(first)
        assert owner_admitted.returncode == 0, (
            owner_admitted.stdout + owner_admitted.stderr
        )
        assert (tmp_path / "first.startup").exists()


def test_completed_migration_checkpoint_reproves_the_live_target(tmp_path):
    """Production migration writes the step-14 ledger the restart must prove."""
    docker = shutil.which("docker")
    if (
        not docker
        or subprocess.run(  # noqa: S603 - read-only Compose capability probe
            [docker, "compose", "version"], capture_output=True, timeout=10
        ).returncode
    ):
        pytest.skip("Docker Compose v2 is needed to render the stock model")
    project = tmp_path / "recovery"
    ProjectGenerator(theme="showcase_react").generate("recovery", project)
    (project / "quickscale.yml").write_text(
        'version: "1"\nproject:\n  slug: recovery\n  package: recovery\n'
        "  theme: showcase_react\nmodules: {}\ndocker:\n  build: false\n"
    )
    shutil.copyfile(project / ".env.example", project / ".env")
    # The simulated history already completed the lock/install step:
    # supply the resolved lock and installed distributions it implies.
    (project / "poetry.lock").write_text(
        '[[package]]\nname = "quickscale-core"\nversion = "0.91.0"\n'
        '[[package]]\nname = "quickscale-ui"\nversion = "0.91.0"\n'
    )
    venv_bin = project / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    fake_python = venv_bin / "python"
    fake_python.write_text(
        '#!/bin/sh\nprintf "%s\\n" '
        '\'{"quickscale-core": "0.91.0", "quickscale-ui": "0.91.0"}\'\n'
    )
    fake_python.chmod(0o755)
    shim = tmp_path / "docker"
    shim.write_text(
        f"#!{sys.executable}\n"
        + f"""
import fcntl, hashlib, json, os, sys
from pathlib import Path
args = sys.argv[1:]
root = Path({str(tmp_path)!r})
database_probe = {_steps_docker._docker_evidence._DJANGO_DATABASE_SCRIPT!r}
if args in (['compose', 'version'], ['compose', 'config', '--format', 'json']):
    os.execv({docker!r}, [{docker!r}, *args])
project_filter = 'label=com.docker.compose.project=shared-recovery'
startup_ps = ['ps', '--all', '--quiet', '--filter', project_filter]
service_probes = [
    ['ps', '--filter', project_filter, '--filter', 'label=com.docker.compose.service=' + service,
     '--filter', 'label=com.docker.compose.oneoff=False', '--format', '{{{{.Names}}}}']
    for service in ('backend', 'db')
]
volume_probes = [
    ['volume', 'inspect', '--format', '{{{{json .}}}}', 'shared-recovery_' + volume]
    for volume in ('postgres_data', 'static_volume', 'media_volume')
]
container_probes = [['inspect', '--type', 'container', name] for name in ('test_db', 'test_backend')]
db_probe = (args[:7] == ['exec', '-e', 'QS_RUNTIME_DB_URL=', '-e',
            'QS_PRIVILEGED_COMMAND=migrate', 'test_backend', 'python']
            and len(args) == 11 and args[7:10] == ['manage.py', 'shell', '-c']
            and args[10] == database_probe)
migration = args[:1] == ['exec'] and args[-2:] == ['manage.py', 'migrate']
read_only = (args in (['info'], ['info', '--format', '{{{{.ID}}}}'], startup_ps)
    or args in service_probes or args in volume_probes or args in container_probes
    or db_probe)
if not read_only:
    with (root / 'mutations').open('a') as log:
        log.write(json.dumps(args) + '\\n')
if args[:1] == ['info']:
    if (root / 'require-lock').exists():
        digest = hashlib.sha256(b'shared-recovery').hexdigest()[:16]
        lock_file = root / '.cache' / 'quickscale' / 'locks' / f'quickscale-compose-{{digest}}.lock'
        if not lock_file.is_file():
            raise SystemExit(91)
        try:
            fcntl.flock(lock_file.open('rb'), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            pass
        else:
            raise SystemExit(91)
    print('replacement-daemon' if (root / 'replace-daemon').exists() else 'isolated-daemon')
elif args[:1] == ['ps']:
    service = next(arg.split('=')[-1] for arg in args if arg.startswith('label=com.docker.compose.service='))
    print('test_' + service)
elif args[:2] == ['volume', 'inspect']:
    name = args[-1]
    print(json.dumps(dict(Name=name, Driver='local', CreatedAt='2026-01-01T00:00:00Z', Labels={{
        'com.docker.compose.project': 'shared-recovery',
        'com.docker.compose.volume': name.removeprefix('shared-recovery_'),
    }})))
elif args[:1] == ['inspect']:
    name = args[-1]
    print(json.dumps([dict(Name='/' + name, Id=name + '-id',
        Mounts=[dict(Type='volume', Name='shared-recovery_postgres_data', Destination='/var/lib/postgresql')],
        NetworkSettings={{'Networks': {{'default': {{'IPAddress': '192.0.2.2'}}}}}},
    )]))
elif migration:
    raise SystemExit(0)
elif db_probe:
    print('QSDATABASE=recovery', 'QSUSER=postgres', 'QSSYSTEM=123456789',
          ('QSDBOID=16385' if (root / 'replace-database').exists() else 'QSDBOID=16384'),
          'QSSERVER=192.0.2.2', 'QSDATADIR=/var/lib/postgresql/18/docker', sep='\\n')
else:
    raise SystemExit(f'unexpected Docker command: {{args}}')
"""
    )
    shim.chmod(0o700)
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "COMPOSE_PROJECT_NAME": "shared-recovery",
    }
    adapter = """
from pathlib import Path
import sys
from types import SimpleNamespace
import click
from quickscale_cli.commands import _context, _steps, _steps_docker as steps
from quickscale_core.apply import (
    APPLY_STEPS, ApplyExecutor, LedgerManager, RecoveryLedger, ResumeCheckpoint,
    StepProgress, build_apply_intent,
)
from quickscale_core.schema.config_schema import DockerConfig, ProjectConfig, QuickScaleConfig
from quickscale_core.schema.state_schema import ProjectState, QuickScaleState, StateManager
root = Path.cwd()
config = QuickScaleConfig(version='1', project=ProjectConfig(
    slug='recovery', package='recovery', theme='showcase_react',
), docker=DockerConfig(start=True, build=False))
states = StateManager(root)
if sys.argv[1:] == ['capture']:
    preflight = steps._resolve_startup_identity(SimpleNamespace(output_path=root))
    evidence = steps._docker_evidence.build_evidence(
        preflight.identity, environment=preflight.environment, include_database=True,
    )
    assert steps._docker_evidence.is_current_evidence(evidence)
    states.save(QuickScaleState(version='1', project=ProjectState(
        slug='recovery', package='recovery', theme='showcase_react',
        project_contract='0.91.0',
    )))
    LedgerManager(root).save(RecoveryLedger(
        git_index_checkpoint='abc123',
        intent=build_apply_intent(config).to_record(),
        first_provision=True,
    ))
    executor = ApplyExecutor(root)
    executor.mark_docker_startup_attempted('shared-recovery')
    executor.checkpoint_step(
        APPLY_STEPS[11], docker_evidence=evidence,
        first_provision=False, docker_startup_attempted=False,
    )
    raise SystemExit(0)
if sys.argv[1:] == ['migrate']:
    ctx = SimpleNamespace(
        output_path=root, qs_config=config, existing_state=states.load(),
        delta=SimpleNamespace(modules_to_add=[]), has_pending_post_embed_recovery=True,
    )
    _steps._run_final_apply_steps = (
        lambda *args, **kwargs: (root.parent / (root.name + '.stopped')).touch()
    )
    _steps._context._enforce_post_write_adoption = lambda ctx: None
    _steps._finalize._confirm_destructive_remote_phase = lambda **kwargs: None
    try:
        _steps._execute_apply_steps_locked(
            ctx, force=False, no_docker=False, no_modules=False,
            has_pending_post_embed_recovery=True,
        )
    except click.Abort as error:
        print('ABORT', error, end='')
        raise SystemExit(3)
    raise SystemExit(0)
# The production checkpoint-to-resume path: real gates, admission and runner.
_steps._finalize._exec_step_railway_deploy = (
    lambda *args, **kwargs: (root.parent / (root.name + '.deploy')).touch()
)
_steps._finalize._display_next_steps = lambda *args, **kwargs: None
ctx = _context._prepare_apply_context(root / 'quickscale.yml')
try:
    _steps._execute_apply_steps(ctx, False, False, False, non_interactive=True)
except click.Abort as error:
    print('ABORT', error, end='')
    raise SystemExit(3)
"""

    def run(action: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed test command
            [sys.executable, "-c", adapter, action],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            timeout=90,
        )

    captured = run("capture")
    assert captured.returncode == 0, captured.stdout + captured.stderr
    (tmp_path / "require-lock").touch()
    migrated = run("migrate")
    assert migrated.returncode == 0, migrated.stdout + migrated.stderr
    assert (tmp_path / "recovery.stopped").exists()

    from quickscale_core.apply import LedgerManager

    persisted = LedgerManager(project).load()
    assert persisted is not None
    assert persisted.resume_checkpoint is not None
    assert persisted.resume_checkpoint.resume_step_id == APPLY_STEPS[13].step_id
    assert persisted.docker_namespace == "shared-recovery"
    assert isinstance(persisted.docker_evidence, dict)
    assert "database" in persisted.docker_evidence
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    compose_path = project / "docker-compose.yml"
    ledger_before = ledger_path.read_bytes()
    compose_before = compose_path.read_bytes()
    assert (tmp_path / "mutations").read_text().strip()
    (tmp_path / "mutations").unlink()

    (tmp_path / "replace-daemon").touch()
    mismatched = run("resume")
    (tmp_path / "replace-daemon").unlink()
    assert mismatched.returncode == 3, mismatched.stdout + mismatched.stderr
    assert "Docker daemon changed" in mismatched.stdout
    assert ledger_path.read_bytes() == ledger_before
    assert compose_path.read_bytes() == compose_before
    assert not (tmp_path / "recovery.deploy").exists()
    assert not (tmp_path / "mutations").exists()

    (tmp_path / "replace-database").touch()
    mismatched = run("resume")
    (tmp_path / "replace-database").unlink()
    assert mismatched.returncode == 3, mismatched.stdout + mismatched.stderr
    assert "database target changed" in mismatched.stdout
    assert ledger_path.read_bytes() == ledger_before
    assert not (tmp_path / "recovery.deploy").exists()
    assert not (tmp_path / "mutations").exists()

    admitted = run("resume")
    assert admitted.returncode == 0, admitted.stdout + admitted.stderr
    assert (tmp_path / "recovery.deploy").exists()
    assert not ledger_path.exists()
    assert not (tmp_path / "mutations").exists()


def test_attempt_binding_blocks_discard_under_a_changed_namespace(tmp_path):
    """A recorded attempt namespace rejects discard while its child may run."""
    project = tmp_path / "recovery"
    ProjectGenerator(theme="showcase_react").generate("recovery", project)
    (project / "quickscale.yml").write_text(
        'version: "1"\nproject:\n  slug: recovery\n  package: recovery\n'
        "  theme: showcase_react\nmodules: {}\ndocker:\n  build: false\n"
    )
    shutil.copyfile(project / ".env.example", project / ".env")
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "COMPOSE_PROJECT_NAME": "replacement",
    }
    adapter = """
from pathlib import Path
import sys
import time
import click
from quickscale_cli.commands import _context, _steps
from quickscale_cli.utils import _compose_start_lock
from quickscale_core.apply import (
    APPLY_STEPS, ApplyExecutor, LedgerManager, RecoveryLedger, ResumeCheckpoint,
    StepProgress, build_apply_intent,
)
from quickscale_core.schema.config_schema import DockerConfig, ProjectConfig, QuickScaleConfig
from quickscale_core.schema.state_schema import ProjectState, QuickScaleState, StateManager
root = Path.cwd()
config = QuickScaleConfig(version='1', project=ProjectConfig(
    slug='recovery', package='recovery', theme='showcase_react',
), docker=DockerConfig(start=True, build=False))
states = StateManager(root)
if sys.argv[1:] == ['capture']:
    states.save(QuickScaleState(version='1', project=ProjectState(
        slug='recovery', package='recovery', theme='showcase_react',
        project_contract='0.91.0',
    )))
    LedgerManager(root).save(RecoveryLedger(
        git_index_checkpoint='abc123',
        resume_checkpoint=ResumeCheckpoint(
            checkpoint_tree_id='abc123', resume_step_id=APPLY_STEPS[11].step_id,
        ),
        step_progress={step.step_id: StepProgress(step_id=step.step_id, status='completed') for step in APPLY_STEPS[:11]},
        intent=build_apply_intent(config).to_record(),
        first_provision=True,
    ))
    # The production callback binds the startup attempt to its namespace.
    ApplyExecutor(root).mark_docker_startup_attempted('shared-recovery')
    raise SystemExit(0)
if sys.argv[1:] == ['hold']:
    with _compose_start_lock.first_start_lock('shared-recovery'):
        with _compose_start_lock.record_docker_effect('shared-recovery'):
            (root.parent / ('hold-' + root.name)).touch()
            while not (root.parent / 'release').exists():
                time.sleep(0.02)
    raise SystemExit(0)
_steps._execute_apply_steps_locked = (
    lambda *args, **kwargs: (root.parent / (root.name + '.runner')).touch()
)
ctx = _context._prepare_apply_context(root / 'quickscale.yml')
ctx.discard_recovery = sys.argv[1:] == ['discard']
try:
    _steps._execute_apply_steps(ctx, False, False, False, non_interactive=True)
except click.Abort as error:
    print('ABORT', error, end='')
    raise SystemExit(3)
"""

    def run(action: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - fixed test command
            [sys.executable, "-c", adapter, action],
            cwd=project,
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    captured = run("capture")
    assert captured.returncode == 0, captured.stdout + captured.stderr
    ledger_path = project / ".quickscale" / "apply-recovery.yml"
    compose_path = project / "docker-compose.yml"
    ledger_before = ledger_path.read_bytes()
    compose_before = compose_path.read_bytes()

    with subprocess.Popen(  # noqa: S603 - fixed test command
        [sys.executable, "-c", adapter, "hold"],
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as parent:
        try:
            deadline = time.time() + 10
            while not (tmp_path / "hold-recovery").exists():
                if parent.poll() is not None:
                    raise AssertionError(parent.stdout.read() or "holder exited")
                if time.time() > deadline:
                    raise AssertionError("holder did not start")
                time.sleep(0.02)
            for action in ("resume", "discard"):
                denied = run(action)
                assert denied.returncode == 3, denied.stdout + denied.stderr
                assert "may still be changing Docker" in denied.stdout
                assert ledger_path.read_bytes() == ledger_before
                assert compose_path.read_bytes() == compose_before
                assert not (tmp_path / "recovery.runner").exists()
        finally:
            parent.kill()
            parent.wait(timeout=10)

    # After the parent exits its settlement marker still blocks both paths.
    for action in ("resume", "discard"):
        denied = run(action)
        assert denied.returncode == 3, denied.stdout + denied.stderr
        assert "may still be changing Docker" in denied.stdout
        assert ledger_path.read_bytes() == ledger_before
        assert compose_path.read_bytes() == compose_before
        assert not (tmp_path / "recovery.runner").exists()

    (marker,) = tmp_path.rglob("*.pending")
    marker.unlink()

    # After settlement the discard admits the recorded namespace and rebinds
    # the recovery pointer; only the stubbed runner is dispatched.
    admitted = run("discard")
    assert admitted.returncode == 0, admitted.stdout + admitted.stderr
    assert (tmp_path / "recovery.runner").exists()
    from quickscale_core.apply import LedgerManager

    rebound = LedgerManager(project).load()
    assert rebound is not None
    assert rebound.resume_checkpoint is None
    assert rebound.docker_startup_attempted is False


def test_startup_binding_survives_parent_exit_under_a_changed_namespace(tmp_path):
    """The real startup callback binds the attempt; a changed retry still waits."""
    docker = shutil.which("docker")
    if (
        not docker
        or subprocess.run(  # noqa: S603 - read-only Compose capability probe
            [docker, "compose", "version"], capture_output=True, timeout=10
        ).returncode
    ):
        pytest.skip("Docker Compose v2 is needed to render the stock model")
    project = tmp_path / "recovery"
    ProjectGenerator(theme="showcase_react").generate("recovery", project)
    (project / "quickscale.yml").write_text(
        'version: "1"\nproject:\n  slug: recovery\n  package: recovery\n'
        "  theme: showcase_react\nmodules: {}\ndocker:\n  build: false\n"
    )
    shutil.copyfile(project / ".env.example", project / ".env")
    shim = tmp_path / "docker"
    shim.write_text(
        f"#!{sys.executable}\n"
        + f"""
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
root = Path({str(tmp_path)!r})
if args in (['compose', 'version'], ['compose', 'config', '--format', 'json']):
    os.execv({docker!r}, [{docker!r}, *args])
project_filter = 'label=com.docker.compose.project=shared-recovery'
startup_ps = ['ps', '--all', '--quiet', '--filter', project_filter]
service_probes = [
    ['ps', '--filter', project_filter, '--filter', 'label=com.docker.compose.service=' + service,
     '--filter', 'label=com.docker.compose.oneoff=False', '--format', '{{{{.Names}}}}']
    for service in ('backend', 'db')
]
volume_probes = [
    ['volume', 'inspect', '--format', '{{{{json .}}}}', 'shared-recovery_' + volume]
    for volume in ('postgres_data', 'static_volume', 'media_volume')
]
if (
    args in (['info'], ['info', '--format', '{{{{.ID}}}}'], startup_ps)
    or args in service_probes
    or args[:2] == ['volume', 'ls']
):
    pass
elif args in volume_probes:
    print('no such volume', file=sys.stderr)
    raise SystemExit(1)
elif args[:1] == ['compose'] and 'up' in args:
    (root / (Path.cwd().name + '.startup')).touch()
    assert args[args.index('--project-name') + 1] == 'shared-recovery'
    assert args[args.index('-f') + 1] == '-'
    assert os.environ['COMPOSE_DISABLE_ENV_FILE'] == '1'
    for _ in range(1000):
        if (root / 'release').exists():
            (root / (Path.cwd().name + '.settled')).touch()
            raise SystemExit(0)
        time.sleep(0.02)
    raise SystemExit('test did not release Docker effect')
else:
    raise SystemExit(f'unexpected Docker command: {{args}}')
if args[:1] == ['info']:
    print('isolated-daemon')
else:
    print('')
"""
    )
    shim.chmod(0o700)
    # The generated .env pins PORT=8000; another project on this host may
    # already publish it, which would fail the production `up` preflight
    # before the fake Compose `up` this control exists to observe.
    with socket.socket() as port_probe:
        port_probe.bind(("0.0.0.0", 0))
        free_port = port_probe.getsockname()[1]
    env = {
        **os.environ,
        "HOME": str(tmp_path),
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "COMPOSE_PROJECT_NAME": "shared-recovery",
        "PORT": str(free_port),
    }
    adapter = """
from contextlib import ExitStack
from pathlib import Path
import sys
import click
from quickscale_cli.commands import _context, _steps, _steps_docker as steps
from quickscale_core.apply import (
    APPLY_STEPS, LedgerManager, RecoveryLedger, ResumeCheckpoint, StepProgress,
    build_apply_intent,
)
from quickscale_core.schema.config_schema import DockerConfig, ProjectConfig, QuickScaleConfig
from quickscale_core.schema.state_schema import ProjectState, QuickScaleState, StateManager
root = Path.cwd()
config = QuickScaleConfig(version='1', project=ProjectConfig(
    slug='recovery', package='recovery', theme='showcase_react',
), docker=DockerConfig(start=True, build=False))
states = StateManager(root)
if sys.argv[1:] == ['capture']:
    states.save(QuickScaleState(version='1', project=ProjectState(
        slug='recovery', package='recovery', theme='showcase_react',
        project_contract='0.91.0',
    )))
    LedgerManager(root).save(RecoveryLedger(
        git_index_checkpoint='abc123',
        resume_checkpoint=ResumeCheckpoint(
            checkpoint_tree_id='abc123', resume_step_id=APPLY_STEPS[11].step_id,
        ),
        step_progress={step.step_id: StepProgress(step_id=step.step_id, status='completed') for step in APPLY_STEPS[:11]},
        intent=build_apply_intent(config).to_record(),
        first_provision=True,
    ))
    raise SystemExit(0)
if sys.argv[1:] == ['startup']:
    # The production runner owns the attempt callback wiring.
    ctx = SimpleNamespace(
        output_path=root, qs_config=config, existing_state=states.load(),
        delta=SimpleNamespace(modules_to_add=[]), has_pending_post_embed_recovery=True,
    )
    _steps._context._enforce_post_write_adoption = lambda ctx: None
    _steps._finalize._confirm_destructive_remote_phase = lambda **kwargs: None
    _steps._execute_apply_steps_locked(
        ctx, force=False, no_docker=False, no_modules=False,
        has_pending_post_embed_recovery=True, non_interactive=True,
    )
    raise SystemExit(0)
_steps._execute_apply_steps_locked = (
    lambda *args, **kwargs: (root.parent / (root.name + '.runner')).touch()
)
ctx = _context._prepare_apply_context(root / 'quickscale.yml')
ctx.discard_recovery = sys.argv[1:] == ['discard']
try:
    _steps._execute_apply_steps(ctx, False, False, False, non_interactive=True)
except click.Abort as error:
    print('ABORT', error, end='')
    raise SystemExit(3)
"""
    adapter = adapter.replace(
        "from contextlib import ExitStack\n",
        "from contextlib import ExitStack\nfrom types import SimpleNamespace\n",
    )

    def run(action: str, *, env_override=None):
        run_env = dict(env)
        if env_override:
            run_env.update(env_override)
        return subprocess.run(  # noqa: S603 - fixed test command
            [sys.executable, "-c", adapter, action],
            cwd=project,
            env=run_env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    captured = run("capture")
    assert captured.returncode == 0, captured.stdout + captured.stderr
    ledger_path = project / ".quickscale" / "apply-recovery.yml"

    with subprocess.Popen(  # noqa: S603 - fixed test command
        [sys.executable, "-c", adapter, "startup"],
        cwd=project,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as parent:
        try:
            deadline = time.time() + 10
            while not (tmp_path / "recovery.startup").exists():
                if parent.poll() is not None:
                    raise AssertionError(parent.stdout.read() or "startup exited")
                if time.time() > deadline:
                    raise AssertionError("startup did not reach the shim")
                time.sleep(0.02)
            from quickscale_core.apply import LedgerManager

            attempted = LedgerManager(project).load()
            assert attempted is not None
            assert attempted.docker_startup_attempted is True
            assert attempted.docker_namespace == "shared-recovery"
            ledger_before = ledger_path.read_bytes()
            mounted_before = {
                name: (project / name).read_bytes()
                for name in ("db/init.sql", "manage.py", "docker-compose.yml")
            }
            parent.kill()
            parent.wait(timeout=10)
        finally:
            if parent.poll() is None:
                parent.kill()

    changed = {"COMPOSE_PROJECT_NAME": "replacement"}
    for action in ("resume", "discard"):
        denied = run(action, env_override=changed)
        assert denied.returncode == 3, denied.stdout + denied.stderr
        assert "may still be changing Docker" in denied.stdout
        assert ledger_path.read_bytes() == ledger_before
        for name, content in mounted_before.items():
            assert (project / name).read_bytes() == content
        assert not (tmp_path / "recovery.runner").exists()

    # The shim child is still alive; only operator-confirmed settlement clears
    # the marker.  Release the effect and keep the marker until the test does.
    (tmp_path / "release").touch()
    deadline = time.time() + 10
    while not (tmp_path / "recovery.settled").exists():
        if time.time() > deadline:
            raise AssertionError("Docker effect did not settle")
        time.sleep(0.02)
    (marker,) = tmp_path.rglob("*.pending")
    marker.unlink()

    admitted = run("discard", env_override=changed)
    assert admitted.returncode == 0, admitted.stdout + admitted.stderr
    assert (tmp_path / "recovery.runner").exists()
    from quickscale_core.apply import LedgerManager

    rebound = LedgerManager(project).load()
    assert rebound is not None
    assert rebound.docker_startup_attempted is False
    assert rebound.docker_namespace is None


def test_positional_legacy_evidence_round_trips_but_refuses_retry(tmp_path):
    """The historical evidence slot stays readable; Docker retry refuses it."""
    from quickscale_cli.commands import _steps_recovery

    project = tmp_path / "project"
    project.mkdir()
    legacy = {"fingerprint": "digest", "environment": {}}
    LedgerManager(project).save(
        RecoveryLedger(
            "abc123",
            ResumeCheckpoint(resume_step_id=APPLY_STEPS[13].step_id),
            None,
            None,
            legacy,
        )
    )

    loaded = LedgerManager(project).load()

    assert loaded is not None
    assert loaded.docker_evidence == legacy
    assert loaded.first_provision is None
    with pytest.raises(click.ClickException, match="cannot be proven"):
        _steps_recovery._resume_first_unsatisfied_step(
            SimpleNamespace(load_ledger=lambda: loaded), auto_docker=True
        )


def _ledger_evidence() -> dict:
    """Return one current-format Docker evidence record for the seeded ledger."""
    return {
        "version": 2,
        "captured_at": "2026-11-26T00:00:00+00:00",
        "compose": {"project": "demo", "digest": "a" * 64},
        "daemon": {"id": "daemon-id"},
        "volumes": [
            {
                "key": "postgres_data",
                "name": "demo_postgres_data",
                "created_at": "2026-11-26T00:00:00Z",
                "driver": "local",
            }
        ],
        "database": {
            "service": "db",
            "container": "demo_db",
            "backend_container": "demo_backend",
            "backend_container_id": "backend-id",
            "database": "demo",
            "system_identifier": "7412345678901234567",
            "database_oid": "16384",
            "user": "postgres",
            "storage_volume": "demo_postgres_data",
            "storage_target": "/var/lib/postgresql",
            "data_directory": "/var/lib/postgresql/18/docker",
        },
        "environment": {},
    }


def _seed_pending_migration_ledger(project: Path) -> dict:
    """Write the checkpoint and evidence a completed startup leaves for migration."""
    evidence = _ledger_evidence()
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint="abc123",
            resume_checkpoint=ResumeCheckpoint(resume_step_id=APPLY_STEPS[12].step_id),
            docker_evidence=evidence,
            docker_namespace="demo",
        )
    )
    return evidence


def _pending_migration_config() -> QuickScaleConfig:
    return QuickScaleConfig(
        version="1",
        project=ProjectConfig(slug="demo", package="demo", theme="showcase_react"),
        docker=DockerConfig(start=True, build=False, create_superuser=True),
    )


def _run_pending_migration(project: Path, *, checkpoint: Mock) -> None:
    """Run the migration stage of a pending apply against a stubbed target."""
    _steps_docker._run_migration_step(
        SimpleNamespace(output_path=project, qs_config=_pending_migration_config()),
        post_embed_state=None,
        checkpoint_tree_id="abc123",
        should_auto_start_docker=True,
        docker_started=True,
        should_run_local_migrations=False,
        should_run=lambda _: True,
        checkpoint_step=checkpoint,
        saved_evidence={"compose": {"project": "demo"}, "database": {}},
    )


def _verify_any_target(monkeypatch) -> None:
    monkeypatch.setattr(
        _steps_docker._docker_evidence,
        "verify_evidence",
        Mock(
            return_value=_steps_docker._docker_evidence.EvidenceCheck(
                True,
                identity=SimpleNamespace(config_digest="a" * 64),
                environment={},
            )
        ),
    )


def _assert_pending_state(project: Path, evidence: dict) -> None:
    """The pending marker and the retained recovery record both survive."""
    persisted = LedgerManager(project).load()
    assert persisted is not None
    assert persisted.resume_checkpoint is not None
    assert persisted.resume_checkpoint.resume_step_id == APPLY_STEPS[12].step_id
    assert persisted.docker_evidence == evidence
    assert persisted.docker_namespace == "demo"
    marker = _compose_start_lock._namespace_path("demo").with_suffix(".pending")
    assert marker.is_file()


def _failed_migration_child(project: Path, original):
    """Return the production wrapper with a child that exits without stderr."""

    def _run(
        path,
        *,
        compose_fingerprint=None,
        compose_environment=None,
        docker_evidence=None,
    ):
        with (
            patch(
                "quickscale_cli.utils._compose_identity.resolve_compose_identity",
                return_value=SimpleNamespace(config_digest=compose_fingerprint),
            ),
            patch.object(
                _steps_docker._runtime._git_ops,
                "_run_command",
                return_value=(False, ""),
            ),
        ):
            return original(
                path,
                compose_fingerprint=compose_fingerprint,
                compose_environment=compose_environment,
                docker_evidence=docker_evidence,
            )

    return _run


def test_failed_superuser_exec_keeps_pending_marker_and_checkpoint(
    tmp_path, monkeypatch, capsys
):
    """A failed post-migration exec exposes settlement before manual advice."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    monkeypatch.setattr(
        _steps_docker._runtime, "_run_migrations_in_docker", Mock(return_value=True)
    )
    monkeypatch.setattr(
        _steps_docker._development_up,
        "_handle_superuser_after_up",
        Mock(side_effect=subprocess.CalledProcessError(1, ["docker", "exec"])),
    )
    checkpoint = Mock()

    with pytest.raises(click.Abort):
        _run_pending_migration(project, checkpoint=checkpoint)

    output = capsys.readouterr().out
    assert "superuser creation failed" in output
    assert "have settled" in output
    assert "pending-operation procedure" in output
    assert output.index("have settled") < output.index(
        "quickscale manage createsuperuser"
    )
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_unproven_superuser_probe_keeps_pending_marker_and_checkpoint(
    tmp_path, monkeypatch, capsys
):
    """A Docker status probe without an outcome stops before a second exec."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    monkeypatch.setattr(
        _steps_docker._runtime, "_run_migrations_in_docker", Mock(return_value=True)
    )
    monkeypatch.setattr(
        _steps_docker._development_up,
        "get_backend_container_name",
        lambda **kwargs: "backend",
    )
    monkeypatch.setattr(
        _steps_docker._development_up,
        "_superuser_exists_in_backend",
        lambda container: None,
    )
    monkeypatch.setattr(_steps_docker._development_up, "is_interactive", lambda: False)
    checkpoint = Mock()

    with pytest.raises(click.Abort):
        _run_pending_migration(project, checkpoint=checkpoint)

    output = capsys.readouterr().out
    assert "superuser status probe" in output
    assert "pending-operation procedure" in output
    assert "quickscale manage createsuperuser" not in output
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_unproven_superuser_lookup_keeps_pending_marker_and_checkpoint(
    tmp_path, monkeypatch, capsys
):
    """A failed backend lookup during apply stops before manual advice."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    monkeypatch.setattr(
        _steps_docker._runtime, "_run_migrations_in_docker", Mock(return_value=True)
    )
    monkeypatch.setattr(
        _steps_docker._development_up,
        "get_backend_container_name",
        Mock(side_effect=ProjectContainerNotFoundError("backend container not found")),
    )
    checkpoint = Mock()

    with pytest.raises(click.Abort):
        _run_pending_migration(project, checkpoint=checkpoint)

    output = capsys.readouterr().out
    assert "superuser status probe" in output
    assert "pending-operation procedure" in output
    assert "quickscale manage createsuperuser" not in output
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_standalone_superuser_lookup_keeps_manual_advice(monkeypatch, capsys):
    """A standalone up keeps the historical lookup advice."""
    monkeypatch.setattr(
        _steps_docker._development_up,
        "get_backend_container_name",
        Mock(side_effect=ProjectContainerNotFoundError("backend container not found")),
    )

    _steps_docker._development_up._handle_superuser_after_up(
        _pending_migration_config()
    )

    captured = capsys.readouterr()
    assert "quickscale manage createsuperuser" in captured.out
    assert "pending-operation procedure" not in captured.out + captured.err


def test_interrupted_migration_wait_keeps_pending_marker_and_checkpoint(
    tmp_path, monkeypatch, capsys
):
    """An interrupted parent wait exposes settlement without advancing."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    monkeypatch.setattr(
        _steps_docker._runtime,
        "_run_migrations_in_docker",
        Mock(side_effect=KeyboardInterrupt),
    )
    checkpoint = Mock()

    with pytest.raises(KeyboardInterrupt):
        _run_pending_migration(project, checkpoint=checkpoint)

    error = capsys.readouterr().err
    assert "have settled" in error
    assert "pending-operation procedure" in error
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_failed_migration_child_without_stderr_keeps_pending_state(
    tmp_path, monkeypatch, capsys
):
    """A child that exits without stderr still exposes the settlement procedure."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    original = _steps_docker._runtime._run_migrations_in_docker
    monkeypatch.setattr(
        _steps_docker._runtime,
        "_run_migrations_in_docker",
        _failed_migration_child(project, original),
    )
    checkpoint = Mock()

    with pytest.raises(click.Abort):
        _run_pending_migration(project, checkpoint=checkpoint)

    output = capsys.readouterr().out
    assert "Migrations failed or Compose evidence changed" in output
    assert "have settled" in output
    assert "pending-operation procedure" in output
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_interrupted_startup_wait_keeps_pending_marker(tmp_path, monkeypatch, capsys):
    """An interrupt during the guarded startup exposes settlement."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    preflight = SimpleNamespace(
        identity=SimpleNamespace(project_name="demo", config_digest="a" * 64),
        fingerprint="a" * 64,
        environment={},
    )
    monkeypatch.setattr(
        _steps_docker, "_resolve_startup_identity", lambda ctx: preflight
    )
    monkeypatch.setattr(
        _steps_docker._docker_evidence,
        "first_start_volume_conflict",
        lambda identity: None,
    )
    monkeypatch.setattr(
        _steps_docker._runtime, "_start_docker", Mock(side_effect=KeyboardInterrupt)
    )
    checkpoint = Mock()

    with pytest.raises(KeyboardInterrupt):
        _steps_docker._run_docker_startup_step(
            SimpleNamespace(
                output_path=project,
                qs_config=SimpleNamespace(docker=SimpleNamespace(build=False)),
            ),
            post_embed_state=None,
            checkpoint_tree_id="abc123",
            should_auto_start_docker=True,
            verbose_docker=False,
            should_run=lambda _: True,
            checkpoint_step=checkpoint,
        )

    assert "pending-operation procedure" in capsys.readouterr().err
    checkpoint.assert_not_called()
    marker = _compose_start_lock._namespace_path("demo").with_suffix(".pending")
    assert marker.is_file()


def test_apply_owned_startup_warning_omits_standalone_rebuild(monkeypatch, capsys):
    """An apply-owned startup never prints a standalone rebuild command."""
    monkeypatch.setenv(
        _steps_docker._docker_evidence.SKIP_STARTUP_MIGRATIONS_ENV_VAR, "1"
    )
    monkeypatch.setattr(
        development_commands, "_dependencies_changed_since_last_build", lambda: True
    )

    development_commands._warn_about_changed_dependencies(False)

    output = capsys.readouterr().out
    assert "Dependencies may have changed" in output
    assert "settle the pending operation" in output
    assert "quickscale down && quickscale up --build" not in output


def test_standalone_startup_warning_keeps_rebuild(monkeypatch, capsys):
    """A standalone up keeps its historical rebuild guidance."""
    monkeypatch.delenv(
        _steps_docker._docker_evidence.SKIP_STARTUP_MIGRATIONS_ENV_VAR,
        raising=False,
    )
    monkeypatch.setattr(
        development_commands, "_dependencies_changed_since_last_build", lambda: True
    )

    development_commands._warn_about_changed_dependencies(False)

    assert "quickscale down && quickscale up --build" in capsys.readouterr().out


def test_failure_summary_keeps_guidance_when_recovery_save_fails(
    tmp_path, monkeypatch, capsys
):
    """A failed recovery rewrite does not hide the settlement procedure."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    evidence = _seed_pending_migration_ledger(project)
    _verify_any_target(monkeypatch)
    original = _steps_docker._runtime._run_migrations_in_docker
    monkeypatch.setattr(
        _steps_docker._runtime,
        "_run_migrations_in_docker",
        _failed_migration_child(project, original),
    )
    monkeypatch.setattr(
        "quickscale_cli.commands._state._save_apply_recovery_state",
        Mock(return_value=False),
    )
    checkpoint = Mock()

    with pytest.raises(click.Abort):
        _run_pending_migration(project, checkpoint=checkpoint)

    output = capsys.readouterr().out
    assert "Migrations failed or Compose evidence changed" in output
    assert "pending-operation procedure" in output
    assert "could not save" in output
    checkpoint.assert_not_called()
    _assert_pending_state(project, evidence)


def test_failed_migration_abort_stops_the_apply_runner(tmp_path, monkeypatch):
    """The production runner stops before deploy or finalization."""
    monkeypatch.setenv("HOME", str(tmp_path))
    project = tmp_path / "project"
    project.mkdir()
    config = QuickScaleConfig(
        version="1",
        project=ProjectConfig(slug="demo", package="demo", theme="showcase_react"),
        docker=DockerConfig(start=True, build=False),
    )
    evidence = _ledger_evidence()
    state = QuickScaleState(
        version="1",
        project=ProjectState(slug="demo", package="demo", theme="showcase_react"),
        modules={},
    )
    StateManager(project).save(state)
    LedgerManager(project).save(
        RecoveryLedger(
            git_index_checkpoint="abc123",
            resume_checkpoint=ResumeCheckpoint(resume_step_id=APPLY_STEPS[12].step_id),
            intent=build_apply_intent(config).to_record(),
            docker_evidence=evidence,
            docker_namespace="demo",
        )
    )
    ctx = ApplyContext(
        config_path=project / "quickscale.yml",
        qs_config=config,
        output_path=project,
        state_manager=Mock(),
        existing_state=state,
        manifests={},
        delta=SimpleNamespace(has_changes=True, modules_to_add=[]),
        has_pending_post_embed_recovery=True,
        had_existing_state=True,
        discard_recovery=False,
    )
    final_phase = Mock()

    with (
        patch.object(_steps, "_embed_modules_for_apply"),
        patch.object(
            _steps, "_resume_post_embed_state", return_value=(state, "abc123")
        ),
        patch.object(_steps, "_run_managed_artifact_steps"),
        patch.object(_steps, "_run_env_example_sync_steps"),
        patch.object(_steps, "_run_module_dependency_steps"),
        patch.object(_steps, "_run_dependency_setup_step"),
        patch("quickscale_cli.commands._context._enforce_post_write_adoption"),
        patch("quickscale_cli.commands._finalize._confirm_destructive_remote_phase"),
        patch("quickscale_cli.commands._finalize._exec_step_apply_mutable_config"),
        patch.object(_steps, "_run_final_apply_steps", final_phase),
        patch.object(_steps_docker, "_resolve_startup_identity"),
        patch.object(
            _steps_docker._docker_evidence,
            "verify_evidence",
            Mock(
                return_value=_steps_docker._docker_evidence.EvidenceCheck(
                    True,
                    identity=SimpleNamespace(config_digest="a" * 64),
                    environment={},
                )
            ),
        ),
        patch.object(
            _steps_docker._runtime,
            "_run_migrations_in_docker",
            _failed_migration_child(
                project, _steps_docker._runtime._run_migrations_in_docker
            ),
        ),
    ):
        with pytest.raises(click.Abort):
            _steps._execute_apply_steps_locked(
                ctx,
                force=False,
                no_docker=False,
                no_modules=False,
                has_pending_post_embed_recovery=True,
            )

    final_phase.assert_not_called()
    _assert_pending_state(project, evidence)
