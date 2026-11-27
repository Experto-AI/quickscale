"""Behavioral tests for the iterate website-migration mode.

The iterate mode regenerates the throwaway recipient from the donor's
``quickscale.yml`` and then runs the fresh-first workflow. These tests pin the
non-interactive contract, the fail-closed guards around the destructive
recipient replacement, and the staged ``quickscale apply`` handoff.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import click
import fcntl
import pytest
from click.testing import CliRunner
from quickscale_cli.commands import _generation as cli_generation
from quickscale_cli.commands import _git_ops as cli_git_ops
from quickscale_cli.commands import _types
from quickscale_cli.commands._finalize import _confirm_destructive_remote_phase
from quickscale_cli.commands.apply_support import _confirm_apply
from quickscale_core.generator import ProjectGenerator
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ProjectState,
    QuickScaleState,
    StateManager,
)
import quickscale_devtools.website_migration.cli as website_migration_cli
import quickscale_devtools.website_migration.execution as execution
import quickscale_devtools.website_migration.preflight as preflight
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_paths as promotion_paths
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
import quickscale_devtools.website_migration.promotion_rollback as promotion_rollback
import quickscale_devtools.website_migration.promotion_staging as promotion_staging
import quickscale_devtools.website_migration.promotion_validation as promotion_validation
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.website_migration.regeneration as regeneration
import quickscale_devtools.report_rendering as report_rendering
from quickscale_devtools.report_rendering import _reserved_prefix_match
from quickscale_devtools.website_migration import (
    MODE_REQUIRED_SPECS,
    REGENERATION_APPLY_ARGV,
    REGENERATION_APPLY_STDIN,
    WebsiteMigrationInput,
    _iterate_retained_dir,
    _iterate_stage_dir,
    _make_report,
    parse_cli_args,
    plan_website_migration,
    run_website_migration,
    run_website_migration_cli,
    write_report_file,
)


def _write_donor(
    root: Path,
    *,
    slug: str = "iterate-donor",
    package: str = "iterate_donor",
    modules: tuple[str, ...] = (),
) -> Path:
    """Write a donor project holding only its desired-state file."""
    donor = root / "donor"
    donor.mkdir()
    lines = [
        'version: "1"',
        "project:",
        f"  slug: {slug}",
        f"  package: {package}",
        "  theme: showcase_react",
    ]
    if modules:
        lines.append("modules:")
        lines.extend(f"  {name}: null" for name in modules)
    else:
        lines.append("modules: {}")
    lines.append("docker: {}")
    (donor / "quickscale.yml").write_text("\n".join(lines) + "\n")
    return donor


def _write_project_config(project: Path, slug: str) -> None:
    package = slug.replace("-", "_")
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
        "docker: {}\n"
    )


def _generate_project(root: Path, slug: str) -> Path:
    """Generate a real QuickScale project with applied-state records."""
    project = root / slug
    ProjectGenerator(theme="showcase_react").generate(slug, project)
    _write_project_config(project, slug)
    package = slug.replace("-", "_")
    managed_paths = (
        f"{package}/settings/modules.py",
        f"{package}/urls_modules.py",
    )
    state_manager = StateManager(project)
    state_manager.save(
        QuickScaleState(
            version="1",
            project=ProjectState(
                slug=slug,
                package=package,
                theme="showcase_react",
            ),
            managed_files={
                relative_path: ManagedFileRecord(
                    path=relative_path,
                    hash=hashlib.sha256(
                        (project / relative_path).read_bytes()
                    ).hexdigest(),
                )
                for relative_path in managed_paths
            },
        )
    )
    state_manager.flush_empty_consolidated_sections()
    return project


def _install_subprocess_stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    template: Path | None = None,
    apply_returncode: int = 0,
    recorded_configs: list[str] | None = None,
    git_repo: bool = True,
    git_clean: bool = True,
    git_available: bool = True,
) -> list[dict[str, object]]:
    """Stub subprocess.run, simulating apply, git probes, and verification."""
    calls: list[dict[str, object]] = []
    configs = recorded_configs if recorded_configs is not None else []
    reserved_ports: dict[str, str] = {}

    def reserved_port(command: tuple[str, ...]) -> str | None:
        """Return the reserved loopback port the run's override file names."""
        compose_files = [
            Path(command[index + 1])
            for index, token in enumerate(command[:-1])
            if token == "-f" and command[index + 1] != "-"
        ]
        if not compose_files:
            return None
        match = re.search(r"127\.0\.0\.1:(\d+):5432", compose_files[-1].read_text())
        return match.group(1) if match else None

    def fake_run(argv: object, **kwargs: object) -> subprocess.CompletedProcess:
        command = tuple(argv)  # type: ignore[arg-type]
        calls.append(
            {
                "argv": command,
                "cwd": kwargs.get("cwd"),
                "input": kwargs.get("input"),
                "pass_fds": kwargs.get("pass_fds"),
            }
        )
        if command[:2] == ("git", "rev-parse"):
            if not git_available:
                raise FileNotFoundError("git")
            if not git_repo:
                raise subprocess.CalledProcessError(
                    128, command, stderr="fatal: not a git repository"
                )
            return subprocess.CompletedProcess(command, 0, stdout="true\n", stderr="")
        if command[:2] == ("git", "status"):
            stdout = b"" if git_clean else b" M tracked.txt\x00"
            return subprocess.CompletedProcess(command, 0, stdout=stdout, stderr=b"")
        if command[:2] == ("quickscale", "apply"):
            working_dir = Path(str(kwargs["cwd"]))
            configs.append((working_dir / "quickscale.yml").read_text())
            if apply_returncode == 0 and template is not None:
                shutil.copytree(template, working_dir, dirs_exist_ok=True)
            return subprocess.CompletedProcess(
                command,
                apply_returncode,
                stdout="",
                stderr="apply failed" if apply_returncode else "",
            )
        if command[:2] == ("docker", "inspect"):
            if command[3] == "{{.State.Health.Status}}":
                return subprocess.CompletedProcess(
                    command, 0, stdout="healthy", stderr=""
                )
            if "Config.Labels" in command[3]:
                project = command[4].removesuffix("_db")
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {
                            "com.docker.compose.project": project,
                            "com.docker.compose.service": "db",
                        }
                    ),
                    stderr="",
                )
            if "Config.Env" in command[3]:
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        [
                            "POSTGRES_DB=iterate_donor",
                            "POSTGRES_USER=postgres",
                            "POSTGRES_PASSWORD=postgres",
                        ]
                    ),
                    stderr="",
                )
            if "Mounts" in command[3]:
                return subprocess.CompletedProcess(
                    command, 0, stdout=json.dumps([]), stderr=""
                )
            if "NetworkSettings.Ports" in command[3]:
                project = command[4].removesuffix("_db")
                port = reserved_ports.get(project)
                assert port is not None
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {"5432/tcp": [{"HostIp": "127.0.0.1", "HostPort": port}]}
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(command, 0, stdout="true", stderr="")
        if command[:3] == ("docker", "compose", "--project-name"):
            if "config" in command:
                project = command[3]
                port = reserved_port(command)
                db_service: dict[str, object] = {"container_name": f"{project}_db"}
                if port is not None:
                    reserved_ports[project] = port
                    db_service["ports"] = [
                        {
                            "mode": "ingress",
                            "host_ip": "127.0.0.1",
                            "target": 5432,
                            "published": port,
                            "protocol": "tcp",
                        }
                    ]
                return subprocess.CompletedProcess(
                    command,
                    0,
                    stdout=json.dumps(
                        {
                            "name": project,
                            "services": {"db": db_service},
                            "volumes": {},
                        }
                    ),
                    stderr="",
                )
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        if command[:3] == ("docker", "volume", "ls"):
            return subprocess.CompletedProcess(command, 0, stdout="", stderr="")
        return subprocess.CompletedProcess(
            command, 0, stdout=f"stdout:{' '.join(command)}", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def test_parse_cli_args_supports_iterate_mode() -> None:
    inputs = parse_cli_args(
        [
            "iterate",
            "--donor",
            "/tmp/donor",
            "--recipient",
            "/tmp/recipient",
            "--dry-run",
            "--report-path",
            "/tmp/report.json",
        ]
    )
    assert inputs.mode == "iterate"
    assert inputs.donor == Path("/tmp/donor")
    assert inputs.recipient == Path("/tmp/recipient")
    assert inputs.dry_run is True
    assert inputs.report_path == Path("/tmp/report.json")


def test_iterate_mode_requires_the_fresh_first_surfaces() -> None:
    assert MODE_REQUIRED_SPECS["iterate"] == MODE_REQUIRED_SPECS["fresh-first"]


def test_regeneration_stdin_satisfies_the_shipped_apply_confirmations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin the confirmation sequence against the real apply helpers.

    A fresh staged apply with ``--no-docker`` asks the apply gate and then the
    destructive/remote-phase gate. Feeding the regeneration stdin must clear
    both; a new prompt would hit EOF and abort, so this fails closed. The
    bypass flag is pinned because other CLI test modules set it at import time.
    """
    monkeypatch.setattr(_types, "_AF5_DESTRUCTIVE_CONFIRM_BYPASS", False)

    @click.command()
    def confirmation_probe() -> None:
        context = SimpleNamespace(
            qs_config=SimpleNamespace(docker=SimpleNamespace(start=False, build=False))
        )
        _confirm_apply(context, no_docker=True, verbose_docker=False)
        _confirm_destructive_remote_phase(
            should_auto_start_docker=False, should_run_local_migrations=False
        )

    result = CliRunner().invoke(confirmation_probe, input=REGENERATION_APPLY_STDIN)

    assert result.exit_code == 0, result.output
    assert "Proceed with apply?" in result.output
    assert "Proceed with destructive/remote operations?" in result.output


def test_iterate_blocks_when_donor_lives_inside_the_stage(tmp_path: Path) -> None:
    """The stage is removed recursively; the read-only donor must never be inside it."""
    recipient = tmp_path / "recipient"
    donor = _iterate_stage_dir(recipient) / "saved-donor"
    donor.mkdir(parents=True)
    (donor / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: saved-donor\n"
        "  package: saved_donor\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
        "docker: {}\n"
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("staging directory" in blocker for blocker in report.blockers)
    assert donor.is_dir()
    assert (donor / "quickscale.yml").is_file()


def test_iterate_blocks_when_the_stage_path_is_a_file(tmp_path: Path) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _iterate_stage_dir(recipient).write_text("not a directory")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("non-directory staging path" in blocker for blocker in report.blockers)


def test_iterate_blocks_when_the_stage_path_is_a_symlink(tmp_path: Path) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _iterate_stage_dir(recipient).symlink_to(elsewhere)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("symbolic-link staging path" in blocker for blocker in report.blockers)
    assert elsewhere.is_dir()


def test_iterate_dry_run_plans_regeneration_without_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path, modules=("auth", "listings"))
    recipient = tmp_path / "recipient"

    def fail_run(*args: object, **kwargs: object) -> None:
        raise AssertionError("a dry run must not launch subprocesses")

    monkeypatch.setattr(subprocess, "run", fail_run)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "ready"
    assert report.phase == "dry-run"
    assert report.mode == "iterate"
    assert [action.step for action in report.planned_actions] == [
        "read-donor-config",
        "regenerate-recipient",
        "run-fresh-first-migration",
    ]
    assert (
        str(_iterate_stage_dir(recipient) / "run" / "iterate-donor")
        in report.planned_actions[1].targets
    )
    assert report.changed_files == []
    assert report.verification_results == []
    assert not recipient.exists()
    assert not _iterate_stage_dir(recipient).exists()
    skipped = {step.step: step.detail for step in report.skipped_steps}
    assert "Dry run requested" in skipped["regenerate-recipient"]
    assert any(
        check.name == "donor-config-load" and check.status == "passed"
        for check in report.preflight_checks
    )


def test_iterate_dry_run_blocks_on_invalid_donor_config(tmp_path: Path) -> None:
    donor = tmp_path / "donor"
    donor.mkdir()
    (donor / "quickscale.yml").write_text("version: '1'\nproject: {slug: bad\n")
    recipient = tmp_path / "recipient"

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("donor quickscale.yml" in blocker for blocker in report.blockers)
    assert not recipient.exists()


def test_iterate_dry_run_blocks_on_unsafe_recipient(tmp_path: Path) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "keep.txt").write_text("not a QuickScale project")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("Refusing to replace" in blocker for blocker in report.blockers)
    assert (recipient / "keep.txt").is_file()


def test_iterate_executes_regeneration_and_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("stale recipient\n")
    (recipient / "stale.txt").write_text("stale\n")
    recorded_configs: list[str] = []
    calls = _install_subprocess_stub(
        monkeypatch, template=template, recorded_configs=recorded_configs
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert report.phase == "fresh-first-executed"
    assert report.mode == "iterate"
    steps = [step.step for step in report.completed_steps]
    assert "write-recipient-config" in steps
    assert "regenerate-recipient" in steps

    apply_calls = [
        call for call in calls if call["argv"][:2] == ("quickscale", "apply")
    ]
    assert len(apply_calls) == 1
    assert apply_calls[0]["argv"] == REGENERATION_APPLY_ARGV
    assert apply_calls[0]["input"] == REGENERATION_APPLY_STDIN
    assert Path(str(apply_calls[0]["cwd"])).name == "iterate-donor"

    assert len(recorded_configs) == 1
    assert "slug: iterate-donor" in recorded_configs[0]
    assert "package: iterate_donor" in recorded_configs[0]
    assert "start: false" in recorded_configs[0]

    assert (recipient / "MIGRATION_PROMPT.md").is_file()
    assert (recipient / "quickscale.yml").is_file()
    assert not (recipient / "stale.txt").exists()
    assert not _iterate_stage_dir(recipient).exists()
    assert not _iterate_retained_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()
    assert not (recipient / recipient_promotion._PUBLISHED_MARKER).exists()

    verification_calls = [
        call
        for call in calls
        if call["argv"][:2] != ("quickscale", "apply")
        and call["argv"][:1] != ("docker",)
    ]
    assert len(verification_calls) == 7


def test_iterate_blocks_when_apply_fails_and_keeps_the_old_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    calls = _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.phase == "iterate-regeneration-failed"
    assert any(
        "regenerate-recipient failed" in blocker and "exit code 1" in blocker
        for blocker in report.blockers
    )
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert [call for call in calls if call["argv"][:2] == ("quickscale", "apply")]
    assert not _iterate_retained_dir(recipient).exists()
    assert recipient_promotion._iterate_promotion_journal(recipient).is_file()
    actions = {action.action for action in report.pending_manual_actions}
    assert "rerun-to-recover-promotion" in actions
    assert "resume-from-report" not in actions


def _write_previous_recipient(recipient: Path) -> None:
    """Write a replaceable directory that marks the previous recipient."""
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    (recipient / "prior.txt").write_text("prior\n")


def _interrupt_project_rename(
    monkeypatch: pytest.MonkeyPatch, project_dir: Path
) -> object:
    """Fail the staged-project rename while allowing every other rename."""
    original_rename = recipient_promotion._rename_path

    def fail_project_rename(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", fail_project_rename)
    return original_rename


def _interrupt_project_rename_hard(
    monkeypatch: pytest.MonkeyPatch, project_dir: Path
) -> object:
    """Terminate at the commit rename, leaving the between-moves state."""
    original_rename = recipient_promotion._rename_path

    def terminate_before_commit(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise SystemExit("simulated process termination")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", terminate_before_commit)
    return original_rename


def test_iterate_promotion_failure_restores_the_prior_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename(monkeypatch, project_dir)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.phase == "iterate-regeneration-failed"
    assert any(
        "prior recipient was restored" in blocker for blocker in report.blockers
    ), report.blockers
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert (recipient / "prior.txt").is_file()
    assert not retained.exists()
    assert journal.is_file()
    assert project_dir.is_dir()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert not (recipient / "prior.txt").exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_promotion_failure_preserves_both_paths_when_restore_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def fail_both_moves(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise OSError("simulated final-move failure")
        if source == retained:
            raise OSError("simulated restore failure")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", fail_both_moves)
    monkeypatch.setattr(promotion_rollback, "_rename_path", fail_both_moves)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("could not be restored" in blocker for blocker in report.blockers)
    assert any("kept for the next retry" in blocker for blocker in report.blockers)
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert (retained / "prior.txt").is_file()
    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert not recipient.exists()
    assert journal.is_file()
    assert project_dir.is_dir()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    monkeypatch.setattr(promotion_rollback, "_rename_path", original_rename)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not retained.exists()
    assert not journal.exists()
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_restores_a_retained_recipient_between_the_moves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    steps = {step.step: step.detail for step in report.completed_steps}
    assert "Restored the previous recipient" in steps["recover-interrupted-promotion"]
    assert not retained.exists()
    assert not journal.exists()
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()
    assert not (recipient / "prior.txt").exists()


def test_iterate_retry_clears_a_stale_journal_from_a_fresh_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    assert not recipient.exists()
    assert not _iterate_retained_dir(recipient).exists()

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    steps = {step.step: step.detail for step in report.completed_steps}
    assert "stale promotion journal" in steps["recover-interrupted-promotion"]
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_finishes_a_partial_retained_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy

    def interrupt_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated process termination")

    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", interrupt_cleanup)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (recipient / "quickscale.yml").is_file()
    assert not (retained / "quickscale.yml").exists()
    assert (retained / "prior.txt").is_file()
    assert journal.is_file()

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    steps = {step.step: step.detail for step in report.completed_steps}
    assert (
        "Removed the retained previous recipient"
        in steps["recover-interrupted-promotion"]
    )
    assert not retained.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_clears_a_journal_after_the_stage_was_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retry accepts the staged tree this tool already removed before the journal unlink."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    assert project_dir.is_dir()

    original_remove_path = promotion_recovery._remove_path

    def stop_at_journal(path: Path) -> None:
        if path == journal:
            raise SystemExit("simulated termination before the journal unlink")
        original_remove_path(path)

    monkeypatch.setattr(promotion_recovery, "_remove_path", stop_at_journal)
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    assert not stage_dir.exists()

    monkeypatch.setattr(promotion_recovery, "_remove_path", original_remove_path)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_clears_a_journal_after_the_restored_stage_was_deleted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The previous recipient is authoritative after its discarded stage is gone."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    original_remove_path = promotion_recovery._remove_path

    def stop_at_journal(path: Path) -> None:
        if path == journal:
            raise SystemExit("simulated termination before the journal unlink")
        original_remove_path(path)

    monkeypatch.setattr(promotion_recovery, "_remove_path", stop_at_journal)
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert recipient.is_dir()
    assert not retained.exists()
    assert not stage_dir.exists()
    assert journal.is_file()

    monkeypatch.setattr(promotion_recovery, "_remove_path", original_remove_path)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_dry_run_accepts_a_journal_backed_retained_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "ready"
    assert retained.is_dir()
    assert journal.is_file()
    assert any(
        check.name == "RECIPIENT-promotion-journal" and check.status == "passed"
        for check in report.preflight_checks
    )
    assert any(
        check.name == "RECIPIENT-retained-path" and check.status == "passed"
        for check in report.preflight_checks
    )


def test_iterate_refuses_an_unowned_retained_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    retained.mkdir()
    (retained / "keep.txt").write_text("not ours\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("without a promotion journal" in blocker for blocker in report.blockers)
    assert any(
        check.name == "RECIPIENT-retained-path" and check.status == "failed"
        for check in report.preflight_checks
    )
    assert (retained / "keep.txt").is_file()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not [call for call in calls if call["argv"][:2] == ("quickscale", "apply")]


def test_iterate_refuses_an_unowned_quick_scale_checkout_at_the_retained_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    retained.mkdir()
    (retained / "quickscale.yml").write_text("someone else's project\n")
    (retained / "keep.txt").write_text("keep\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("without a promotion journal" in blocker for blocker in report.blockers)
    assert (retained / "quickscale.yml").read_text() == "someone else's project\n"
    assert (retained / "keep.txt").is_file()
    assert not [call for call in calls if call["argv"][:2] == ("quickscale", "apply")]


def test_iterate_refuses_a_recreated_recipient_after_a_between_moves_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    recipient.mkdir()
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    dry_run = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert dry_run.status == "blocked"
    assert any("is not the staged project" in blocker for blocker in dry_run.blockers)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("is not the staged project" in blocker for blocker in report.blockers)
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert (retained / "prior.txt").is_file()
    assert journal.is_file()
    assert not any(recipient.iterdir())


def test_iterate_refuses_a_replaced_retained_directory_after_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy

    def interrupt_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated process termination")

    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", interrupt_cleanup)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    recipient_promotion._remove_path(retained)
    retained.mkdir()
    (retained / "keep.txt").write_text("not ours\n")
    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not carry the ownership marker" in blocker
        or "does not match the previous recipient identity" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (retained / "keep.txt").is_file()
    assert journal.is_file()


def test_iterate_refuses_a_late_recipient_collision_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def collide_after_aside(source: Path, destination: Path) -> None:
        if source == recipient and destination == retained:
            original_rename(source, destination)
            recipient.mkdir()
            return
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", collide_after_aside)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("left unexpected content" in blocker for blocker in report.blockers)
    assert recipient.is_dir()
    assert not any(recipient.iterdir())
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()


def test_iterate_refuses_a_late_retained_collision_before_promotion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)

    def collide_during_apply(project_dir: Path, *, lock_fd: int | None = None) -> None:
        retained.mkdir()
        (retained / "keep.txt").write_text("not ours\n")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", collide_during_apply)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("already exists" in blocker for blocker in report.blockers)
    assert (retained / "keep.txt").is_file()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()


def test_iterate_preserves_a_preexisting_journal_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stale_temporary = recipient.parent / f".{recipient.name}.promotion.json.tmp"
    stale_temporary.write_text("keep me\n")
    _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert stale_temporary.read_text() == "keep me\n"


def test_iterate_recovers_an_interrupted_stage_initialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty project directory left before the config write is safely discarded."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_iterate_recipient_config

    def stop_after_mkdir(config: object, config_path: Path) -> None:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        raise SystemExit("simulated termination before the config write")

    monkeypatch.setattr(
        regeneration, "_write_iterate_recipient_config", stop_after_mkdir
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert project_dir.is_dir()
    assert json.loads(journal.read_text())["staged_identity"] is not None

    monkeypatch.setattr(regeneration, "_write_iterate_recipient_config", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not stage_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_recovers_an_interrupted_config_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The atomic config writer's temporary is discarded by the next run."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_replace = regeneration.os.replace

    def stop_at_config(source: object, destination: object) -> None:
        if Path(str(destination)).name == "quickscale.yml":
            raise SystemExit("simulated termination before the config publish")
        original_replace(source, destination)

    monkeypatch.setattr(regeneration.os, "replace", stop_at_config)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    config_temps = [
        entry
        for entry in project_dir.iterdir()
        if entry.name.startswith(".quickscale.yml.")
    ]
    assert len(config_temps) == 1
    assert not (project_dir / "quickscale.yml").exists()

    monkeypatch.setattr(regeneration.os, "replace", original_replace)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not stage_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_an_unowned_stage_initialization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unjournaled expected-slug stage is refused, in dry-run and for real."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    project_dir.mkdir(parents=True)
    (project_dir / ".quickscale.yml.foreign.tmp").write_text("foreign\n")
    _install_subprocess_stub(monkeypatch)

    dry_run = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )
    real_run = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    for report in (dry_run, real_run):
        assert report.status == "blocked"
        assert any(
            "unowned staging directory" in blocker for blocker in report.blockers
        ), report.blockers
    assert (project_dir / ".quickscale.yml.foreign.tmp").read_text() == "foreign\n"
    assert not recipient.exists()


def test_iterate_retry_discards_an_interrupted_apply_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A journaled applying stage is discarded before the retry applies again."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert journal.is_file()
    assert json.loads(journal.read_text())["phase"] == "applying"
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not retained.exists()

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert not stage_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_applying_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A same-slug replacement without the recorded identity is not deleted."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert json.loads(journal.read_text())["phase"] == "applying"
    shutil.move(str(project_dir), str(tmp_path / "moved-project"))
    project_dir.mkdir()
    (project_dir / "keep.txt").write_text("replacement\n")
    (project_dir / "quickscale.yml").write_text("replacement\n")
    _install_subprocess_stub(monkeypatch, template=template)

    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "no longer matches the identity recorded" in blocker
        or "does not carry the ownership marker" in blocker
        for blocker in retry.blockers
    ), retry.blockers
    assert (project_dir / "keep.txt").read_text() == "replacement\n"
    assert journal.is_file()


def test_iterate_refuses_an_apply_scratch_sibling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unexpected run-directory sibling is preserved with the journal."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    scratch = Path(tempfile.mkdtemp(dir=str(project_dir.parent)))
    (scratch / "partial.txt").write_text("partial\n")
    _install_subprocess_stub(monkeypatch, template=template)

    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any("unexpected content" in b for b in retry.blockers)
    assert (scratch / "partial.txt").read_text() == "partial\n"
    assert journal.is_file()

    shutil.rmtree(scratch)
    final = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert final.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_discarding_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A substitute at the destination is not accepted as the discard state."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert journal.is_file()

    original_remove_path = promotion_recovery._remove_path

    def stop_at_journal(path: Path) -> None:
        if path == journal:
            raise SystemExit("simulated termination before the journal unlink")
        original_remove_path(path)

    monkeypatch.setattr(promotion_recovery, "_remove_path", stop_at_journal)
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "discarding"
    assert recipient.is_dir()
    assert not _iterate_stage_dir(recipient).exists()

    shutil.move(str(recipient), str(tmp_path / "old-recipient"))
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("substitute\n")
    (recipient / "keep.txt").write_text("substitute\n")
    monkeypatch.setattr(promotion_recovery, "_remove_path", original_remove_path)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "is not the exact recipient state recorded when the discard began" in blocker
        for blocker in retry.blockers
    ), retry.blockers
    assert (recipient / "keep.txt").read_text() == "substitute\n"
    assert journal.is_file()


def test_iterate_retries_after_an_interrupted_stage_marker_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    assert json.loads(journal.read_text())["phase"] == "initializing"
    token = json.loads(journal.read_text())["token"]
    temporary_stage = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(temporary_stage.glob(".run-*"))
    assert len(temporary_runs) == 1
    assert any(
        entry.name.startswith(f".{promotion_filesystem._STAGE_MARKER}.")
        for entry in temporary_runs[0].iterdir()
    )

    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_initializing_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_iterate_recipient_config

    def stop_before_config(config: object, config_path: Path) -> None:
        raise SystemExit("simulated termination before the config write")

    monkeypatch.setattr(
        regeneration, "_write_iterate_recipient_config", stop_before_config
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "initializing"
    assert json.loads(journal.read_text())["staged_identity"] is not None
    shutil.move(str(project_dir), str(tmp_path / "moved-project"))
    project_dir.mkdir()
    (project_dir / "keep.txt").write_text("substitute\n")
    monkeypatch.setattr(regeneration, "_write_iterate_recipient_config", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not carry the ownership marker" in blocker
        or "no longer matches the identity" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (project_dir / "keep.txt").read_text() == "substitute\n"
    assert journal.is_file()


def test_iterate_recovers_an_empty_initializing_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    run_dir = stage_dir / "run"
    project_dir = run_dir / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    token = "token"
    stage_dir.mkdir(parents=True)
    run_dir.mkdir()
    recipient_promotion._write_owner_marker(
        run_dir, promotion_filesystem._STAGE_MARKER, token
    )
    project_dir.mkdir()
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        creation_identity=promotion_filesystem._stable_identity(stage_dir),
        token=token,
        phase="initializing",
    )
    _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not stage_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_foreign_run_marker_after_discard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert journal.is_file()

    original_remove_path = promotion_recovery._remove_path

    def stop_at_journal(path: Path) -> None:
        if path == journal:
            raise SystemExit("simulated termination before the journal unlink")
        original_remove_path(path)

    monkeypatch.setattr(promotion_recovery, "_remove_path", stop_at_journal)
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "discarding"
    assert recipient.is_dir()
    stage_dir.mkdir()
    run_dir = stage_dir / "run"
    run_dir.mkdir()
    (run_dir / promotion_filesystem._STAGE_MARKER).write_text("foreign\n")
    monkeypatch.setattr(promotion_recovery, "_remove_path", original_remove_path)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "different ownership marker" in blocker
        or "no longer matches the identity" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (run_dir / promotion_filesystem._STAGE_MARKER).read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_refuses_a_replaced_stage_marker_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    temporary_stage = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(temporary_stage.glob(".run-*"))
    assert len(temporary_runs) == 1
    temporary_run = temporary_runs[0]
    shutil.rmtree(temporary_run)
    temporary_run.mkdir()
    (temporary_run / "keep.txt").write_text("keep\n")
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not carry the ownership marker" in blocker
        or "unexpected content" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (temporary_run / "keep.txt").read_text() == "keep\n"
    assert journal.is_file()


def test_write_report_file_refuses_a_hard_link_to_the_run_marker(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    run_dir = _iterate_stage_dir(recipient) / "run"
    run_dir.mkdir(parents=True)
    marker = run_dir / promotion_filesystem._STAGE_MARKER
    marker.write_text("token\n")
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    report_path = tmp_path / "report.json"
    os.link(marker, report_path)

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=reserved_files)

    assert marker.read_text() == "token\n"
    assert report_path.read_text() == "token\n"


def test_iterate_refuses_unexpected_outer_stage_content_after_discard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    original_remove_path = promotion_recovery._remove_path

    def stop_at_journal(path: Path) -> None:
        if path == journal:
            raise SystemExit("simulated termination before the journal unlink")
        original_remove_path(path)

    monkeypatch.setattr(promotion_recovery, "_remove_path", stop_at_journal)
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "discarding"
    stage_dir.mkdir()
    (stage_dir / "unexpected.txt").write_text("keep\n")
    monkeypatch.setattr(promotion_recovery, "_remove_path", original_remove_path)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("holds unexpected content" in blocker for blocker in report.blockers)
    assert (stage_dir / "unexpected.txt").read_text() == "keep\n"
    assert journal.is_file()


def test_iterate_removes_the_staged_venv_before_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The local environment never reaches the published recipient."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    (template / ".venv").mkdir()
    (template / ".venv" / "marker.txt").write_text("venv\n")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not (recipient / ".venv").exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_run_directory_contains_the_real_generator_scratch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert json.loads(journal.read_text())["phase"] == "applying"
    assert project_dir.is_dir()
    token = json.loads(journal.read_text())["token"]
    scratch_root = project_dir.parent / f".scratch-{token}"
    scratch_root.mkdir(exist_ok=True)
    original_tempdir = tempfile.tempdir
    monkeypatch.setenv("TMPDIR", str(scratch_root))
    monkeypatch.setattr(tempfile, "tempdir", None)

    original_mkdtemp = tempfile.mkdtemp
    created: list[Path] = []

    def fake_mkdtemp(*args: object, **kwargs: object) -> str:
        directory = Path(str(kwargs.get("dir") or tempfile.gettempdir()))
        scratch = Path(original_mkdtemp(dir=str(directory)))
        created.append(scratch)
        raise SystemExit("simulated generator scratch interruption")

    monkeypatch.setattr(tempfile, "mkdtemp", fake_mkdtemp)
    with pytest.raises(SystemExit):
        cli_generation._generate_with_existing_config(
            regeneration._read_donor_config(donor),
            project_dir,
            project_dir / "quickscale.yml",
            False,
        )

    assert len(created) == 1
    assert created[0].parent == scratch_root
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"

    monkeypatch.setattr(tempfile, "mkdtemp", original_mkdtemp)
    monkeypatch.delenv("TMPDIR", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", original_tempdir)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not scratch_root.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_unrelated_content_beside_the_temporary_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    temporary_stage = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_run = next(temporary_stage.glob(".run-*"))
    for entry in list(temporary_run.iterdir()):
        entry.unlink()
    (temporary_run / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (temporary_run / "keep.txt").write_text("keep\n")
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unexpected content" in blocker for blocker in report.blockers)
    assert (temporary_run / "keep.txt").read_text() == "keep\n"
    assert journal.is_file()


def test_iterate_cli_refuses_a_pivot_target_into_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    (work / "sub").mkdir()
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "pivot").symlink_to("../work/sub")
    (elsewhere / "out").symlink_to("pivot/../recipient/reports")
    _install_subprocess_stub(monkeypatch, template=template)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(elsewhere / "out" / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_write_report_file_refuses_a_hard_link_to_the_temporary_run_marker(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    stage_dir = _iterate_stage_dir(recipient)
    token = "token"
    temporary_run = stage_dir / f".run-{token}"
    temporary_run.mkdir(parents=True)
    marker = temporary_run / promotion_filesystem._STAGE_MARKER
    marker.write_text(f"{token}\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=stage_dir / "run" / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    report_path = tmp_path / "report.json"
    os.link(marker, report_path)

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=reserved_files)

    assert marker.read_text() == f"{token}\n"
    assert report_path.read_text() == f"{token}\n"


def test_run_marker_stays_outside_the_generated_git_index(tmp_path: Path) -> None:
    run_dir = tmp_path / "run"
    project_dir = run_dir / "iterate-donor"
    project_dir.mkdir(parents=True)
    (project_dir / "quickscale.yml").write_text("version: '1'\n")
    (project_dir / "README.md").write_text("project\n")
    marker = run_dir / promotion_filesystem._STAGE_MARKER
    marker.write_text("token\n")

    cli_git_ops._init_git_with_config(project_dir)

    tracked = subprocess.run(
        ["git", "-C", str(project_dir), "ls-tree", "-r", "--name-only", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert promotion_filesystem._STAGE_MARKER not in tracked
    assert marker.read_text() == "token\n"


def test_iterate_retry_recovers_after_a_second_early_discard_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert json.loads(journal.read_text())["phase"] == "applying"
    (project_dir / "keep.txt").write_text("keep\n")
    original_remove = promotion_recovery._remove_owned_tree

    def stop_during_discard(
        directory: Path,
        *,
        marker_name: str,
        token: str,
        expected_identity: tuple[int, int],
        label: str,
    ) -> None:
        if directory.name == "run":
            (project_dir / "keep.txt").unlink()
            raise SystemExit("simulated early-discard interruption")
        original_remove(
            directory,
            marker_name=marker_name,
            token=token,
            expected_identity=expected_identity,
            label=label,
        )

    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", stop_during_discard)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (project_dir / "quickscale.yml").is_file()
    assert not (project_dir / "keep.txt").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()

    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", original_remove)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_rename_path_refuses_an_occupied_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.mkdir()
    destination.mkdir()

    with pytest.raises(FileExistsError):
        recipient_promotion._rename_path(source, destination)

    assert source.is_dir()
    assert destination.is_dir()


def test_iterate_refuses_a_recipient_that_changed_after_preflight(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    _install_subprocess_stub(monkeypatch, template=template)

    def tamper(project_dir: Path, *, lock_fd: int | None = None) -> None:
        (recipient / "surprise.txt").write_text("changed\n")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", tamper)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("RECIPIENT that changed" in blocker for blocker in report.blockers)
    assert (recipient / "surprise.txt").is_file()
    assert not _iterate_retained_dir(recipient).exists()


def test_iterate_refuses_a_recipient_replaced_while_the_project_was_applied(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    _install_subprocess_stub(monkeypatch, template=template)

    def replace_recipient(project_dir: Path, *, lock_fd: int | None = None) -> None:
        shutil.rmtree(recipient)
        recipient.mkdir()
        (recipient / "quickscale.yml").write_text("someone else's project\n")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", replace_recipient)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("changed while it was applied" in blocker for blocker in report.blockers)
    assert (recipient / "quickscale.yml").read_text() == "someone else's project\n"
    assert not _iterate_retained_dir(recipient).exists()


def test_iterate_blocks_when_the_donor_lives_at_the_retained_path(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    retained = _iterate_retained_dir(recipient)
    shutil.move(str(donor), str(retained))

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=retained, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "DONOR and retained prior-recipient directory" in blocker
        for blocker in report.blockers
    )
    assert (retained / "quickscale.yml").is_file()


def test_iterate_retry_cleanup_keeps_the_marker_through_another_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    marker = retained / recipient_promotion._RETAINED_MARKER
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy
    original_recovery_remove_copy = promotion_recovery._remove_retained_copy

    def interrupt_first_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", interrupt_first_cleanup
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    def interrupt_retry_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "prior.txt").unlink()
        raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_copy", interrupt_retry_cleanup
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert marker.is_file()
    assert not (retained / "prior.txt").exists()
    assert journal.is_file()

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_copy", original_recovery_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not retained.exists()
    assert not journal.exists()


def test_iterate_restores_a_marker_only_retained_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert {entry.name for entry in retained.iterdir()} == {
        recipient_promotion._RETAINED_MARKER
    }
    assert journal.is_file()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    steps = {step.step: step.detail for step in report.completed_steps}
    assert "Restored the previous recipient" in steps["recover-interrupted-promotion"]
    assert not retained.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_to_restore_when_the_staged_project_is_gone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    shutil.move(str(project_dir), str(tmp_path / "moved-staged-project"))
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "publication may have completed" in blocker for blocker in report.blockers
    )
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_refuses_a_missing_stage_from_a_prepared_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A prepared stage that disappears without a discard transition is not ours."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def stop_at_prepared(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", stop_at_prepared
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", stop_at_prepared)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    assert project_dir.is_dir()
    shutil.move(str(project_dir), str(tmp_path / "moved-staged-project"))
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "no longer at the journal-recorded path" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert retained.exists() is False
    assert journal.is_file()


def test_iterate_refuses_a_replaced_published_recipient_before_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def replace_after_commit(source: Path, destination: Path) -> None:
        original_rename(source, destination)
        if source == project_dir:
            shutil.rmtree(recipient)
            recipient.mkdir()
            (recipient / "keep.txt").write_text("replacement\n")

    monkeypatch.setattr(recipient_promotion, "_rename_path", replace_after_commit)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "does not carry the published ownership marker" in blocker
        or "no longer the staged project recorded" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (recipient / "keep.txt").is_file()
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()


def test_iterate_refuses_a_foreign_published_marker_without_the_retained_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mismatched published token is not absence; preserve both and refuse."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy

    def interrupt_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated cleanup interruption")

    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", interrupt_cleanup)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert recipient.is_dir()
    assert retained.is_dir()
    assert journal.is_file()

    shutil.rmtree(retained)
    published_marker = recipient / recipient_promotion._PUBLISHED_MARKER
    assert published_marker.is_file()
    published_marker.write_text("foreign\n")
    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "different published ownership marker" in blocker for blocker in report.blockers
    ), report.blockers
    assert published_marker.read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_refuses_a_report_path_that_names_the_promotion_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    journal_bytes = journal.read_bytes()
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(ValueError, match="REPORT_PATH"):
        run_website_migration(
            WebsiteMigrationInput(
                mode="iterate",
                donor=donor,
                recipient=recipient,
                report_path=journal,
            )
        )

    assert journal.read_bytes() == journal_bytes
    assert retained.is_dir()


def test_iterate_waits_for_an_active_promotion_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    lock_descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
    released = threading.Event()

    def release() -> None:
        time.sleep(0.4)
        fcntl.flock(lock_descriptor, fcntl.LOCK_UN)
        os.close(lock_descriptor)
        released.set()

    thread = threading.Thread(target=release)
    thread.start()
    started = time.monotonic()
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )
    elapsed = time.monotonic() - started
    thread.join()

    assert released.is_set()
    assert elapsed >= 0.3
    assert report.status == "ready"
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_remove_retained_copy_refuses_a_replaced_tree(tmp_path: Path) -> None:
    retained = tmp_path / ".recipient.previous"
    retained.mkdir()
    (retained / recipient_promotion._RETAINED_MARKER).write_text("token\n")
    (retained / "prior.txt").write_text("prior\n")
    identity = recipient_promotion._stable_identity(retained)
    assert identity is not None

    moved = tmp_path / "moved-retained"
    retained.rename(moved)
    retained.mkdir()
    (retained / "keep.txt").write_text("keep\n")

    with pytest.raises(ValueError, match="identity changed"):
        recipient_promotion._remove_retained_copy(retained, "token", identity)

    assert (retained / "keep.txt").read_text() == "keep\n"
    assert (moved / "prior.txt").is_file()


def test_write_owner_marker_publishes_a_complete_token(tmp_path: Path) -> None:
    directory = tmp_path / "directory"
    directory.mkdir()

    recipient_promotion._write_owner_marker(directory, ".marker", "token")

    assert (directory / ".marker").read_text() == "token\n"
    assert not [
        entry
        for entry in tmp_path.iterdir()
        if entry.name.startswith(".marker.") and entry.suffix == ".tmp"
    ]


def test_classifier_refuses_restore_after_a_published_journal(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    retained = _iterate_retained_dir(recipient)
    stage_project = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    retained.mkdir(parents=True)
    (retained / "quickscale.yml").write_text("old recipient\n")
    stage_project.mkdir(parents=True)
    (stage_project / "quickscale.yml").write_text("staged project\n")
    journal = recipient_promotion.PromotionJournal(
        recipient=recipient,
        retained=retained,
        stage_project=stage_project,
        recipient_identity=recipient_promotion._stable_identity(retained),
        recipient_was_empty=False,
        staged_identity=recipient_promotion._stable_identity(stage_project),
        token="token",
        phase="published",
    )

    state = recipient_promotion._classify_promotion_state(journal)

    assert state.kind == "inconsistent"
    assert "completed publication" in state.detail


def test_iterate_holds_the_admission_lock_through_the_fresh_first_workflow(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_execute = execution._execute_fresh_first

    def assert_locked(report: object) -> object:
        descriptor = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)
        return original_execute(report)

    monkeypatch.setattr(execution, "_execute_fresh_first", assert_locked)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"


def test_iterate_apply_child_inherits_the_promotion_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    calls = _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    apply_calls = [
        call for call in calls if call["argv"][:2] == ("quickscale", "apply")
    ]
    assert len(apply_calls) == 1
    pass_fds = apply_calls[0]["pass_fds"]
    assert isinstance(pass_fds, tuple)
    assert len(pass_fds) == 1
    assert isinstance(pass_fds[0], int)


def test_promotion_lock_waits_for_a_child_surviving_the_parent(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    child: subprocess.Popen[bytes] | None = None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import fcntl, sys, time\n"
                    "fcntl.flock(int(sys.argv[1]), fcntl.LOCK_EX)\n"
                    "time.sleep(0.4)\n"
                ),
                str(descriptor),
            ],
            pass_fds=(descriptor,),
        )
        os.close(descriptor)
        descriptor = -1

        started = time.monotonic()
        with recipient_promotion._promotion_lock(recipient):
            elapsed = time.monotonic() - started
    finally:
        if descriptor != -1:
            os.close(descriptor)
        if child is not None:
            child.wait(timeout=10)

    assert elapsed >= 0.3
    with recipient_promotion._promotion_lock(recipient):
        pass


def test_write_report_file_refuses_a_hard_link_to_the_journal(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal.json"
    journal.write_text("journal\n")
    report_path = tmp_path / "report.json"
    os.link(journal, report_path)
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=tmp_path / "recipient",
    )
    report = _make_report(inputs, phase="dry-run")

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=[journal])

    assert journal.read_text() == "journal\n"


def test_write_report_file_refuses_a_destination_beneath_the_journal(
    tmp_path: Path,
) -> None:
    journal = tmp_path / "journal.json"
    report_path = journal / "report.json"
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=tmp_path / "recipient",
    )
    report = _make_report(inputs, phase="dry-run")

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=[journal])

    assert not journal.exists()
    assert not report_path.exists()


def test_validate_report_path_reserves_the_journal_in_every_mode(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)

    with pytest.raises(ValueError, match="REPORT_PATH"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=recipient,
                report_path=journal,
            )
        )


def test_iterate_refuses_a_replaced_retained_tree_before_rollback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    replacement = tmp_path / "retained-replacement"
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def tamper_then_fail(source: Path, destination: Path) -> None:
        if source == recipient and destination == retained:
            original_rename(source, destination)
            shutil.move(str(retained), str(replacement))
            retained.mkdir()
            (retained / "keep.txt").write_text("replacement\n")
            return
        if source == project_dir:
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", tamper_then_fail)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "no longer matches the recorded previous recipient" in blocker
        for blocker in report.blockers
    )
    assert (retained / "keep.txt").read_text() == "replacement\n"
    assert (replacement / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()
    assert not recipient.exists()


def test_plan_website_migration_iterate_returns_a_plan_only(tmp_path: Path) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"

    report = plan_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert report.phase == "planning-only"
    assert report.changed_files == []
    assert not recipient.exists()


def test_iterate_cli_writes_report_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    report_path = tmp_path / "report.json"
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("a dry run must not launch subprocesses"),
    )
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(report_path),
        ],
        stdout=stdout,
    )

    assert exit_code == 0
    summary, payload = stdout.getvalue().strip().split("\n\n", maxsplit=1)
    assert "Mode: iterate" in summary
    assert json.loads(payload)["mode"] == "iterate"
    assert report_path.is_file()
    assert json.loads(report_path.read_text())["mode"] == "iterate"


def test_parse_cli_args_supports_existing_recipient() -> None:
    inputs = parse_cli_args(
        [
            "iterate",
            "--donor",
            "/tmp/donor",
            "--recipient",
            "/tmp/recipient",
            "--existing-recipient",
        ]
    )
    assert inputs.existing_recipient is True
    assert (
        parse_cli_args(
            ["iterate", "--donor", "/tmp/donor", "--recipient", "/tmp/recipient"]
        ).existing_recipient
        is False
    )


def test_iterate_existing_recipient_migrates_the_baseline_in_place(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    git_marker = recipient / ".git" / "HEAD"
    git_marker.parent.mkdir()
    git_marker.write_text("ref: refs/heads/main\n")
    calls = _install_subprocess_stub(monkeypatch, template=None)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            existing_recipient=True,
        )
    )

    assert report.status == "ready"
    assert report.phase == "fresh-first-executed"
    assert not [call for call in calls if call["argv"][:2] == ("quickscale", "apply")]
    assert "regenerate-recipient" not in [step.step for step in report.completed_steps]
    skipped = {step.step: step.detail for step in report.skipped_steps}
    assert "Existing recipient requested" in skipped["regenerate-recipient"]
    assert any(
        check.name == "existing-recipient-baseline" and check.status == "passed"
        for check in report.preflight_checks
    )
    assert any(
        check.name == "existing-recipient-clean-tree" and check.status == "passed"
        for check in report.preflight_checks
    )
    assert git_marker.read_text() == "ref: refs/heads/main\n"
    assert (recipient / "MIGRATION_PROMPT.md").is_file()
    assert not _iterate_stage_dir(recipient).exists()


def test_iterate_existing_recipient_blocks_on_dirty_tracked_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    git_marker = recipient / ".git" / "HEAD"
    git_marker.parent.mkdir()
    git_marker.write_text("ref: refs/heads/main\n")
    _install_subprocess_stub(monkeypatch, git_clean=False)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            existing_recipient=True,
        )
    )

    assert report.status == "blocked"
    assert any("uncommitted tracked changes" in blocker for blocker in report.blockers)
    assert any(
        check.name == "existing-recipient-clean-tree" and check.status == "failed"
        for check in report.preflight_checks
    )
    # The blocked run never mutates the recipient.
    assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_iterate_existing_recipient_allows_non_git_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    _install_subprocess_stub(monkeypatch, git_repo=False)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            existing_recipient=True,
        )
    )

    assert report.status == "ready"
    assert any(
        check.name == "existing-recipient-clean-tree" and check.status == "passed"
        for check in report.preflight_checks
    )


def test_iterate_existing_recipient_blocks_when_git_probe_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    _install_subprocess_stub(monkeypatch, git_available=False)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            existing_recipient=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "Could not verify whether the existing RECIPIENT is a git repository" in blocker
        for blocker in report.blockers
    )
    assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_iterate_existing_recipient_dry_run_plans_no_regeneration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: pytest.fail("a dry run must not launch subprocesses"),
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            existing_recipient=True,
        )
    )

    assert report.status == "ready"
    assert [action.step for action in report.planned_actions] == [
        "read-donor-config",
        "use-existing-recipient",
        "run-fresh-first-migration",
    ]
    assert not any(action.destructive for action in report.planned_actions)


def test_iterate_existing_recipient_blocks_without_an_applied_project(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            existing_recipient=True,
        )
    )

    assert report.status == "blocked"
    assert any("must be an applied QuickScale project" in b for b in report.blockers)
    assert not recipient.exists()


def test_iterate_existing_recipient_blocks_on_a_module_mismatch(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path, slug="iterate-donor", modules=("auth",))
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            existing_recipient=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "does not match the donor-derived desired state" in b and "modules" in b
        for b in report.blockers
    )


def test_iterate_existing_recipient_accepts_plan_resolved_required_modules(
    tmp_path: Path,
) -> None:
    donor = _write_donor(
        tmp_path, slug="iterate-donor", modules=("auth", "listings", "forms")
    )
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    planned = ("auth", "listings", "forms", "orgs", "storage", "analytics")
    planned += ("notifications",)
    (recipient / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        "  slug: iterate-donor\n"
        "  package: iterate_donor\n"
        "  theme: showcase_react\n"
        "modules:\n" + "".join(f"  {name}: null\n" for name in planned) + "docker: {}\n"
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            existing_recipient=True,
        )
    )

    assert not any("does not match" in b for b in report.blockers)
    assert any(
        check.name == "existing-recipient-baseline" and check.status == "passed"
        for check in report.preflight_checks
    )


def test_remove_retained_copy_keeps_the_marker_when_a_child_removal_stops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    retained = tmp_path / ".recipient.previous"
    retained.mkdir()
    (retained / recipient_promotion._RETAINED_MARKER).write_text("token\n")
    (retained / "first.txt").write_text("first\n")
    (retained / "second.txt").write_text("second\n")
    identity = recipient_promotion._stable_identity(retained)
    assert identity is not None
    original_unlink = recipient_promotion.os.unlink

    def stop_on_a_child(path: object, *args: object, **kwargs: object) -> None:
        if path != recipient_promotion._RETAINED_MARKER:
            raise OSError("simulated child-removal interruption")
        original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(recipient_promotion.os, "unlink", stop_on_a_child)
    with pytest.raises(OSError, match="child-removal"):
        recipient_promotion._remove_retained_copy(retained, "token", identity)

    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert any(
        entry.is_file()
        for entry in retained.iterdir()
        if entry.name != recipient_promotion._RETAINED_MARKER
    )

    monkeypatch.setattr(recipient_promotion.os, "unlink", original_unlink)
    recipient_promotion._remove_retained_copy(retained, "token", identity)
    assert not retained.exists()


def test_iterate_dry_run_does_not_create_the_promotion_lock(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "ready"
    assert not recipient_promotion._iterate_promotion_lock(recipient).exists()


def test_promotion_lock_path_resolves_recipient_aliases(tmp_path: Path) -> None:
    real = tmp_path / "real-recipient"
    real.mkdir()
    alias = tmp_path / "alias-recipient"
    alias.symlink_to(real)

    assert recipient_promotion._iterate_promotion_lock(
        alias
    ) == recipient_promotion._iterate_promotion_lock(real)


def test_iterate_preserves_a_foreign_retained_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    (recipient / recipient_promotion._RETAINED_MARKER).write_text("foreign\n")
    _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "Could not record the ownership marker" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert (recipient / recipient_promotion._RETAINED_MARKER).read_text() == "foreign\n"
    assert not retained.exists()
    assert journal.is_file()

    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "different retained ownership marker" in blocker for blocker in retry.blockers
    )
    assert (recipient / recipient_promotion._RETAINED_MARKER).read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_retry_cleanup_records_the_published_phase(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy

    def interrupt_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated process termination")

    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", interrupt_cleanup)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not retained.exists()
    assert not journal.exists()


def test_iterate_refuses_an_unowned_staged_tree_on_a_stale_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    moved = tmp_path / "moved-staged-project"
    shutil.move(str(project_dir), str(moved))
    unrelated = stage_dir / "other-app"
    unrelated.mkdir()
    (unrelated / "quickscale.yml").write_text("unrelated project\n")
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "staged project is no longer at the journal-recorded path" in blocker
        for blocker in report.blockers
    )
    assert (unrelated / "quickscale.yml").read_text() == "unrelated project\n"
    assert journal.is_file()


def test_iterate_refuses_unexpected_stage_content_before_clearing_the_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    unexpected = project_dir.parent / "unexpected.txt"
    unexpected.write_text("keep\n")
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("holds unexpected content" in blocker for blocker in report.blockers), (
        report.blockers
    )
    assert unexpected.read_text() == "keep\n"
    assert project_dir.is_dir()
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_recovers_a_stale_journal_when_the_donor_slug_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    old_project_dir = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert old_project_dir.is_dir()
    assert journal.is_file()

    renamed_donor = _generate_project(tmp_path / "renamed-donor-root", "renamed-donor")
    renamed_template = _generate_project(
        tmp_path / "renamed-template-root", "renamed-donor"
    )
    _install_subprocess_stub(monkeypatch, template=renamed_template)
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=renamed_donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert not old_project_dir.exists()
    assert not (stage_dir / "run" / "renamed-donor").exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_finishes_a_restore_whose_marker_removal_failed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    original_remove_marker = promotion_recovery._remove_retained_marker

    def fail_marker_removal(directory: Path) -> None:
        raise OSError("simulated marker-removal failure")

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_marker", fail_marker_removal
    )
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "retained ownership marker could not be removed" in blocker
        for blocker in report.blockers
    )
    assert recipient.is_dir()
    assert (recipient / recipient_promotion._RETAINED_MARKER).is_file()
    assert journal.is_file()

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_marker", original_remove_marker
    )
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_to_restore_a_retained_directory_without_a_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    (retained / recipient_promotion._RETAINED_MARKER).unlink()
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("has no ownership marker" in blocker for blocker in report.blockers)
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_refuses_an_empty_replacement_for_a_non_empty_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A markerless empty retained directory is not proof for a non-empty recipient."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    for entry in list(retained.iterdir()):
        if entry.is_dir():
            shutil.rmtree(entry)
        else:
            entry.unlink()
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("non-empty recipient" in blocker for blocker in report.blockers)
    assert retained.is_dir()
    assert not any(retained.iterdir())
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_restores_an_empty_previous_recipient_without_a_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The journal's recorded emptiness is the ownership proof for an empty prior recipient."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    (retained / recipient_promotion._RETAINED_MARKER).unlink()
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    steps = {step.step: step.detail for step in report.completed_steps}
    assert "Restored the previous recipient" in steps["recover-interrupted-promotion"]
    assert not retained.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_validate_report_path_reserves_published_marker_and_alias_journal(
    tmp_path: Path,
) -> None:
    real = tmp_path / "real-recipient"
    real.mkdir()
    alias = tmp_path / "alias-recipient"
    alias.symlink_to(real)
    journal = recipient_promotion._iterate_promotion_journal(real)
    journal.write_text("journal\n")

    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=alias,
                report_path=journal,
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="iterate",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real / recipient_promotion._PUBLISHED_MARKER,
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=journal / "report.json",
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real
                / recipient_promotion._PUBLISHED_MARKER
                / "report.json",
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real / recipient_promotion._RETAINED_MARKER,
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real / recipient_promotion._RETAINED_MARKER / "report.json",
            )
        )
    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real / ".QS-RETAINED-OWNER" / "report.json",
            )
        )
    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=real,
                report_path=real / "report.json",
            )
        )


def test_iterate_refuses_a_lock_inside_the_donor(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path)
    recipient = donor / "scratch"

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "non-overlapping directories" in blocker for blocker in report.blockers
    ), report.blockers
    assert not (donor / ".scratch.promotion.lock").exists()


def test_iterate_retry_upgrades_a_prepared_journal_before_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal
    original_recovery_remove_copy = promotion_recovery._remove_retained_copy

    def stop_after_the_commit(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("phase") == "published":
            raise SystemExit("simulated termination after the commit")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", stop_after_the_commit
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "prepared"

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)

    def interrupt_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        (retained_dir / "quickscale.yml").unlink()
        raise SystemExit("simulated cleanup interruption")

    monkeypatch.setattr(promotion_recovery, "_remove_retained_copy", interrupt_cleanup)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_copy", original_recovery_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not retained.exists()
    assert not journal.exists()


def test_iterate_retry_recovers_a_crash_before_moving_the_recipient_aside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The prior recipient carries its marker before the first rename."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def terminate_before_retention(source: Path, destination: Path) -> None:
        if source == recipient and destination == retained:
            raise SystemExit("simulated process termination")
        original_rename(source, destination)

    monkeypatch.setattr(recipient_promotion, "_rename_path", terminate_before_retention)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (recipient / recipient_promotion._RETAINED_MARKER).is_file()
    assert not retained.exists()
    assert journal.is_file()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert not (recipient / "prior.txt").exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retry_recovers_a_marker_only_recipient_after_a_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A previously empty recipient restored with only its marker stays retryable."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    original_remove_marker = promotion_recovery._remove_retained_marker

    def fail_marker_removal(directory: Path) -> None:
        raise OSError("simulated marker-removal failure")

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_marker", fail_marker_removal
    )
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "retained ownership marker could not be removed" in blocker
        for blocker in report.blockers
    )
    assert {entry.name for entry in recipient.iterdir()} == {
        recipient_promotion._RETAINED_MARKER
    }
    assert journal.is_file()

    monkeypatch.setattr(
        promotion_recovery, "_remove_retained_marker", original_remove_marker
    )
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_rollback_keeps_the_journal_when_staging_holds_unexpected_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path
    original_apply = regeneration._run_iterate_apply
    unexpected = project_dir.parent / "unexpected.txt"

    def apply_and_add_unexpected(project: Path, *, lock_fd: int | None = None) -> None:
        original_apply(project, lock_fd=lock_fd)
        unexpected.write_text("keep\n")

    def fail_commit(source: Path, destination: Path) -> None:
        if source == project_dir:
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_run_iterate_apply", apply_and_add_unexpected)
    monkeypatch.setattr(recipient_promotion, "_rename_path", fail_commit)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("holds unexpected content" in blocker for blocker in report.blockers), (
        report.blockers
    )
    assert (recipient / "prior.txt").is_file()
    assert (recipient / recipient_promotion._RETAINED_MARKER).is_file()
    assert journal.is_file()
    assert unexpected.read_text() == "keep\n"

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    monkeypatch.setattr(regeneration, "_run_iterate_apply", original_apply)
    unexpected.unlink()
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_mixed_stage_without_deleting_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    stage_dir = _iterate_stage_dir(recipient)
    stranger = stage_dir / "run" / "iterate-donor"
    stranger.mkdir(parents=True)
    (stranger / "keep.txt").write_text("keep\n")
    other_project = stage_dir / "other-app"
    other_project.mkdir()
    (other_project / "quickscale.yml").write_text("other project\n")
    _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unowned staging directory" in blocker for blocker in report.blockers)
    assert (stranger / "keep.txt").read_text() == "keep\n"
    assert (other_project / "quickscale.yml").read_text() == "other project\n"
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"


def test_iterate_rollback_refuses_a_restored_directory_missing_its_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path

    def fail_commit_and_strip_retained(source: Path, destination: Path) -> None:
        if source == project_dir:
            for entry in list(retained.iterdir()):
                if entry.name == recipient_promotion._RETAINED_MARKER:
                    continue
                if entry.is_dir():
                    shutil.rmtree(entry)
                else:
                    entry.unlink()
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    monkeypatch.setattr(
        recipient_promotion, "_rename_path", fail_commit_and_strip_retained
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "no longer holds the previous recipient's content" in blocker
        for blocker in report.blockers
    )
    assert journal.is_file()
    assert not recipient.exists()
    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert not any(
        entry.name != recipient_promotion._RETAINED_MARKER
        for entry in retained.iterdir()
    )

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "no longer holds the previous recipient's content" in blocker
        or "empty replacement for a non-empty recipient" in blocker
        for blocker in retry.blockers
    ), retry.blockers
    assert journal.is_file()


def test_write_report_file_refuses_the_retained_marker_from_the_production_list(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    retained_marker = recipient / recipient_promotion._RETAINED_MARKER
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    child = retained_marker / "report.json"
    case_child = recipient / ".QS-RETAINED-OWNER" / "report.json"

    for destination in (retained_marker, child, case_child):
        with pytest.raises(ValueError, match="reserved path"):
            write_report_file(report, destination, reserved_paths=reserved_files)

    assert not retained_marker.exists()
    assert not child.exists()
    assert not (recipient / ".QS-RETAINED-OWNER").exists()

    retained_marker.write_text("token\n")
    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, retained_marker, reserved_paths=reserved_files)

    assert retained_marker.read_text() == "token\n"


def test_iterate_refuses_a_marker_only_recipient_without_a_proven_journal(
    tmp_path: Path,
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    marker = recipient / recipient_promotion._RETAINED_MARKER
    marker.write_text("foreign\n")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "Refusing to replace a non-QuickScale RECIPIENT" in blocker
        for blocker in report.blockers
    )

    stage_project = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    recipient_promotion._write_promotion_journal(
        recipient_promotion._iterate_promotion_journal(recipient),
        recipient=recipient,
        project_dir=stage_project,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=recipient_promotion._stable_identity(recipient),
        recipient_was_empty=True,
        staged_identity=(1, 2),
        token="journal-token",
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "Refusing to replace a non-QuickScale RECIPIENT" in blocker
        for blocker in report.blockers
    )

    marker.write_text("journal-token\n")
    (recipient / "unrelated.txt").write_text("unexpected\n")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "Refusing to replace a non-QuickScale RECIPIENT" in blocker
        for blocker in report.blockers
    )


def test_iterate_refuses_a_stage_with_a_linked_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    stranger = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    stranger.mkdir(parents=True)
    (stranger / "keep.txt").write_text("keep\n")
    (stranger / "quickscale.yml").symlink_to(donor / "quickscale.yml")
    _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unowned staging directory" in blocker for blocker in report.blockers)
    assert (stranger / "keep.txt").read_text() == "keep\n"
    assert (stranger / "quickscale.yml").is_symlink()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"


def test_iterate_retry_recovers_a_journal_backed_stage_without_its_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert journal.is_file()
    (project_dir / "quickscale.yml").unlink()
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not project_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_rollback_defers_staged_cleanup_across_a_donor_slug_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    old_project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename(monkeypatch, old_project_dir)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert journal.is_file()
    assert old_project_dir.is_dir()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    renamed_donor = _generate_project(tmp_path / "renamed-donor-root", "renamed-donor")
    renamed_template = _generate_project(
        tmp_path / "renamed-template-root", "renamed-donor"
    )
    _install_subprocess_stub(monkeypatch, template=renamed_template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=renamed_donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not old_project_dir.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_staged_replacement_with_the_recorded_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    replacement = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    replacement.mkdir(parents=True)
    (replacement / "keep.txt").write_text("keep\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=replacement,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=recipient_promotion._stable_identity(replacement),
        token="token",
    )
    _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "has no published ownership marker" in blocker for blocker in report.blockers
    )
    assert (replacement / "keep.txt").read_text() == "keep\n"
    assert journal.is_file()


def test_remove_staged_project_moves_the_tree_to_a_quarantine_before_deleting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    staged = _iterate_stage_dir(tmp_path / "recipient") / "run" / "iterate-donor"
    staged.mkdir(parents=True)
    recipient_promotion._write_owner_marker(
        staged.parent, promotion_filesystem._STAGE_MARKER, "token"
    )
    marker = staged / recipient_promotion._PUBLISHED_MARKER
    marker.write_text("token\n")
    (staged / "first.txt").write_text("first\n")
    (staged / "second.txt").write_text("second\n")
    identity = recipient_promotion._stable_identity(staged)
    journal_path = tmp_path / "journal.json"
    quarantine = promotion_staging._quarantine_path(staged.parent, staged.name, "token")
    original_unlink = recipient_promotion.os.unlink

    def stop_on_a_child(path: object, *args: object, **kwargs: object) -> None:
        if path != recipient_promotion._PUBLISHED_MARKER:
            raise OSError("simulated child-removal interruption")
        original_unlink(path, *args, **kwargs)

    journal = recipient_promotion.PromotionJournal(
        recipient=tmp_path / "recipient",
        retained=_iterate_retained_dir(tmp_path / "recipient"),
        stage_project=staged,
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=identity,
        token="token",
        phase="prepared",
        run_identity=recipient_promotion._stable_identity(staged.parent),
        stage_identity=recipient_promotion._stable_identity(staged.parent.parent),
    )
    monkeypatch.setattr(recipient_promotion.os, "unlink", stop_on_a_child)
    with pytest.raises(OSError, match="child-removal"):
        promotion_staging._remove_staged_project(journal, journal_path)

    assert quarantine.is_dir()
    assert (quarantine / recipient_promotion._PUBLISHED_MARKER).is_file()
    assert any(entry.is_file() for entry in quarantine.iterdir())

    monkeypatch.setattr(recipient_promotion.os, "unlink", original_unlink)
    promotion_staging._remove_staged_project(journal, journal_path)
    assert not quarantine.exists()
    assert not staged.exists()


def test_iterate_restores_a_recipient_with_a_symlinked_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "real-config.yml").write_text("previous recipient\n")
    (recipient / "quickscale.yml").symlink_to(recipient / "real-config.yml")
    (recipient / "prior.txt").write_text("prior\n")
    retained = _iterate_retained_dir(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert (retained / "quickscale.yml").is_symlink()
    assert not (retained / "quickscale.yml").exists()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not retained.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_rename_noreplace_uses_the_macos_primitive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeRename:
        argtypes: object = None
        restype: object = None

        def __init__(self) -> None:
            self.calls: list[tuple[bytes, bytes, int]] = []

        def __call__(self, source: bytes, destination: bytes, flags: int) -> int:
            self.calls.append((source, destination, flags))
            return 0

    class FakeLibc:
        def __init__(self) -> None:
            self.renamex_np = FakeRename()

    fake = FakeLibc()
    monkeypatch.setattr(
        promotion_filesystem.ctypes, "CDLL", lambda *args, **kwargs: fake
    )
    source = tmp_path / "source"
    destination = tmp_path / "destination"

    promotion_filesystem._rename_noreplace(source, destination)

    assert fake.renamex_np.calls == [
        (os.fsencode(source), os.fsencode(destination), 0x00000004)
    ]


def test_rename_noreplace_refuses_a_host_without_a_primitive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeLibc:
        pass

    monkeypatch.setattr(
        promotion_filesystem.ctypes, "CDLL", lambda *args, **kwargs: FakeLibc()
    )

    with pytest.raises(ValueError, match="does not support an atomic no-replace"):
        promotion_filesystem._rename_path(tmp_path / "source", tmp_path / "destination")


def test_iterate_refuses_an_empty_unproven_staged_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    replacement = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    replacement.mkdir(parents=True)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=replacement,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=recipient_promotion._stable_identity(replacement),
        token="token",
    )
    _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "is empty and has no published ownership marker" in blocker
        for blocker in report.blockers
    ), report.blockers
    assert replacement.is_dir()
    assert journal.is_file()


def test_iterate_retries_a_final_staged_cleanup_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    staged = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    staged.parent.mkdir(parents=True, exist_ok=True)
    recipient_promotion._write_owner_marker(
        staged.parent, promotion_filesystem._STAGE_MARKER, "token"
    )
    quarantine = promotion_staging._quarantine_path(staged.parent, staged.name, "token")
    quarantine.mkdir(parents=True)
    (quarantine / recipient_promotion._PUBLISHED_MARKER).write_text("token\n")
    (quarantine / "kept.txt").write_text("kept\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=staged,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=recipient_promotion._stable_identity(quarantine),
        token="token",
        run_identity=recipient_promotion._stable_identity(staged.parent),
        stage_identity=recipient_promotion._stable_identity(staged.parent.parent),
    )
    _install_subprocess_stub(monkeypatch, template=template)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not quarantine.exists()
    assert not staged.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_cli_refuses_a_report_path_through_an_aliased_ancestor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    alias = tmp_path / "alias"
    alias.symlink_to(tmp_path)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(alias / "recipient" / "reports" / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_cli_refuses_a_report_path_through_the_recipient_report_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    alias = work / "alias"
    alias.symlink_to(recipient / "reports")
    _install_subprocess_stub(monkeypatch, template=template)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(alias / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not _iterate_retained_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_cli_refuses_a_report_path_through_the_retained_report_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    alias = work / "alias"
    alias.symlink_to(retained / "reports")
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(alias / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_cli_refuses_a_relative_target_into_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    work = tmp_path / "work"
    deep = work / "deep"
    deep.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    alias = deep / "alias"
    alias.symlink_to(elsewhere)
    (elsewhere / "out").symlink_to("../work/recipient/reports")
    _install_subprocess_stub(monkeypatch, template=template)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(alias / "out" / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_cli_refuses_a_relative_target_into_the_retained_tree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    work = tmp_path / "work"
    deep = work / "deep"
    deep.mkdir(parents=True)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    alias = deep / "alias"
    alias.symlink_to(elsewhere)
    (elsewhere / "out").symlink_to("../work/.recipient.previous/reports")
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(alias / "out" / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_cli_refuses_a_report_path_inside_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _install_subprocess_stub(monkeypatch, apply_returncode=1)
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(recipient / "run.json"),
        ],
        stdout=stdout,
    )

    assert exit_code == 2
    assert not recipient.exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_cli_refuses_a_report_inside_the_recipient_during_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(recipient / "run.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()
    assert not (recipient / "run.json").exists()


def test_iterate_cli_retry_writes_a_report_outside_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    report_path = tmp_path / "report.json"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 0
    assert report_path.is_file()
    assert not retained.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_retries_after_an_interrupted_marker_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_marker(source: Path, destination: Path) -> None:
        if destination == project_dir / recipient_promotion._PUBLISHED_MARKER:
            raise SystemExit("simulated marker publication interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()
    assert any(
        entry.name.startswith(f".{recipient_promotion._PUBLISHED_MARKER}.")
        for entry in project_dir.iterdir()
    )

    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_cli_report_write_cannot_occupy_the_recipient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    report_target = tmp_path / "reports-target"
    report_target.mkdir()
    (recipient / "reports").symlink_to(report_target)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(recipient / "reports" / "run.json"),
        ],
        stdout=stdout,
    )

    # The lexical destination traverses the recipient even though its link
    # resolves outside; admission refuses it before any promotion mutation.
    assert exit_code == 2
    assert not (report_target / "run.json").exists()
    assert recipient.is_dir()
    assert not retained.exists()
    assert not journal.exists()


def test_iterate_retries_after_an_interrupted_retained_marker_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_retained_marker(source: Path, destination: Path) -> None:
        if destination == recipient / recipient_promotion._RETAINED_MARKER:
            raise SystemExit("simulated retained-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_retained_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not any(recipient.iterdir())
    assert journal.is_file()
    assert any(
        entry.name.startswith(f".{recipient_promotion._RETAINED_MARKER}.")
        for entry in tmp_path.iterdir()
    )

    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_write_report_file_refuses_a_reserved_directory(tmp_path: Path) -> None:
    recipient = tmp_path / "recipient"
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    target = recipient / "run.json"

    with pytest.raises(ValueError, match="reserved directory"):
        write_report_file(report, target, reserved_directories=[recipient])

    assert not recipient.exists()
    assert not target.exists()


def test_reserved_prefix_match_is_case_insensitive() -> None:
    reserved = Path("/tmp/recipient/.qs-retained-owner")
    assert _reserved_prefix_match(
        Path("/tmp/RECIPIENT/.QS-RETAINED-OWNER/run.json"), reserved
    )
    assert not _reserved_prefix_match(
        Path("/tmp/recipient/.qs-published-owner/run.json"), reserved
    )
    assert not _reserved_prefix_match(Path("/tmp/other/run.json"), reserved)


def test_write_report_file_case_alias_on_a_case_insensitive_volume(
    tmp_path: Path,
) -> None:
    probe = tmp_path / "case-probe"
    probe.write_text("probe\n")
    if not (tmp_path / "CASE-PROBE").exists():
        pytest.skip("a case-insensitive volume is required for this control")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    alias = recipient / ".QS-RETAINED-OWNER" / "report.json"

    with pytest.raises(ValueError, match="reserved promotion path"):
        promotion_paths._validate_report_path(
            WebsiteMigrationInput(
                mode="fresh-first",
                donor=tmp_path / "donor",
                recipient=recipient,
                report_path=alias,
            )
        )
    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, alias, reserved_paths=reserved_files)

    assert not (recipient / recipient_promotion._RETAINED_MARKER).exists()
    assert not (recipient / ".QS-RETAINED-OWNER").exists()


def test_write_report_file_survives_a_reserved_path_under_a_file(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    retained_dir = _iterate_retained_dir(recipient)
    retained_dir.write_text("foreign\n")
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=recipient
    )
    report = _make_report(inputs, phase="dry-run")
    report_path = tmp_path / "report.json"

    written = write_report_file(report, report_path, reserved_paths=reserved_files)

    assert written == report_path.resolve()
    assert json.loads(report_path.read_text())["mode"] == "iterate"
    assert retained_dir.read_text() == "foreign\n"


def test_write_report_file_refuses_a_late_reserved_alias(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reserved = tmp_path / "journal.json"
    report_path = tmp_path / "report.json"
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")
    original_mkstemp = report_rendering.tempfile.mkstemp
    created: list[Path] = []

    def record_mkstemp(*args: object, **kwargs: object) -> tuple[int, str]:
        descriptor, name = original_mkstemp(*args, **kwargs)
        created.append(Path(name))
        return descriptor, name

    original_fsync = report_rendering.os.fsync

    def fsync_then_alias(descriptor: int) -> None:
        original_fsync(descriptor)
        if created and not reserved.exists():
            report_rendering.os.link(created[0], reserved)

    monkeypatch.setattr(report_rendering.tempfile, "mkstemp", record_mkstemp)
    monkeypatch.setattr(report_rendering.os, "fsync", fsync_then_alias)

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=[reserved])

    assert not report_path.exists()
    assert reserved.is_file()


def test_iterate_retry_preserves_a_replacement_after_a_quarantine_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    staged = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    quarantine = promotion_staging._quarantine_path(staged.parent, staged.name, token)
    original_remove = promotion_staging._remove_owned_tree

    def stop_at_quarantine(*args: object, **kwargs: object) -> None:
        raise SystemExit("simulated quarantine interruption")

    monkeypatch.setattr(promotion_staging, "_remove_owned_tree", stop_at_quarantine)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert quarantine.is_dir()
    assert not staged.exists()
    staged.mkdir()
    (staged / "keep.txt").write_text("keep\n")

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    monkeypatch.setattr(promotion_staging, "_remove_owned_tree", original_remove)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("both the staged project" in blocker for blocker in report.blockers), (
        report.blockers
    )
    assert (staged / "keep.txt").read_text() == "keep\n"
    assert quarantine.is_dir()
    assert journal.is_file()


def test_iterate_retry_finishes_a_quarantine_whose_marker_was_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    staged = stage_dir / "run" / "iterate-donor"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def write_then_stop(journal_path: Path, **kwargs: object) -> None:
        original_write(journal_path, **kwargs)
        if kwargs.get("phase") == "prepared":
            raise SystemExit("simulated process termination")

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", write_then_stop
    )
    monkeypatch.setattr(regeneration, "_write_promotion_journal", write_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    quarantine = promotion_staging._quarantine_path(staged.parent, staged.name, token)
    original_remove = promotion_staging._remove_owned_tree

    def stop_after_marker(*args: object, **kwargs: object) -> None:
        for child in list(quarantine.iterdir()):
            if child.name == recipient_promotion._PUBLISHED_MARKER:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        (quarantine / recipient_promotion._PUBLISHED_MARKER).unlink()
        raise SystemExit("simulated final-boundary interruption")

    monkeypatch.setattr(promotion_staging, "_remove_owned_tree", stop_after_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert quarantine.is_dir()
    assert not any(quarantine.iterdir())
    assert not staged.exists()

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    monkeypatch.setattr(promotion_staging, "_remove_owned_tree", original_remove)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not quarantine.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_validate_report_path_rejects_raw_parent_traversal(
    tmp_path: Path,
) -> None:
    """An input-level ``..`` must not hide a walk through the recipient."""
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    direct = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=recipient / ".." / "report.json",
    )
    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(direct)

    alias = tmp_path / "alias"
    alias.symlink_to(recipient)
    through_link = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=alias / ".." / "report.json",
    )
    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(through_link)

    assert not (tmp_path / "report.json").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"


def test_validate_report_path_rejects_a_relative_target_that_walks_the_recipient(
    tmp_path: Path,
) -> None:
    """A relative symlink target with ``..`` is refused even when it ends outside."""
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "recipient"
    _write_previous_recipient(recipient)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "out").symlink_to("../work/recipient/../report.json")
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=elsewhere / "out",
    )

    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(inputs)

    assert not (work / "report.json").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"


def test_iterate_cli_refuses_raw_traversal_during_pending_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pending-recovery retry refuses a raw traversal before it recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(recipient / ".." / "report.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not (tmp_path / "report.json").exists()
    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_cli_dry_run_reserves_staged_published_markers(
    tmp_path: Path,
) -> None:
    """Both published-marker locations are reserved at dry-run admission."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    project_dir = stage_dir / "run" / "iterate-donor"
    project_dir.mkdir(parents=True)
    token = "token"
    published_marker = project_dir / recipient_promotion._PUBLISHED_MARKER
    published_marker.write_text(f"{token}\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=project_dir,
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=recipient_promotion._stable_identity(project_dir),
        token=token,
    )
    quarantine = promotion_staging._quarantine_path(
        project_dir.parent, project_dir.name, token
    )
    reserved_files, _ = promotion_paths._reserved_promotion_paths(recipient)
    assert published_marker in reserved_files
    assert quarantine / recipient_promotion._PUBLISHED_MARKER in reserved_files

    for target in (
        published_marker,
        quarantine / recipient_promotion._PUBLISHED_MARKER,
    ):
        exit_code = run_website_migration_cli(
            [
                "iterate",
                "--donor",
                str(donor),
                "--recipient",
                str(recipient),
                "--dry-run",
                "--report-path",
                str(target),
            ],
            stdout=io.StringIO(),
        )
        assert exit_code == 2

    quarantine_marker = quarantine / recipient_promotion._PUBLISHED_MARKER
    quarantine.mkdir(parents=True)
    quarantine_marker.write_text(f"{token}\n")
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    report = _make_report(inputs, phase="dry-run")
    for index, marker_path in enumerate((published_marker, quarantine_marker)):
        external = tmp_path / f"linked-marker-{index}.json"
        os.link(marker_path, external)
        with pytest.raises(ValueError, match="reserved promotion path"):
            promotion_paths._validate_report_path(
                WebsiteMigrationInput(
                    mode="iterate",
                    donor=donor,
                    recipient=recipient,
                    report_path=external,
                )
            )
        with pytest.raises(ValueError, match="reserved path"):
            write_report_file(report, external, reserved_paths=reserved_files)
        assert marker_path.read_text() == f"{token}\n"

    assert published_marker.read_text() == f"{token}\n"
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_cli_dry_run_refuses_the_temporary_run_marker(
    tmp_path: Path,
) -> None:
    """The temporary run's marker is reserved before any dry-run mutation."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    token = "token"
    temporary_run = stage_dir / f".run-{token}"
    temporary_run.mkdir(parents=True)
    marker = temporary_run / promotion_filesystem._STAGE_MARKER
    marker.write_text(f"{token}\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=stage_dir / "run" / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(marker),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert marker.read_text() == f"{token}\n"
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_cli_diagnoses_a_report_path_symlink_loop(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A loop is diagnosed explicitly instead of silently truncating the walk."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    first = tmp_path / "first"
    second = tmp_path / "second"
    first.symlink_to(second)
    second.symlink_to(first)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(first / "report.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert "symbolic-link loop" in capsys.readouterr().err
    assert not recipient.exists()


def test_iterate_refuses_two_stage_marker_temporaries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A second marker temporary is foreign content and is preserved."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    temporary_stage = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_run = next(temporary_stage.glob(".run-*"))
    for entry in list(temporary_run.iterdir()):
        entry.unlink()
    first = temporary_run / f".{promotion_filesystem._STAGE_MARKER}.first.tmp"
    second = temporary_run / f".{promotion_filesystem._STAGE_MARKER}.second.tmp"
    first.write_text("first\n")
    second.write_text("second\n")
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("more than one marker temporary" in b for b in report.blockers)
    assert first.read_text() == "first\n"
    assert second.read_text() == "second\n"
    assert journal.is_file()


def test_iterate_refuses_the_run_directory_beside_a_marker_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both spellings of the run directory are not a legitimate creation state."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    token = "token"
    stage_dir.mkdir()
    run_dir = stage_dir / "run"
    run_dir.mkdir()
    (run_dir / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (stage_dir / f".run-{token}").mkdir()
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=run_dir / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "both the run directory and its marker temporary" in b for b in report.blockers
    ), report.blockers
    assert run_dir.is_dir()
    assert (stage_dir / f".run-{token}").is_dir()
    assert journal.is_file()


def test_iterate_cleanup_refuses_a_foreign_run_marker_before_deletions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Post-publication cleanup validates the run marker before .venv or retained."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)

    def stop_before_finish(**kwargs: object) -> None:
        raise SystemExit("simulated termination before cleanup")

    monkeypatch.setattr(recipient_promotion, "_finish_promotion", stop_before_finish)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    marker = run_dir / promotion_filesystem._STAGE_MARKER
    assert marker.is_file()
    assert not (recipient / ".venv").exists()
    foreign_venv = recipient / ".venv"
    foreign_venv.mkdir()
    (foreign_venv / "keep.txt").write_text("keep\n")
    assert retained.is_dir()
    assert json.loads(journal.read_text())["phase"] == "published"
    marker.write_text("foreign\n")

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("different ownership marker" in b for b in report.blockers)
    assert (foreign_venv / "keep.txt").read_text() == "keep\n"
    assert retained.is_dir()
    assert journal.is_file()
    assert marker.read_text() == "foreign\n"


def test_iterate_staging_layout_git_index_and_initial_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The project path iterate hands to apply commits once with a clean index."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    run_dir = stage_dir / "run"
    project_dir = run_dir / "iterate-donor"

    def real_git_boundary(
        apply_project_dir: Path, *, lock_fd: int | None = None
    ) -> None:
        assert apply_project_dir == project_dir
        cli_generation._generate_with_existing_config(
            regeneration._read_donor_config(donor),
            apply_project_dir,
            apply_project_dir / "quickscale.yml",
            False,
        )
        cli_git_ops._init_git_with_config(apply_project_dir)
        raise SystemExit("stop after the real Git boundary")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", real_git_boundary)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(
        recipient_promotion._iterate_promotion_journal(recipient).read_text()
    )["token"]
    marker = run_dir / promotion_filesystem._STAGE_MARKER
    assert marker.read_text() == f"{token}\n"
    assert (project_dir / ".git" / "index").is_file()
    assert not (project_dir / promotion_filesystem._STAGE_MARKER).exists()

    status = subprocess.run(
        ["git", "-C", str(project_dir), "status", "--porcelain"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert status.stdout == ""
    staged = subprocess.run(
        ["git", "-C", str(project_dir), "diff", "--cached", "--name-only"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert staged.stdout == ""
    history = subprocess.run(
        ["git", "-C", str(project_dir), "log", "--format=%s"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert history.stdout.strip().splitlines() == ["Initial project structure"]
    tracked = subprocess.run(
        ["git", "-C", str(project_dir), "ls-tree", "-r", "--name-only", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    assert "quickscale.yml" in tracked
    assert "manage.py" in tracked
    assert promotion_filesystem._STAGE_MARKER not in tracked
    assert not any(name.startswith(".qs-") for name in tracked)


def test_iterate_second_interruption_inside_real_early_discard_deletion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A partial real run-directory deletion keeps the project, marker and prior recipient."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert json.loads(journal.read_text())["phase"] == "applying"
    (project_dir / "subdir").mkdir()
    (project_dir / "subdir" / "child.txt").write_text("child\n")
    original_rmtree = promotion_filesystem.shutil.rmtree

    def stop_inside_real_deletion(
        path: object, *args: object, **kwargs: object
    ) -> None:
        dir_fd = kwargs.get("dir_fd")
        if str(path) == project_dir.name and dir_fd is not None:
            descriptor = os.open(str(path), os.O_RDONLY | os.O_DIRECTORY, dir_fd=dir_fd)
            try:
                original_rmtree("subdir", dir_fd=descriptor)
            finally:
                os.close(descriptor)
            raise SystemExit("simulated second early-discard interruption")
        original_rmtree(path, *args, **kwargs)

    monkeypatch.setattr(
        promotion_filesystem.shutil, "rmtree", stop_inside_real_deletion
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    marker = _iterate_stage_dir(recipient) / "run" / promotion_filesystem._STAGE_MARKER
    assert marker.is_file()
    assert (project_dir / "quickscale.yml").is_file()
    assert not (project_dir / "subdir").exists()
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert (recipient / "prior.txt").is_file()
    assert journal.is_file()

    monkeypatch.setattr(promotion_filesystem.shutil, "rmtree", original_rmtree)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_cli_publishes_to_the_admitted_external_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retargeted report link publishes to the destination admitted before mutation."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    first_target = tmp_path / "reports-first"
    first_target.mkdir()
    second_target = tmp_path / "reports-second"
    second_target.mkdir()
    report_link = tmp_path / "reports"
    report_link.symlink_to(first_target)
    report_path = report_link / "report.json"
    _install_subprocess_stub(monkeypatch, template=template)
    original_apply = regeneration._run_iterate_apply

    def retarget_then_apply(project_dir: Path, *, lock_fd: int | None = None) -> None:
        report_link.unlink()
        report_link.symlink_to(second_target)
        original_apply(project_dir, lock_fd=lock_fd)

    monkeypatch.setattr(regeneration, "_run_iterate_apply", retarget_then_apply)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 0
    assert (first_target / "report.json").is_file()
    assert not (second_target / "report.json").exists()


def test_iterate_cli_refuses_a_changed_admitted_destination(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Publication refuses when the admitted path now resolves elsewhere."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    reports = tmp_path / "reports"
    reports.mkdir()
    replacement = tmp_path / "reports-replacement"
    replacement.mkdir()
    report_path = reports / "report.json"
    _install_subprocess_stub(monkeypatch, template=template)
    original_apply = regeneration._run_iterate_apply

    def replace_reports_then_apply(
        project_dir: Path, *, lock_fd: int | None = None
    ) -> None:
        shutil.rmtree(reports)
        reports.symlink_to(replacement)
        original_apply(project_dir, lock_fd=lock_fd)

    monkeypatch.setattr(regeneration, "_run_iterate_apply", replace_reports_then_apply)
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=stdout,
    )

    assert exit_code == 1
    payload = json.loads(stdout.getvalue().strip().split("\n\n", maxsplit=1)[1])
    assert any("changed after admission" in b for b in payload["blockers"])
    assert not (replacement / "report.json").exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_temporary_run_after_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A post-publication retry refuses the initialization-only temporary run first."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    user_recipient = tmp_path / "recipient"
    _write_previous_recipient(user_recipient)
    retained = _iterate_retained_dir(user_recipient)
    journal = recipient_promotion._iterate_promotion_journal(user_recipient)
    stage_dir = _iterate_stage_dir(user_recipient)
    run_dir = stage_dir / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def stop_at_published(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("phase") == "published":
            raise SystemExit("simulated termination after the commit")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", stop_at_published
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=user_recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "prepared"
    assert retained.is_dir()
    token = json.loads(journal.read_text())["token"]
    temporary_run = stage_dir / f".run-{token}"
    run_dir.rename(temporary_run)

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=user_recipient)
    )

    assert report.status == "blocked"
    assert any("unexpected content" in b for b in report.blockers)
    assert retained.is_dir()
    assert journal.is_file()
    assert temporary_run.is_dir()


def test_iterate_refuses_a_foreign_staged_marker_before_early_discard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A present mismatched staged marker is not deleted by initialization recovery."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_marker = regeneration._write_owner_marker

    def stop_after_published_marker(
        directory: Path, name: str, token: str, **kwargs: object
    ) -> None:
        original_marker(directory, name, token, **kwargs)
        if name == recipient_promotion._PUBLISHED_MARKER:
            raise SystemExit("simulated termination after the staged marker")

    monkeypatch.setattr(
        regeneration, "_write_owner_marker", stop_after_published_marker
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "applying"
    assert (project_dir / "quickscale.yml").is_file()
    marker = project_dir / recipient_promotion._PUBLISHED_MARKER
    marker.write_text("foreign\n")

    monkeypatch.setattr(regeneration, "_write_owner_marker", original_marker)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("different published ownership marker" in b for b in report.blockers)
    assert (project_dir / "quickscale.yml").is_file()
    assert marker.read_text() == "foreign\n"
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_cleanup_preserves_a_foreign_recipient_stage_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cleanup never unlinks a .qs-stage-owner inside the published recipient."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)

    def stop_before_finish(**kwargs: object) -> None:
        raise SystemExit("simulated termination before cleanup")

    monkeypatch.setattr(recipient_promotion, "_finish_promotion", stop_before_finish)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"
    foreign = recipient / promotion_filesystem._STAGE_MARKER
    foreign.mkdir()
    (foreign / "keep.txt").write_text("keep\n")
    foreign_venv = recipient / ".venv"
    foreign_venv.mkdir()
    (foreign_venv / "keep.txt").write_text("keep\n")
    report = _make_report(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient),
        phase="recovery",
    )

    promotion_recovery._recover_interrupted_promotion(report, recipient=recipient)

    assert (foreign / "keep.txt").read_text() == "keep\n"
    assert (foreign_venv / "keep.txt").read_text() == "keep\n"
    assert not retained.exists()
    assert not journal.exists()
    assert not run_dir.exists()


def test_validate_report_path_reserves_the_resolved_recipient(tmp_path: Path) -> None:
    """The canonical recipient path is reserved even through an aliased spelling."""
    real_parent = tmp_path / "real"
    site = real_parent / "site"
    site.mkdir(parents=True)
    alias_parent = tmp_path / "alias"
    alias_parent.symlink_to(real_parent)
    recipient = alias_parent / "site"
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=site / "report.json",
    )

    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(inputs)

    reserved_files, reserved_dirs = promotion_paths._reserved_promotion_paths(recipient)
    report = _make_report(inputs, phase="dry-run")
    with pytest.raises(ValueError, match="reserved directory"):
        write_report_file(
            report, site / "report.json", reserved_directories=reserved_dirs
        )
    assert not (site / "report.json").exists()
    assert reserved_files


def test_validate_report_path_normalizes_equivalent_roots(tmp_path: Path) -> None:
    """A double-slash root is the same destination publication resolves."""
    recipient = tmp_path / "site"
    recipient.mkdir()
    doubled = Path("//" + str(tmp_path).lstrip("/") + "/site/../report.json")
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=doubled,
    )

    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(inputs)

    link = tmp_path / "absolute-target"
    link.symlink_to("//" + str(tmp_path).lstrip("/") + "/site/../report.json")
    linked_inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=link,
    )
    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(linked_inputs)

    assert not (tmp_path / "report.json").exists()


def test_validate_report_path_checks_the_starting_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative destination from inside the recipient is refused before ascending."""
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    monkeypatch.chdir(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=tmp_path / "donor",
        recipient=recipient,
        report_path=Path("../report.json"),
    )

    with pytest.raises(ValueError, match="promotion directory"):
        promotion_paths._validate_report_path(inputs)

    assert not (tmp_path / "report.json").exists()


def test_iterate_cli_refuses_a_report_path_in_the_donor(tmp_path: Path) -> None:
    """A report destination cannot overwrite the read-only donor configuration."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    donor_config = donor / "quickscale.yml"
    original_bytes = donor_config.read_bytes()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(donor_config),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert donor_config.read_bytes() == original_bytes

    alias = tmp_path / "donor-alias.json"
    alias.symlink_to(donor_config)
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(alias),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert donor_config.read_bytes() == original_bytes

    hard_link = tmp_path / "donor-hard-link.json"
    os.link(donor_config, hard_link)
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(hard_link),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert donor_config.read_bytes() == original_bytes


def test_iterate_refuses_a_foreign_run_marker_before_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Restore validates the run ownership before moving the retained tree."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    run_marker = (
        _iterate_stage_dir(recipient) / "run" / promotion_filesystem._STAGE_MARKER
    )
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert retained.is_dir()
    assert journal.is_file()
    run_marker.write_text("foreign\n")

    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("different ownership marker" in b for b in report.blockers)
    assert not recipient.exists()
    assert retained.is_dir()
    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert journal.is_file()
    assert run_marker.read_text() == "foreign\n"


def test_iterate_cli_refuses_an_existing_directory_report_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An iterate report destination that is a directory fails before mutation."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    reports = tmp_path / "reports"
    reports.mkdir()
    _install_subprocess_stub(monkeypatch, template=template)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(reports),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not _iterate_retained_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_refuses_a_scratch_sibling_before_the_published_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stage shape is validated before the journal advances to published."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_apply = regeneration._run_iterate_apply

    def apply_with_scratch(project_dir: Path, *, lock_fd: int | None = None) -> None:
        original_apply(project_dir, lock_fd=lock_fd)
        (project_dir.parent / "unexpected.txt").write_text("keep\n")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", apply_with_scratch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("holds unexpected content" in b for b in report.blockers)
    assert json.loads(journal.read_text())["phase"] == "prepared"
    assert (run_dir / "unexpected.txt").read_text() == "keep\n"
    assert retained.is_dir()

    (run_dir / "unexpected.txt").unlink()
    monkeypatch.setattr(regeneration, "_run_iterate_apply", original_apply)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_report_survives_a_missing_recipient_parent(
    tmp_path: Path,
) -> None:
    """A missing parent stays a structured preflight blocker, not a lock exception."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "missing" / "recipient"
    report_path = tmp_path / "report.json"

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 1
    payload = json.loads(report_path.read_text())
    assert payload["status"] == "blocked"
    assert any(
        "RECIPIENT parent directory does not exist" in b for b in payload["blockers"]
    )
    assert not recipient.exists()


def test_iterate_refuses_an_unrelated_entry_before_the_project_exists(
    tmp_path: Path,
) -> None:
    """Initialization recovery validates every child of the marked run directory."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    run_dir = stage_dir / "run"
    run_dir.mkdir(parents=True)
    token = "token"
    recipient_promotion._write_owner_marker(
        run_dir, promotion_filesystem._STAGE_MARKER, token
    )
    unrelated = run_dir / "unrelated"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("keep\n")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=run_dir / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        creation_identity=promotion_filesystem._stable_identity(stage_dir),
        token=token,
        phase="initializing",
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unexpected content" in b for b in report.blockers)
    assert (unrelated / "keep.txt").read_text() == "keep\n"
    assert journal.is_file()
    assert not recipient.exists()


def test_iterate_cli_refuses_a_report_path_beneath_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A non-directory report ancestor fails admission before mutation."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    regular_file = tmp_path / "regular-file"
    regular_file.write_text("not a directory\n")
    _install_subprocess_stub(monkeypatch, template=template)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(regular_file / "report.json"),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert not _iterate_retained_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()
    assert regular_file.read_text() == "not a directory\n"


def test_iterate_cli_refuses_a_report_that_aliases_a_linked_donor_config(
    tmp_path: Path,
) -> None:
    """A donor input symlinked outside the donor is still a protected destination."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    external_config = tmp_path / "external-config.yml"
    donor_config = donor / "quickscale.yml"
    donor_config.rename(external_config)
    donor_config.symlink_to(external_config)
    recipient = tmp_path / "recipient"
    original_bytes = external_config.read_bytes()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(external_config),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert external_config.read_bytes() == original_bytes
    assert donor_config.is_symlink()

    external_pyproject = tmp_path / "external-pyproject.toml"
    donor_pyproject = donor / "pyproject.toml"
    donor_pyproject.rename(external_pyproject)
    donor_pyproject.symlink_to(external_pyproject)
    pyproject_bytes = external_pyproject.read_bytes()
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(external_pyproject),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert external_pyproject.read_bytes() == pyproject_bytes

    dangling_target = tmp_path / "missing-external.yml"
    (donor / "dangling.yml").symlink_to(dangling_target)
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(dangling_target),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert not dangling_target.exists()


def test_iterate_cli_overlapping_publications_leave_one_complete_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two successful CLI invocations publish one complete report, not a prefix mix."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipients = [tmp_path / "recipient-a", tmp_path / "recipient-b"]
    for recipient in recipients:
        _write_previous_recipient(recipient)
    report_path = tmp_path / "report.json"
    _install_subprocess_stub(monkeypatch, template=template)
    barrier = threading.Barrier(2)
    rendered: list[bytes] = []
    original_write = website_migration_cli.write_report_file

    def synchronized_write(report: object, path: Path, **kwargs: object) -> Path:
        barrier.wait()
        written = original_write(report, path, **kwargs)  # type: ignore[arg-type]
        rendered.append(
            (report_rendering.render_report_json(report) + "\n").encode()  # type: ignore[arg-type]
        )
        return written

    monkeypatch.setattr(website_migration_cli, "write_report_file", synchronized_write)
    exit_codes: list[int] = []
    errors: list[BaseException] = []

    def invoke(recipient: Path) -> None:
        try:
            exit_codes.append(
                run_website_migration_cli(
                    [
                        "iterate",
                        "--donor",
                        str(donor),
                        "--recipient",
                        str(recipient),
                        "--report-path",
                        str(report_path),
                    ],
                    stdout=io.StringIO(),
                )
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    threads = [
        threading.Thread(target=invoke, args=(recipient,)) for recipient in recipients
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert sorted(exit_codes) == [0, 0]
    assert len(rendered) == 2
    assert report_path.read_bytes() in rendered


def test_write_report_file_supports_the_filesystem_name_limit(
    tmp_path: Path,
) -> None:
    """A destination at NAME_MAX publishes without a longer temporary name."""
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")
    report_path = tmp_path / ("r" * 255)

    written = write_report_file(report, report_path)

    assert written == report_path.resolve()
    assert json.loads(report_path.read_text())["mode"] == "iterate"


def test_iterate_refuses_a_report_that_aliases_a_copied_donor_input(
    tmp_path: Path,
) -> None:
    """A symlink inside a recursively copied component tree is still protected."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    component_dist = donor / "frontend" / "src" / "components" / "custom" / "dist"
    component_dist.mkdir(parents=True)
    payload = tmp_path / "component-payload.txt"
    payload.write_text("payload\n")
    (component_dist / "payload.txt").symlink_to(payload)
    original_bytes = payload.read_bytes()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(payload),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert payload.read_bytes() == original_bytes

    node_modules = donor / "frontend" / "src" / "components" / "custom" / "node_modules"
    node_modules.mkdir()
    node_payload = tmp_path / "node-payload.txt"
    node_payload.write_text("node payload\n")
    (node_modules / "payload.txt").symlink_to(node_payload)
    node_bytes = node_payload.read_bytes()
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(node_payload),
        ],
        stdout=io.StringIO(),
    )
    assert exit_code == 2
    assert node_payload.read_bytes() == node_bytes


def test_run_iterate_apply_passes_the_token_scratch_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The child receives the scratch root only through its own environment."""
    captured: list[dict[str, str]] = []

    def fake_run(argv: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        environment = kwargs.get("env")
        assert isinstance(environment, dict)
        captured.append(environment)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    scratch_root = tmp_path / ".scratch-token"
    token = regeneration._APPLY_SCRATCH_ROOT.set(scratch_root)
    try:
        regeneration._run_iterate_apply(tmp_path)
    finally:
        regeneration._APPLY_SCRATCH_ROOT.reset(token)

    assert captured[0]["TMPDIR"] == str(scratch_root)


def test_iterate_recovers_an_interrupted_apply_scratch_at_the_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The iterate handoff owns the scratch root and retry recovers it."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_apply = regeneration._run_iterate_apply
    observed: list[Path | None] = []

    def inspect_handoff(project_dir: Path, *, lock_fd: int | None = None) -> None:
        scratch_root = regeneration._APPLY_SCRATCH_ROOT.get()
        observed.append(scratch_root)
        assert scratch_root is not None
        (scratch_root / "partial").mkdir()
        raise SystemExit("simulated apply scratch interruption")

    monkeypatch.setattr(regeneration, "_run_iterate_apply", inspect_handoff)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    assert observed == [run_dir / f".scratch-{token}"]
    assert (run_dir / f".scratch-{token}" / "partial").is_dir()
    assert journal.is_file()

    monkeypatch.setattr(regeneration, "_run_iterate_apply", original_apply)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not journal.exists()
    assert not (run_dir / f".scratch-{token}").exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_an_empty_run_replacement_before_retained_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Post-publication cleanup preserves the retained copy on an empty-run replacement."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_marker = recipient_promotion._remove_owner_marker

    def remove_then_stop(directory: Path, name: str) -> None:
        original_remove_marker(directory, name)
        raise SystemExit("simulated marker-removal interruption")

    monkeypatch.setattr(recipient_promotion, "_remove_owner_marker", remove_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"
    assert run_dir.is_dir()
    assert not any(run_dir.iterdir())
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    moved = tmp_path / "moved-empty-run"
    shutil.move(str(run_dir), str(moved))
    run_dir.mkdir()
    monkeypatch.setattr(
        recipient_promotion, "_remove_owner_marker", original_remove_marker
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "empty staged run directory" in b or "no longer matches the identity" in b
        for b in report.blockers
    ), report.blockers
    assert retained.is_dir()
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert journal.is_file()


def test_iterate_refuses_a_donor_link_that_traverses_the_recipient(
    tmp_path: Path,
) -> None:
    """An intermediate promotion-owned hop in a donor link chain is refused."""
    donor = _write_donor(tmp_path)
    config_text = (donor / "quickscale.yml").read_text()
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text(config_text)
    external = tmp_path / "external-config.yml"
    external.write_text(config_text)
    bridge = recipient / "bridge"
    bridge.symlink_to(external)
    donor_config = donor / "quickscale.yml"
    donor_config.unlink()
    donor_config.symlink_to(bridge)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "DONOR quickscale.yml must not traverse the RECIPIENT" in b
        for b in report.blockers
    ), report.blockers
    assert external.read_text() == config_text
    assert bridge.is_symlink()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_refuses_an_empty_run_directory_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty run directory is accepted only at its recorded identity."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = _interrupt_project_rename_hard(monkeypatch, project_dir)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not recipient.exists()
    assert journal.is_file()
    original_remove_marker = promotion_staging._remove_owner_marker

    def remove_then_stop(directory: Path, name: str) -> None:
        original_remove_marker(directory, name)
        raise SystemExit("simulated marker-removal interruption")

    monkeypatch.setattr(promotion_staging, "_remove_owner_marker", remove_then_stop)
    monkeypatch.setattr(recipient_promotion, "_rename_path", original_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert run_dir.is_dir()
    assert not any(run_dir.iterdir())
    moved = tmp_path / "moved-empty-run"
    shutil.move(str(run_dir), str(moved))
    run_dir.mkdir()
    monkeypatch.setattr(
        promotion_staging, "_remove_owner_marker", original_remove_marker
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "empty staged run directory" in b or "no longer matches the identity" in b
        for b in report.blockers
    ), report.blockers
    assert recipient.is_dir()
    assert journal.is_file()
    assert run_dir.is_dir()


def test_iterate_refuses_a_donor_input_inside_the_recipient(tmp_path: Path) -> None:
    """A donor input symlinked into a promotion-owned tree is refused before any move."""
    donor = _write_donor(tmp_path)
    config_text = (donor / "quickscale.yml").read_text()
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text(config_text)
    donor_config = donor / "quickscale.yml"
    donor_config.unlink()
    donor_config.symlink_to(recipient / "quickscale.yml")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "DONOR quickscale.yml must not resolve inside the RECIPIENT" in b
        or "DONOR quickscale.yml must not traverse the RECIPIENT" in b
        for b in report.blockers
    ), report.blockers
    assert (recipient / "quickscale.yml").read_text() == config_text
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_recovers_after_marker_removal_without_a_journaled_run_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery records the run identity before it removes the last marker."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("run_identity") is not None:
            raise SystemExit("simulated termination before the run identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(regeneration, "_write_promotion_journal", stop_before_identity)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["run_identity"] is None
    assert run_dir.is_dir()
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    original_remove_tree = promotion_recovery._remove_owned_tree

    def stop_after_marker(*args: object, **kwargs: object) -> None:
        directory = args[0]
        marker_name = kwargs["marker_name"]
        for child in list(directory.iterdir()):
            if child.name == marker_name:
                continue
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        recipient_promotion._remove_owner_marker(directory, marker_name)
        raise SystemExit("simulated interruption after marker removal")

    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", stop_after_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["run_identity"] is not None
    assert run_dir.is_dir()
    assert not any(run_dir.iterdir())

    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", original_remove_tree)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_donor_scan_follows_a_directory_link_to_a_nested_file_link(
    tmp_path: Path,
) -> None:
    """A file link reached through a copied directory link is still protected."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    external_dir = tmp_path / "external-shared"
    external_dir.mkdir()
    payload = tmp_path / "nested-payload.txt"
    payload.write_text("nested\n")
    (external_dir / "payload.txt").symlink_to(payload)
    node_modules = donor / "frontend" / "src" / "components" / "custom" / "node_modules"
    node_modules.mkdir(parents=True)
    (node_modules / "shared").symlink_to(external_dir)
    original_bytes = payload.read_bytes()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(payload),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert payload.read_bytes() == original_bytes


def test_iterate_recovers_an_interruption_inside_real_generation_scratch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The staged generation helper honors the token scratch root on retry.

    The shipped apply dispatch is stubbed here; the CLI apply suite owns the
    real child-process seam, so this control exercises the generation helper's
    scratch handoff rather than the full argv dispatch.
    """
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    original_mkdtemp = tempfile.mkdtemp
    allocated: list[Path] = []

    def fake_run(argv: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        command = tuple(argv)  # type: ignore[arg-type]
        if command[:2] == ("quickscale", "apply"):
            child_environment = kwargs.get("env")
            assert isinstance(child_environment, dict)
            scratch_root = child_environment.get("TMPDIR")
            assert scratch_root is not None
            previous_tmpdir = os.environ.get("TMPDIR")
            previous_tempdir = tempfile.tempdir
            os.environ["TMPDIR"] = scratch_root
            tempfile.tempdir = None

            def stop_mkdtemp(*args: object, **kwargs: object) -> str:
                allocated.append(Path(original_mkdtemp(*args, **kwargs)))
                raise SystemExit("simulated real generation scratch interruption")

            monkeypatch.setattr(tempfile, "mkdtemp", stop_mkdtemp)
            try:
                project_dir = Path(str(kwargs["cwd"]))
                cli_generation._generate_with_existing_config(
                    regeneration._read_donor_config(donor),
                    project_dir,
                    project_dir / "quickscale.yml",
                    False,
                )
            finally:
                monkeypatch.setattr(tempfile, "mkdtemp", original_mkdtemp)
                tempfile.tempdir = previous_tempdir
                if previous_tmpdir is None:
                    os.environ.pop("TMPDIR", None)
                else:
                    os.environ["TMPDIR"] = previous_tmpdir
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    assert scratch_root.is_dir()
    assert allocated
    assert allocated[0].parent == scratch_root
    assert any(scratch_root.iterdir())
    assert json.loads(journal.read_text())["phase"] == "applying"

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not scratch_root.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_apply_scratch_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A nonempty replacement at the token scratch name is not deleted."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    assert scratch_root.is_dir()
    moved = tmp_path / "moved-scratch"
    shutil.move(str(scratch_root), str(moved))
    scratch_root.mkdir()
    (scratch_root / "keep.txt").write_text("keep\n")

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "ownership marker" in b or "no longer matches the identity" in b
        for b in retry.blockers
    ), retry.blockers
    assert (scratch_root / "keep.txt").read_text() == "keep\n"
    assert journal.is_file()


def test_iterate_refuses_a_donor_link_through_a_parent_component(
    tmp_path: Path,
) -> None:
    """A raw ``recipient/..`` hop is refused before lexical normalization."""
    donor = _write_donor(tmp_path)
    config_text = (donor / "quickscale.yml").read_text()
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text(config_text)
    external = tmp_path / "external-config.yml"
    external.write_text(config_text)
    donor_config = donor / "quickscale.yml"
    donor_config.unlink()
    donor_config.symlink_to(recipient / ".." / "external-config.yml")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("DONOR quickscale.yml must not" in b for b in report.blockers), (
        report.blockers
    )
    assert external.read_text() == config_text


def test_empty_outer_stage_replacement_is_refused_with_its_recorded_identity(
    tmp_path: Path,
) -> None:
    """The outer staging directory identity is checked when it is empty."""
    recipient = tmp_path / "recipient"
    outer = _iterate_stage_dir(recipient)
    outer.mkdir()
    identity = recipient_promotion._stable_identity(outer)
    assert identity is not None
    moved = tmp_path / "moved-outer"
    shutil.move(str(outer), str(moved))
    outer.mkdir()
    journal_path = recipient_promotion._iterate_promotion_journal(recipient)

    with pytest.raises(ValueError, match="no longer matches the identity"):
        promotion_validation._validate_stage_cleanup_boundary(
            outer / "run",
            "token",
            journal_path,
            allow_staged_entries=False,
            expected_stage_identity=identity,
        )


def test_iterate_refuses_an_empty_outer_replacement_before_retained_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replaced empty outer stage is refused before retained cleanup."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    outer = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)

    def stop_before_retained_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        raise SystemExit("simulated interruption before retained cleanup")

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", stop_before_retained_cleanup
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"
    assert not outer.exists()
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    original_stage_identity = tuple(json.loads(journal.read_text())["stage_identity"])
    fillers: list[Path] = []
    while True:
        filler = tmp_path / f"filler-{len(fillers)}"
        filler.mkdir()
        fillers.append(filler)
        outer.mkdir()
        if recipient_promotion._stable_identity(outer) != original_stage_identity:
            break
        outer.rmdir()
    monkeypatch.setattr(
        recipient_promotion,
        "_remove_retained_copy",
        lambda retained_dir, token, expected_identity: None,
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no longer matches the identity" in b for b in report.blockers)
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert (retained / recipient_promotion._RETAINED_MARKER).is_file()
    assert journal.is_file()


def test_iterate_recovers_after_stage_creation_before_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interruption before the stage identity is journaled still recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_stage_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("stage_identity") is not None:
            raise SystemExit("simulated termination before the stage identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_stage_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["stage_identity"] is None
    assert _iterate_stage_dir(recipient).is_dir()
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_recovers_an_interrupted_scratch_marker_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interrupted marker rename after the identity is recorded recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_scratch_marker(source: Path, destination: Path) -> None:
        if (
            destination.name == promotion_filesystem._STAGE_MARKER
            and destination.parent.name.startswith(".scratch-")
        ):
            raise SystemExit("simulated scratch-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_scratch_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    assert json.loads(journal.read_text())["scratch_identity"] is not None
    assert any(entry.name.endswith(".tmp") for entry in scratch_root.iterdir())
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not scratch_root.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_donor_link_through_a_directory_link(
    tmp_path: Path,
) -> None:
    """A directory link target that walks the recipient is refused."""
    donor = _write_donor(tmp_path)
    config_text = (donor / "quickscale.yml").read_text()
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text(config_text)
    external = tmp_path / "external-config.yml"
    external.write_text(config_text)
    via = donor / "via"
    via.symlink_to(recipient / "..")
    donor_config = donor / "quickscale.yml"
    donor_config.unlink()
    donor_config.symlink_to(via / "external-config.yml")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "blocked"
    assert any("DONOR quickscale.yml must not" in b for b in report.blockers), (
        report.blockers
    )
    assert external.read_text() == config_text


def _install_repeated_donor_link_chain(
    donor: Path, recipient: Path, external: Path
) -> None:
    """Route the donor config through a reused directory link into the recipient."""
    config_path = donor / "quickscale.yml"
    external.write_text(config_path.read_text())
    sub = donor / "sub"
    sub.mkdir()
    (sub / "first.yml").symlink_to(Path("..") / "alias" / "via" / "external-config.yml")
    (sub / "via").symlink_to(recipient / "..")
    (donor / "alias").symlink_to(Path("sub"))
    config_path.unlink()
    config_path.symlink_to(Path("alias") / "first.yml")


def test_iterate_refuses_a_repeated_donor_link_traversal_before_artifacts(
    tmp_path: Path,
) -> None:
    """A reused directory link cannot hide a recipient traversal."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    external = tmp_path / "external-config.yml"
    _install_repeated_donor_link_chain(donor, recipient, external)
    config_text = external.read_text()

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "DONOR quickscale.yml must not traverse the RECIPIENT" in b
        for b in report.blockers
    ), report.blockers
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()
    assert not _iterate_stage_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_lock(recipient).exists()
    assert external.read_text() == config_text


def test_iterate_refuses_a_repeated_donor_link_chain_on_interrupted_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reused directory link cannot hide a traversal on an interrupted retry."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    interrupted = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert interrupted.status == "blocked"
    assert json.loads(journal.read_text())["phase"] == "applying"
    staged_config = (project_dir / "quickscale.yml").read_text()
    external = tmp_path / "external-config.yml"
    _install_repeated_donor_link_chain(donor, recipient, external)
    config_text = external.read_text()

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any(
        "DONOR quickscale.yml must not traverse the RECIPIENT" in b
        for b in retry.blockers
    ), retry.blockers
    assert json.loads(journal.read_text())["phase"] == "applying"
    assert (project_dir / "quickscale.yml").read_text() == staged_config
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert (recipient / "prior.txt").read_text() == "prior\n"
    assert external.read_text() == config_text


def test_iterate_refuses_a_symlink_recipient_without_creating_a_lock(
    tmp_path: Path,
) -> None:
    """An invalid recipient spelling is refused before the admission lock exists."""
    donor = _write_donor(tmp_path)
    target = tmp_path / "target"
    _write_previous_recipient(target)
    recipient = tmp_path / "recipient"
    recipient.symlink_to(target)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("RECIPIENT must not be a symbolic link" in b for b in report.blockers), (
        report.blockers
    )
    assert not (tmp_path / ".target.promotion.lock").exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


def test_iterate_reports_an_unusable_lock_path_structured(tmp_path: Path) -> None:
    """A lock that cannot be opened becomes a structured blocker, not a usage exit."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    recipient_promotion._iterate_promotion_lock(recipient).mkdir()

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.phase == "admission"
    assert any("Could not open the promotion lock" in b for b in report.blockers), (
        report.blockers
    )


def test_iterate_recovers_an_empty_scratch_creation_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interruption between scratch mkdir and marker write still recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    for entry in list(scratch_root.iterdir()):
        entry.unlink()

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not scratch_root.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_foreign_scratch_marker_temporary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker-shaped temporary with foreign bytes is preserved with the journal."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    moved = tmp_path / "moved-scratch"
    shutil.move(str(scratch_root), str(moved))
    scratch_root.mkdir()
    temporary = scratch_root / f".{promotion_filesystem._STAGE_MARKER}.foreign.tmp"
    temporary.write_text("not-a-token\n")

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any("no longer matches the identity" in b for b in retry.blockers), (
        retry.blockers
    )
    assert temporary.read_text() == "not-a-token\n"
    assert journal.is_file()


def test_iterate_refuses_an_empty_stage_creation_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty replacement in the stage-creation window cannot be removed."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    outer = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_stage_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("stage_identity") is not None:
            raise SystemExit("simulated termination before the stage identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_stage_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["stage_identity"] is None
    assert outer.is_dir()
    moved = tmp_path / "moved-stage"
    shutil.move(str(outer), str(moved))
    outer.mkdir()
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no identity is recorded" in b for b in report.blockers), report.blockers
    assert journal.is_file()
    assert outer.is_dir()


def test_iterate_refuses_a_reused_run_under_a_replaced_outer_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replaced outer stage is refused before the retained copy is removed."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    outer = _iterate_stage_dir(recipient)
    run_dir = outer / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def stop_before_published(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("phase") == "published":
            raise SystemExit("simulated termination before the published phase")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        recipient_promotion, "_write_promotion_journal", stop_before_published
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert outer.is_dir()
    moved = tmp_path / "moved-outer"
    shutil.move(str(outer), str(moved))
    outer.mkdir()
    shutil.move(str(moved / "run"), str(run_dir))
    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", original_write)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no longer matches the identity" in b for b in report.blockers), (
        report.blockers
    )
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()


def test_report_writer_refuses_a_named_pipe_destination(tmp_path: Path) -> None:
    """A special file is not replaced by a regular report."""
    inputs = WebsiteMigrationInput(
        mode="fresh-first", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")
    fifo = tmp_path / "report.pipe"
    os.mkfifo(fifo)

    with pytest.raises(ValueError, match="non-regular"):
        write_report_file(report, fifo)

    assert fifo.exists()
    assert not fifo.is_file()
    assert report.written_report_path is None


def test_write_report_file_leaves_no_written_path_after_a_failed_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refused publication does not advertise a report path."""
    inputs = WebsiteMigrationInput(
        mode="fresh-first", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")

    def fail_publication(*args: object, **kwargs: object) -> None:
        raise ValueError("simulated publication failure")

    monkeypatch.setattr(
        report_rendering, "_publish_report_atomically", fail_publication
    )
    with pytest.raises(ValueError, match="simulated publication failure"):
        write_report_file(report, tmp_path / "report.json")

    assert report.written_report_path is None


def test_fresh_first_overlap_keeps_its_structured_report_and_exit_code(
    tmp_path: Path,
) -> None:
    """A project preflight overlap stays a structured blocked report, not a usage exit."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = donor / "nested-recipient"
    _write_previous_recipient(recipient)
    report_path = tmp_path / "external-report.json"

    exit_code = run_website_migration_cli(
        [
            "fresh-first",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 1
    assert report_path.is_file()
    payload = json.loads(report_path.read_text())
    assert payload["status"] == "blocked"
    assert any("non-overlapping directories" in b for b in payload["blockers"])
    assert not (donor / ".nested-recipient.promotion.lock").exists()


def test_iterate_refuses_a_marker_temporary_with_normalized_foreign_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CRLF bytes are not an interrupted prefix of the marker the tool writes."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    moved = tmp_path / "moved-scratch"
    shutil.move(str(scratch_root), str(moved))
    scratch_root.mkdir()
    temporary = scratch_root / f".{promotion_filesystem._STAGE_MARKER}.foreign.tmp"
    temporary.write_bytes(token.encode() + b"\r\n")

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any("no longer matches the identity" in b for b in retry.blockers), (
        retry.blockers
    )
    assert temporary.read_bytes() == token.encode() + b"\r\n"
    assert journal.is_file()


def test_iterate_recovers_a_second_interruption_during_initialization_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Recovery records the outer identity before deleting the run."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    outer = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_stage_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("stage_identity") is not None:
            raise SystemExit("simulated termination before the stage identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_stage_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["stage_identity"] is None
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    original_remove_tree = promotion_recovery._remove_owned_tree

    def stop_after_run_removal(*args: object, **kwargs: object) -> None:
        original_remove_tree(*args, **kwargs)
        raise SystemExit("simulated termination after the run removal")

    monkeypatch.setattr(
        promotion_recovery, "_remove_owned_tree", stop_after_run_removal
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not (outer / "run").exists()
    assert outer.is_dir()
    assert json.loads(journal.read_text())["stage_identity"] is not None
    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", original_remove_tree)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not outer.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_empty_stage_after_the_identity_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded outer identity distinguishes a replacement empty stage."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    outer = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_stage_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("stage_identity") is not None:
            raise SystemExit("simulated termination before the stage identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_stage_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    original_remove_tree = promotion_recovery._remove_owned_tree

    def stop_after_run_removal(*args: object, **kwargs: object) -> None:
        original_remove_tree(*args, **kwargs)
        raise SystemExit("simulated termination after the run removal")

    monkeypatch.setattr(
        promotion_recovery, "_remove_owned_tree", stop_after_run_removal
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["stage_identity"] is not None
    moved = tmp_path / "moved-outer"
    shutil.move(str(outer), str(moved))
    outer.mkdir()
    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", original_remove_tree)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no longer matches the identity" in b for b in report.blockers), (
        report.blockers
    )
    assert journal.is_file()
    assert outer.is_dir()


def test_iterate_reports_a_lock_acquisition_failure_structured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A flock failure becomes a structured admission blocker."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)

    def fail_flock(descriptor: int, operation: int) -> None:
        raise OSError(37, "No locks available")

    monkeypatch.setattr(recipient_promotion, "_flock", fail_flock)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.phase == "admission"
    assert any("Could not acquire the promotion lock" in b for b in report.blockers), (
        report.blockers
    )


def test_write_report_file_leaves_no_written_path_when_serialization_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interruption during serialization does not advertise a destination."""
    inputs = WebsiteMigrationInput(
        mode="fresh-first", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")

    def fail_render(instance: object) -> str:
        raise KeyboardInterrupt("simulated serialization interruption")

    monkeypatch.setattr(report_rendering, "render_report_json", fail_render)
    with pytest.raises(KeyboardInterrupt, match="serialization interruption"):
        write_report_file(report, tmp_path / "report.json")

    assert report.written_report_path is None


def test_iterate_prelock_paths_ignore_live_journal_state(tmp_path: Path) -> None:
    """A concurrent transition waits on the lock; mutable state is not pre-blocked."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stage = _iterate_stage_dir(recipient)
    stage.mkdir()
    (stage / "run").mkdir()
    (stage / "run" / "partial.txt").write_text("transition\n")
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    report = run_website_migration(inputs)

    assert report.status == "blocked"
    assert any("unowned staging directory" in b for b in report.blockers), (
        report.blockers
    )


def test_iterate_reserves_the_stage_creation_directory_for_reports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report may not overwrite the token-named staging creation directory."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(creation_dir.glob(".run-*"))
    assert len(temporary_runs) == 1
    marker_temporaries = [
        entry
        for entry in temporary_runs[0].iterdir()
        if entry.name.startswith(f".{promotion_filesystem._STAGE_MARKER}.")
    ]
    assert len(marker_temporaries) == 1
    reserved_report = temporary_runs[0] / promotion_filesystem._STAGE_MARKER

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(reserved_report),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not reserved_report.exists()
    assert marker_temporaries[0].is_file()
    assert journal.is_file()


def test_iterate_refuses_a_creation_sibling_after_the_stage_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A creation sibling is impossible once the stage identity is recorded."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove_copy = recipient_promotion._remove_retained_copy

    def stop_before_retained_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        raise SystemExit("simulated interruption before retained cleanup")

    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", stop_before_retained_cleanup
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["phase"] == "published"
    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    creation_dir.mkdir()
    monkeypatch.setattr(
        recipient_promotion, "_remove_retained_copy", original_remove_copy
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "exists after the identity was recorded" in b for b in report.blockers
    ), report.blockers
    assert (retained / "quickscale.yml").read_text() == "previous recipient\n"
    assert journal.is_file()


def test_iterate_accepts_a_donor_link_through_a_dot_alias(tmp_path: Path) -> None:
    """A POSIX `.` symlink target resolves inside the donor without a refusal."""
    donor = _write_donor(tmp_path)
    config_text = (donor / "quickscale.yml").read_text()
    (donor / "real.yml").write_text(config_text)
    (donor / "alias").symlink_to(".")
    donor_config = donor / "quickscale.yml"
    donor_config.unlink()
    donor_config.symlink_to(Path("alias") / "real.yml")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text(config_text)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert not any("empty target" in b for b in report.blockers), report.blockers


def test_iterate_refuses_a_replaced_scratch_root_with_a_copied_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A replaced scratch root is refused even when it copies the marker."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    moved = tmp_path / "moved-scratch"
    shutil.move(str(scratch_root), str(moved))
    scratch_root.mkdir()
    (scratch_root / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (scratch_root / "foreign.txt").write_text("foreign\n")

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any("no longer matches the identity" in b for b in retry.blockers), (
        retry.blockers
    )
    assert (scratch_root / "foreign.txt").read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_refuses_a_donor_traversal_through_the_stage_creation_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A donor input may not traverse the token-named staging creation path."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_root = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(creation_root.glob(".run-*"))
    assert len(temporary_runs) == 1
    external = tmp_path / "external-pyproject.toml"
    external.write_text('[tool.poetry]\nname = "external"\n')
    donor_pyproject = donor / "pyproject.toml"
    donor_pyproject.unlink()
    donor_pyproject.symlink_to(
        temporary_runs[0] / ".." / ".." / "external-pyproject.toml"
    )
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "staging creation" in b and "must not traverse" in b for b in report.blockers
    ), report.blockers
    assert creation_root.is_dir()
    assert journal.is_file()
    assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_iterate_recovers_a_stage_creation_directory_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interruption after the creation directory rename still recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = regeneration._rename_path

    def stop_before_stage_rename(source: Path, destination: Path) -> None:
        if destination == stage_dir:
            raise SystemExit("simulated termination before the stage rename")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    assert (creation_dir / "run").is_dir()
    monkeypatch.setattr(regeneration, "_rename_path", original_rename)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not creation_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_an_empty_stage_creation_directory_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty replacement at the creation directory is refused."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = regeneration._rename_path

    def stop_before_stage_rename(source: Path, destination: Path) -> None:
        if destination == stage_dir:
            raise SystemExit("simulated termination before the stage rename")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    moved = tmp_path / "moved-creation"
    shutil.move(str(creation_dir), str(moved))
    creation_dir.mkdir()
    monkeypatch.setattr(regeneration, "_rename_path", original_rename)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "no longer matches the identity" in b or "it is empty and no identity" in b
        for b in report.blockers
    ), report.blockers
    assert journal.is_file()
    assert creation_dir.is_dir()


def test_iterate_refuses_a_non_directory_stage_without_a_lock(
    tmp_path: Path,
) -> None:
    """A never-legitimate stage type is refused before the admission lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    _iterate_stage_dir(recipient).write_text("not a directory\n")

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unusable staging path" in b for b in report.blockers), report.blockers
    assert not recipient_promotion._iterate_promotion_lock(recipient).exists()


def test_fresh_first_refuses_a_relative_recipient_without_a_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative recipient spelling is refused before the admission lock."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    monkeypatch.chdir(tmp_path)
    relative = Path("relative-recipient")

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=relative)
    )

    assert report.status == "blocked"
    assert any("must be an absolute path" in b for b in report.blockers), (
        report.blockers
    )
    assert not (tmp_path / ".relative-recipient.promotion.lock").exists()


def test_iterate_reports_an_unexpected_journal_symlink_structured(
    tmp_path: Path,
) -> None:
    """A journal symlink is a structured blocker, not a usage exit."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    external = tmp_path / "external-journal.json"
    external.write_text("{}\n")
    recipient_promotion._iterate_promotion_journal(recipient).symlink_to(external)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "unusable promotion journal path" in b
        or "unexpected promotion journal path" in b
        for b in report.blockers
    ), report.blockers
    assert not recipient_promotion._iterate_promotion_lock(recipient).exists()
    assert external.read_text() == "{}\n"


def test_iterate_reserves_creation_paths_for_an_equivalent_recipient_spelling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report is refused across equivalent recipient spellings."""
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real)
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient_alias = alias / "recipient"
    recipient_real = real / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient_alias)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(
                mode="iterate", donor=donor, recipient=recipient_alias
            )
        )

    token = json.loads(journal.read_text())["token"]
    stage_dir = _iterate_stage_dir(recipient_real)
    creation_root = real / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(creation_root.glob(".run-*"))
    assert len(temporary_runs) == 1
    reserved_report = temporary_runs[0] / promotion_filesystem._STAGE_MARKER
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient_real),
            "--dry-run",
            "--report-path",
            str(reserved_report),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not reserved_report.exists()
    assert temporary_runs[0].is_dir()


def test_iterate_records_the_committed_recipient_when_cleanup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The committed replacement is reported even when retained cleanup blocks."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)

    def fail_cleanup(
        retained_dir: Path, token: str, expected_identity: tuple[int, int]
    ) -> None:
        raise OSError("simulated retained cleanup failure")

    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", fail_cleanup)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("retained prior recipient" in b for b in report.blockers), (
        report.blockers
    )
    assert any("quickscale.yml" in c for c in report.changed_files), (
        report.changed_files
    )
    assert (recipient / "quickscale.yml").is_file()
    assert retained.is_dir()
    assert journal.is_file()


def test_iterate_refuses_an_empty_unjournaled_stage(tmp_path: Path) -> None:
    """Plan and execution refuse an unjournaled empty stage before writing a journal."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    stage_dir.mkdir()

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("unowned staging directory" in b for b in report.blockers), (
        report.blockers
    )
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()
    assert stage_dir.is_dir()


def test_report_admission_io_error_keeps_a_structured_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An I/O failure while walking the report path keeps the structured report."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    report_dir = tmp_path / "report-dir"
    report_dir.mkdir()
    report_link = tmp_path / "report-link"
    report_link.symlink_to(report_dir, target_is_directory=True)
    original_readlink = os.readlink

    def fail_readlink(path: object) -> str:
        if Path(path).name == "report-link":
            raise OSError(5, "Input/output error")
        return original_readlink(path)

    monkeypatch.setattr(os, "readlink", fail_readlink)
    stdout = io.StringIO()
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_link / "report.json"),
        ],
        stdout=stdout,
    )

    assert exit_code == 1
    _summary, json_payload = stdout.getvalue().strip().split("\n\n", maxsplit=1)
    parsed = json.loads(json_payload)
    assert parsed["status"] == "blocked"
    assert any(
        "Could not verify the report destination" in b for b in parsed["blockers"]
    )
    assert not (report_dir / "report.json").exists()


def test_iterate_recovers_a_pre_identity_scratch_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty scratch root interrupted before its identity recovers."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_scratch_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("scratch_identity") is not None:
            raise SystemExit("simulated termination before the scratch identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_scratch_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    assert not any(scratch_root.iterdir())
    assert json.loads(journal.read_text())["scratch_identity"] is None
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    _install_subprocess_stub(monkeypatch, template=template)
    blocked = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert blocked.status == "blocked"
    assert any(
        "it is empty and no identity is recorded" in b for b in blocked.blockers
    ), blocked.blockers
    assert scratch_root.is_dir()
    assert journal.is_file()
    scratch_root.rmdir()
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not scratch_root.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_pre_identity_scratch_replacement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker plus foreign bytes is not a legitimate pre-identity scratch."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_scratch_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("scratch_identity") is not None:
            raise SystemExit("simulated termination before the scratch identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_scratch_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    moved = tmp_path / "moved-scratch"
    shutil.move(str(scratch_root), str(moved))
    scratch_root.mkdir()
    (scratch_root / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (scratch_root / "foreign.txt").write_text("foreign\n")
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("without a recorded identity" in b for b in report.blockers), (
        report.blockers
    )
    assert (scratch_root / "foreign.txt").read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_refuses_a_replaced_scratch_marker_after_the_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A different marker on the recorded scratch inode is still refused."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    (scratch_root / promotion_filesystem._STAGE_MARKER).write_text("foreign\n")

    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert any("does not carry the ownership marker" in b for b in retry.blockers), (
        retry.blockers
    )
    assert (
        scratch_root / promotion_filesystem._STAGE_MARKER
    ).read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_recovers_a_second_interruption_during_creation_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Creation recovery records the sibling identity before deleting its run."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = regeneration._rename_path

    def stop_before_stage_rename(source: Path, destination: Path) -> None:
        if destination == stage_dir:
            raise SystemExit("simulated termination before the stage rename")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    assert (creation_dir / "run").is_dir()
    monkeypatch.setattr(regeneration, "_rename_path", original_rename)
    original_remove_tree = promotion_recovery._remove_owned_tree

    def stop_after_run_removal(*args: object, **kwargs: object) -> None:
        original_remove_tree(*args, **kwargs)
        raise SystemExit("simulated termination after the creation run removal")

    monkeypatch.setattr(
        promotion_recovery, "_remove_owned_tree", stop_after_run_removal
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert not (creation_dir / "run").exists()
    assert creation_dir.is_dir()
    assert json.loads(journal.read_text())["creation_identity"] is not None
    monkeypatch.setattr(promotion_recovery, "_remove_owned_tree", original_remove_tree)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not journal.exists()
    assert not creation_dir.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_reserves_creation_paths_when_the_journal_path_is_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The token paths stay reserved even when the staged-project path no longer validates."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = promotion_filesystem._rename_path

    def stop_at_stage_marker(source: Path, destination: Path) -> None:
        if destination.name == promotion_filesystem._STAGE_MARKER:
            raise SystemExit("simulated stage-marker interruption")
        original_rename(source, destination)

    monkeypatch.setattr(promotion_filesystem, "_rename_path", stop_at_stage_marker)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_root = tmp_path / f".{stage_dir.name}.init-{token}.new"
    temporary_runs = list(creation_root.glob(".run-*"))
    assert len(temporary_runs) == 1
    reserved_report = temporary_runs[0] / promotion_filesystem._STAGE_MARKER
    outside = tmp_path / "outside-stage"
    outside.mkdir()
    stage_dir.symlink_to(outside)
    monkeypatch.setattr(promotion_filesystem, "_rename_path", original_rename)

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--dry-run",
            "--report-path",
            str(reserved_report),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 2
    assert not reserved_report.exists()
    assert journal.is_file()


def test_iterate_records_the_committed_recipient_when_the_published_journal_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The commit is reported when the published journal write fails."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = recipient_promotion._write_promotion_journal

    def fail_published(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("phase") == "published":
            raise OSError("simulated published journal failure")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(recipient_promotion, "_write_promotion_journal", fail_published)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("quickscale.yml" in c for c in report.changed_files), (
        report.changed_files
    )
    assert (recipient / "quickscale.yml").is_file()
    assert journal.is_file()


def test_iterate_refuses_a_replaced_final_stage_before_the_stage_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The creation-root identity controls a present stage until stage_identity."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_write = regeneration._write_promotion_journal

    def stop_before_stage_identity(journal_path: Path, **kwargs: object) -> None:
        if kwargs.get("stage_identity") is not None:
            raise SystemExit("simulated termination before the stage identity")
        original_write(journal_path, **kwargs)

    monkeypatch.setattr(
        regeneration, "_write_promotion_journal", stop_before_stage_identity
    )
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    saved_stage = tmp_path / "saved-stage"
    shutil.move(str(stage_dir), str(saved_stage))
    (stage_dir / "run").mkdir(parents=True)
    (stage_dir / "run" / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (stage_dir / "run" / "foreign.txt").write_text("foreign\n")
    monkeypatch.setattr(regeneration, "_write_promotion_journal", original_write)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("creation-root identity" in b for b in report.blockers), report.blockers
    assert (stage_dir / "run" / "foreign.txt").read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_refuses_an_empty_run_at_the_creation_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty run is not a writer-produced pre-identity creation state."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = regeneration._rename_path

    def stop_before_stage_rename(source: Path, destination: Path) -> None:
        if destination == stage_dir:
            raise SystemExit("simulated termination before the stage rename")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    shutil.rmtree(creation_dir / "run")
    (creation_dir / "run").mkdir()
    monkeypatch.setattr(regeneration, "_rename_path", original_rename)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("run spelling cannot be empty" in b for b in report.blockers), (
        report.blockers
    )
    assert (creation_dir / "run").is_dir()
    assert not any((creation_dir / "run").iterdir())
    assert journal.is_file()


def test_iterate_reports_an_invalid_utf8_journal_structured(tmp_path: Path) -> None:
    """An unverifiable journal is a structured blocked report, not a usage exit."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    original_bytes = b"\xff\xfe\x00not-utf8"
    journal.write_bytes(original_bytes)
    report_path = tmp_path / "report.json"
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=stdout,
    )

    assert exit_code == 1
    assert not report_path.exists()
    assert journal.read_bytes() == original_bytes
    _summary, json_payload = stdout.getvalue().strip().split("\n\n", maxsplit=1)
    parsed = json.loads(json_payload)
    assert parsed["status"] == "blocked"
    assert any("malformed promotion journal" in b for b in parsed["blockers"]), parsed[
        "blockers"
    ]


def test_iterate_suppresses_report_for_an_unverifiable_alias_journal(
    tmp_path: Path,
) -> None:
    """A rejected recipient symlink's resolved journal suppresses publication."""
    donor = _write_donor(tmp_path)
    target = tmp_path / "target"
    _write_previous_recipient(target)
    recipient = tmp_path / "recipient"
    recipient.symlink_to(target)
    alias_journal = recipient_promotion._iterate_promotion_journal(target)
    original_bytes = b"\xff\xfealias"
    alias_journal.write_bytes(original_bytes)
    report_path = tmp_path / "report.json"
    stdout = io.StringIO()

    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=stdout,
    )

    assert exit_code == 1
    assert not report_path.exists()
    assert alias_journal.read_bytes() == original_bytes
    _summary, json_payload = stdout.getvalue().strip().split("\n\n", maxsplit=1)
    parsed = json.loads(json_payload)
    assert any("symbolic link" in b for b in parsed["blockers"]), parsed["blockers"]


def test_iterate_prelock_paths_do_not_read_the_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pre-lock distinct-path admission never reads journal content."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    journal.write_text('{"token": "not-read"}\n')

    def fail_token(path: Path) -> str | None:
        raise AssertionError("pre-lock admission read the promotion journal content")

    monkeypatch.setattr(promotion_paths, "_journal_token", fail_token)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_recovers_after_a_scratch_deletion_interruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Marker-last scratch deletion leaves the marker and a retry completes."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    run_dir = _iterate_stage_dir(recipient) / "run"
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    token = json.loads(journal.read_text())["token"]
    scratch_root = run_dir / f".scratch-{token}"
    leftover = scratch_root / "child-leftover.txt"
    leftover.write_text("leftover\n")
    original_unlink = os.unlink

    def unlink_then_stop(path: object, *args: object, **kwargs: object) -> None:
        original_unlink(path, *args, **kwargs)
        if str(path) == "child-leftover.txt":
            raise SystemExit("simulated scratch child-removal interruption")

    monkeypatch.setattr(os, "unlink", unlink_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (scratch_root / promotion_filesystem._STAGE_MARKER).is_file()
    assert not leftover.exists()
    monkeypatch.setattr(os, "unlink", original_unlink)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not scratch_root.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_a_replaced_temporary_run_before_cleanup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recorded run identity is applied to the temporary .run spelling."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    stage_dir.mkdir()
    token = "ab" * 16
    foreign_run = stage_dir / f".run-{token}"
    foreign_run.mkdir()
    (foreign_run / promotion_filesystem._STAGE_MARKER).write_text(f"{token}\n")
    (foreign_run / "foreign.txt").write_text("foreign\n")
    original_run = tmp_path / "original-run"
    original_run.mkdir()
    run_identity = promotion_filesystem._stable_identity(original_run)
    assert run_identity is not None
    stage_identity = promotion_filesystem._stable_identity(stage_dir)
    assert stage_identity is not None
    recipient_identity = promotion_filesystem._stable_identity(recipient)
    assert recipient_identity is not None
    staged_project = tmp_path / "staged-project"
    staged_project.mkdir()
    staged_identity = promotion_filesystem._stable_identity(staged_project)
    assert staged_identity is not None
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=stage_dir / "run" / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=recipient_identity,
        recipient_was_empty=False,
        staged_identity=staged_identity,
        run_identity=run_identity,
        stage_identity=stage_identity,
        token=token,
        phase="applying",
    )
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("run identity recorded" in b for b in report.blockers), report.blockers
    assert (foreign_run / "foreign.txt").read_text() == "foreign\n"
    assert journal.is_file()


def test_iterate_prelock_recipient_check_uses_one_type_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipient pre-lock admission does not re-probe its type."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    original_is_symlink = Path.is_symlink

    def single_probe(path: Path) -> bool:
        if path == recipient:
            raise AssertionError("the recipient type must be probed once with lstat")
        return original_is_symlink(path)

    monkeypatch.setattr(Path, "is_symlink", single_probe)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_resumes_creation_cleanup_after_the_run_marker_is_removed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recorded run identity resumes the empty-run cleanup it left behind."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    stage_dir = _iterate_stage_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = regeneration._rename_path

    def stop_before_stage_rename(source: Path, destination: Path) -> None:
        if destination == stage_dir:
            raise SystemExit("simulated termination before the stage rename")
        original_rename(source, destination)

    monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    token = json.loads(journal.read_text())["token"]
    creation_dir = tmp_path / f".{stage_dir.name}.init-{token}"
    run_dir = creation_dir / "run"
    assert (run_dir / promotion_filesystem._STAGE_MARKER).is_file()
    monkeypatch.setattr(regeneration, "_rename_path", original_rename)
    original_unlink = os.unlink

    def unlink_marker_then_stop(path: object, *args: object, **kwargs: object) -> None:
        original_unlink(path, *args, **kwargs)
        if str(path) == promotion_filesystem._STAGE_MARKER and "dir_fd" in kwargs:
            raise SystemExit("simulated run-marker removal interruption")

    monkeypatch.setattr(os, "unlink", unlink_marker_then_stop)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert json.loads(journal.read_text())["run_identity"] is not None
    assert run_dir.is_dir()
    assert not any(run_dir.iterdir())
    monkeypatch.setattr(os, "unlink", original_unlink)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "ready"
    assert not creation_dir.exists()
    assert not journal.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_content_at_an_unrecorded_creation_root(
    tmp_path: Path,
) -> None:
    """A content-bearing .new root without a creation identity is not admitted."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    token = "token"
    creation_root = tmp_path / f".{stage_dir.name}.init-{token}.new"
    (creation_root / f".run-{token}").mkdir(parents=True)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=stage_dir / "run" / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no creation-root identity" in b for b in report.blockers), (
        report.blockers
    )
    assert (creation_root / f".run-{token}").is_dir()
    assert journal.is_file()


def test_iterate_refuses_stage_content_without_a_creation_identity(
    tmp_path: Path,
) -> None:
    """A content-bearing stage without a recorded creation identity is refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    stage_dir = _iterate_stage_dir(recipient)
    run_dir = stage_dir / "run"
    run_dir.mkdir(parents=True)
    token = "token"
    recipient_promotion._write_owner_marker(
        run_dir, promotion_filesystem._STAGE_MARKER, token
    )
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=run_dir / "iterate-donor",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=None,
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("no creation-root identity" in b for b in report.blockers), (
        report.blockers
    )
    assert run_dir.is_dir()
    assert journal.is_file()


def test_iterate_without_a_report_path_skips_report_reservations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No report file means no pre-lock promotion-path reservation work."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)

    def fail_reservations(
        recipient: Path, *, include_journal: bool = True
    ) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
        raise AssertionError("report reservations ran without a report path")

    monkeypatch.setattr(promotion_paths, "_reserved_promotion_paths", fail_reservations)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, dry_run=True
        )
    )

    assert report.status == "ready"


def test_iterate_prelock_report_admission_is_content_independent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first admission reserves fixed paths; journal paths come under the lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    calls: list[bool] = []
    original = promotion_paths._reserved_promotion_paths

    def recording(
        recipient: Path, *, include_journal: bool = True
    ) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
        calls.append(include_journal)
        return original(recipient, include_journal=include_journal)

    monkeypatch.setattr(promotion_paths, "_reserved_promotion_paths", recording)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            report_path=tmp_path / "report.json",
        )
    )

    assert report.status == "ready"
    assert calls
    assert calls[0] is False
    assert True in calls


def test_iterate_existing_recipient_refuses_an_invalid_journal_before_mutation(
    tmp_path: Path,
) -> None:
    """An unverifiable journal blocks in-place iterate in either report mode."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    original_bytes = b"\xff\xfeexisting"
    journal.write_bytes(original_bytes)

    for report_path in (None, tmp_path / "report.json"):
        argv = [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--existing-recipient",
        ]
        if report_path is not None:
            argv.extend(["--report-path", str(report_path)])
        exit_code = run_website_migration_cli(argv, stdout=io.StringIO())

        assert exit_code == 1
        if report_path is not None:
            assert not report_path.exists()
        assert not (recipient / "MIGRATION_PROMPT.md").exists()
        assert journal.read_bytes() == original_bytes


def test_iterate_second_report_admission_io_failure_is_structured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An I/O failure on the journal-aware admission pass stays structured."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    report_path = tmp_path / "report.json"
    original = execution._validate_report_path
    calls: list[int] = []

    def flaky(
        inputs: WebsiteMigrationInput, *, include_journal: bool = True
    ) -> Path | None:
        calls.append(1)
        if len(calls) == 1:
            return original(inputs, include_journal=include_journal)
        raise execution.ReportPathOperationalError("simulated read failure")

    monkeypatch.setattr(execution, "_validate_report_path", flaky)
    for dry_run in (True, False):
        calls.clear()
        argv = [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ]
        if dry_run:
            argv.append("--dry-run")
        exit_code = run_website_migration_cli(argv, stdout=io.StringIO())

        assert exit_code == 1
        assert not report_path.exists()
        assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_iterate_existing_recipient_refuses_an_under_lock_journal_eio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An under-lock journal inspection failure never reaches in-place mutation."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = _generate_project(tmp_path / "recipient-root", "iterate-donor")
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    journal.write_text("{}\n")
    original_lstat = Path.lstat
    journal_probes: list[int] = []

    def flaky_lstat(path: Path) -> os.stat_result:
        if path == journal:
            journal_probes.append(1)
            if len(journal_probes) >= 2:
                raise OSError(5, "Input/output error")
        return original_lstat(path)

    monkeypatch.setattr(Path, "lstat", flaky_lstat)
    _install_subprocess_stub(monkeypatch, template=template)
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
        )
    )

    assert report.status == "blocked"
    assert any(
        "Could not inspect the promotion journal" in b for b in report.blockers
    ), report.blockers
    assert not (recipient / "MIGRATION_PROMPT.md").exists()
    assert journal.read_text() == "{}\n"


def test_ordinary_apply_keeps_sibling_staging_under_a_nested_tmpdir(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A TMPDIR inside the destination cannot select the iterate scratch root."""
    donor = _write_donor(tmp_path)
    config = regeneration._read_donor_config(donor)
    project = tmp_path / "project"
    project.mkdir()
    (project / "quickscale.yml").write_text((donor / "quickscale.yml").read_text())
    nested = project / "tmp"
    nested.mkdir()
    cache = tmp_path / ".scratch-cache"
    cache.mkdir()
    stale = tmp_path / ".scratch-stale"
    stale.mkdir()
    (stale / promotion_filesystem._STAGE_MARKER).write_text("stale\n")
    empty = tmp_path / ".scratch-empty"
    empty.mkdir()
    (empty / promotion_filesystem._STAGE_MARKER).write_text("")
    wrong = tmp_path / ".scratch-wrong"
    wrong.mkdir()
    (wrong / promotion_filesystem._STAGE_MARKER).write_text(
        "0123456789abcdef0123456789abcdef\n"
    )
    malformed = tmp_path / ".scratch-malformed"
    malformed.mkdir()
    (malformed / promotion_filesystem._STAGE_MARKER).write_bytes(b"\xff\xfe")
    original_tempdir = tempfile.tempdir
    original_mkdtemp = tempfile.mkdtemp
    original_gettempdir = tempfile.gettempdir
    staged_parents: list[object] = []

    def stop_mkdtemp(*args: object, **kwargs: object) -> str:
        staged_parents.append(kwargs.get("dir"))
        raise SystemExit("stop before generation")

    def no_gettempdir() -> str:
        raise AssertionError("ordinary apply must not probe the ambient temp dir")

    monkeypatch.setattr(tempfile, "mkdtemp", stop_mkdtemp)
    monkeypatch.setattr(tempfile, "gettempdir", no_gettempdir)
    try:
        for tmpdir in (project, nested, cache, stale, empty, wrong, malformed):
            monkeypatch.setenv("TMPDIR", str(tmpdir))
            monkeypatch.setattr(tempfile, "tempdir", None)
            with pytest.raises(SystemExit):
                cli_generation._generate_with_existing_config(
                    config,
                    project,
                    project / "quickscale.yml",
                    False,
                )
    finally:
        monkeypatch.setattr(tempfile, "mkdtemp", original_mkdtemp)
        monkeypatch.setattr(tempfile, "gettempdir", original_gettempdir)
        monkeypatch.setattr(tempfile, "tempdir", original_tempdir)

    assert staged_parents == [str(tmp_path)] * 7


def test_iterate_refuses_a_non_replaceable_recipient_before_the_lock(
    tmp_path: Path,
) -> None:
    """A refused non-QuickScale recipient leaves no promotion lock behind."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "keep.txt").write_text("keep\n")
    lock = recipient_promotion._iterate_promotion_lock(recipient)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("non-QuickScale RECIPIENT" in b for b in report.blockers), (
        report.blockers
    )
    assert not lock.exists()
    assert (recipient / "keep.txt").read_text() == "keep\n"


def test_iterate_report_publication_does_not_lock_a_rejected_recipient(
    tmp_path: Path,
) -> None:
    """Preflight refusal and dry-run leave no promotion lock inside the donor."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    target = donor / "recipient-target"
    _write_previous_recipient(target)
    journal = recipient_promotion._iterate_promotion_journal(target)
    journal.write_text("{}\n")
    recipient = tmp_path / "recipient"
    recipient.symlink_to(target)
    report_path = tmp_path / "report.json"
    lock_path = recipient_promotion._iterate_promotion_lock(target)

    for dry_run in (False, True):
        assert not lock_path.exists()
        argv = [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ]
        if dry_run:
            argv.append("--dry-run")
        exit_code = run_website_migration_cli(argv, stdout=io.StringIO())

        assert exit_code == 1
        assert not lock_path.exists()
        assert not report_path.exists()


def test_cli_report_waits_for_a_concurrent_journal_transition(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report after a committed promotion serializes with the promotion lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    report_path = tmp_path / "report.json"
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=donor,
        recipient=recipient,
        report_path=report_path,
    )
    report = _make_report(inputs, phase="fresh-first-execution-pending")
    report.status = "blocked"
    report.changed_files = [str(recipient)]
    monkeypatch.setattr(
        website_migration_cli, "run_website_migration", lambda _inputs: report
    )

    def assert_lock_held(recipient_path: Path) -> None:
        lock_path = recipient_promotion._iterate_promotion_lock(recipient_path)
        descriptor = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)

    called = threading.Event()
    observed: list[bool] = []
    original = website_migration_cli._promotion_journal_error

    def recording(recipient_path: Path) -> ValueError | None:
        assert_lock_held(recipient_path)
        called.set()
        observed.append(
            recipient_promotion._iterate_promotion_journal(recipient_path).exists()
        )
        return original(recipient_path)

    original_reserved = website_migration_cli._reserved_promotion_paths

    def observed_reserved(recipient_path: Path) -> object:
        assert_lock_held(recipient_path)
        return original_reserved(recipient_path)

    monkeypatch.setattr(
        website_migration_cli, "_reserved_promotion_paths", observed_reserved
    )
    monkeypatch.setattr(website_migration_cli, "_promotion_journal_error", recording)
    original_write = website_migration_cli.write_report_file

    def observed_write(report_arg: object, path: Path, **kwargs: object) -> Path:
        assert_lock_held(recipient)
        return original_write(report_arg, path, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(website_migration_cli, "write_report_file", observed_write)
    argv = [
        "iterate",
        "--donor",
        str(donor),
        "--recipient",
        str(recipient),
        "--report-path",
        str(report_path),
    ]
    exit_codes: list[int] = []
    started = threading.Event()

    def run_cli() -> None:
        started.set()
        exit_codes.append(run_website_migration_cli(argv, stdout=io.StringIO()))

    with recipient_promotion._promotion_lock(recipient):
        thread = threading.Thread(target=run_cli)
        thread.start()
        assert started.wait(2)
        assert not called.wait(0.5)
    thread.join(timeout=5)

    assert not thread.is_alive()
    assert called.is_set()
    assert observed == [False]
    assert exit_codes == [1]
    assert report_path.exists()


def test_iterate_scratch_marker_matches_the_cli_contract() -> None:
    """The CLI's scratch marker name cannot drift from the promotion writer."""
    assert cli_generation._ITERATE_SCRATCH_MARKER == promotion_filesystem._STAGE_MARKER


def test_iterate_refuses_an_unlistable_recipient_before_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-lock enumeration failure is a structured refusal without a lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    lock = recipient_promotion._iterate_promotion_lock(recipient)
    original_iterdir = Path.iterdir

    def denied(path: Path) -> object:
        if path == recipient:
            raise PermissionError(13, "Permission denied")
        return original_iterdir(path)

    monkeypatch.setattr(preflight, "_list_directory", denied)
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("Could not inspect RECIPIENT path" in b for b in report.blockers), (
        report.blockers
    )
    assert not lock.exists()


def test_iterate_refuses_a_recipient_spelling_that_traverses_the_moved_recipient(
    tmp_path: Path,
) -> None:
    """A '..' through the recipient is refused before any promotion artifact."""
    donor = _write_donor(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "site"
    _write_previous_recipient(recipient)
    spelling = work / "site" / ".." / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert (recipient / "quickscale.yml").is_file()
    assert not (work / ".site.previous").exists()
    assert not (work / ".site.stage").exists()
    assert not (work / ".site.promotion.json").exists()
    assert not (work / ".site.promotion.lock").exists()


def test_iterate_defers_a_recipient_that_disappears_during_prelock_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A transient pre-lock disappearance defers to the under-lock check."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    original_iterdir = Path.iterdir
    failed = False

    def transient(path: Path) -> object:
        nonlocal failed
        if path == recipient and not failed:
            failed = True
            raise FileNotFoundError(2, "No such file or directory")
        return original_iterdir(path)

    monkeypatch.setattr(preflight, "_list_directory", transient)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert failed


def test_iterate_refuses_a_symlinked_parent_that_traverses_the_moved_recipient(
    tmp_path: Path,
) -> None:
    """A symlinked parent that passes through the recipient is refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    alias = tmp_path / "via"
    alias.symlink_to(Path("site") / "..")
    spelling = alias / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert (recipient / "quickscale.yml").is_file()
    assert not (tmp_path / ".site.previous").exists()


def test_iterate_accepts_a_stable_dotdot_parent_spelling(tmp_path: Path) -> None:
    """A '..' through an ordinary sibling does not depend on the moved recipient."""
    donor = _write_donor(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=tools / ".." / "recipient"
    )

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_existing_recipient_accepts_a_dotdot_spelling(tmp_path: Path) -> None:
    """An in-place run does not move the recipient, so its spelling is not constrained."""
    donor = _write_donor(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate",
        donor=donor,
        recipient=tools / ".." / "recipient",
        existing_recipient=True,
    )

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_defers_a_recipient_retained_after_prelock_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retention rename after the pre-lock listing defers to the lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    original_iterdir = Path.iterdir
    moved = False

    def retain(path: Path) -> object:
        nonlocal moved
        if path == recipient and not moved:
            moved = True
            entries = list(original_iterdir(path))
            recipient.rename(retained)
            return iter(entries)
        return original_iterdir(path)

    monkeypatch.setattr(preflight, "_list_directory", retain)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert moved
    assert retained.is_dir()


def test_iterate_refuses_a_parent_that_traverses_the_retained_recipient(
    tmp_path: Path,
) -> None:
    """A retry spelling that depends on the retained directory is refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    recipient.rename(retained)
    alias = tmp_path / "via"
    alias.symlink_to(Path(".site.previous") / "..")
    spelling = alias / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert retained.is_dir()


def test_iterate_config_check_is_bound_to_the_enumerated_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipient config is read through the enumerated directory handle."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    config_path = recipient / "quickscale.yml"
    original_is_file = Path.is_file

    def refuse_path_probe(candidate: Path) -> bool:
        if candidate == config_path:
            raise AssertionError("the config probe must use the enumerated handle")
        return original_is_file(candidate)

    monkeypatch.setattr(Path, "is_file", refuse_path_probe)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


@pytest.mark.parametrize("pause_after_enumeration", [False, True])
def test_iterate_second_run_waits_through_retention_at_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pause_after_enumeration: bool
) -> None:
    """The second invocation waits through retention at either enumeration edge."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_list = preflight._list_directory
    original_rename = recipient_promotion._rename_path
    original_flock = recipient_promotion._flock
    second_paused = threading.Event()
    retained_event = threading.Event()
    second_contended = threading.Event()
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_list(directory: Path) -> object:
        entries = list(original_list(directory))
        if (
            directory == recipient
            and threading.get_ident() == thread_ids.get("second")
            and not second_paused.is_set()
        ):
            second_paused.set()
            assert retained_event.wait(10)
            if not pause_after_enumeration:
                return original_list(directory)
        return iter(entries)

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retained_event.is_set()
        ):
            assert second_paused.wait(10)
            original_rename(source, destination)
            retained_event.set()
            assert second_contended.wait(10)
            return
        if source == project_dir and threading.get_ident() == thread_ids.get("first"):
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    def observed_flock(descriptor: int, operation: int) -> None:
        if (
            threading.get_ident() == thread_ids.get("second")
            and not second_contended.is_set()
        ):
            try:
                original_flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                second_contended.set()
            else:
                original_flock(descriptor, fcntl.LOCK_UN)
                pytest.fail("the second invocation acquired the lock before contention")
        original_flock(descriptor, operation)

    monkeypatch.setattr(preflight, "_list_directory", observed_list)
    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_flock", observed_flock)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "blocked"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_second_run_waits_at_the_lock_after_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second invocation defers a retained recipient and waits at the lock."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path
    original_flock = recipient_promotion._flock
    retained_event = threading.Event()
    second_contended = threading.Event()
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retained_event.is_set()
        ):
            original_rename(source, destination)
            retained_event.set()
            assert second_contended.wait(10)
            return
        if source == project_dir and threading.get_ident() == thread_ids.get("first"):
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    def observed_flock(descriptor: int, operation: int) -> None:
        if (
            threading.get_ident() == thread_ids.get("second")
            and not second_contended.is_set()
        ):
            try:
                original_flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                second_contended.set()
            else:
                original_flock(descriptor, fcntl.LOCK_UN)
                pytest.fail("the second invocation acquired the lock before contention")
        original_flock(descriptor, operation)

    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_flock", observed_flock)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    assert retained_event.wait(30)
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "blocked"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_second_run_defers_a_superseded_recipient_after_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-lock inspection of the old recipient defers after publication."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    (recipient / "prior").mkdir()
    (recipient / "prior" / "config.yml").write_text("previous\n")
    (recipient / "quickscale.yml").unlink()
    (recipient / "quickscale.yml").symlink_to(recipient / "prior" / "config.yml")
    (template / "prior").write_text("new template prior\n")
    retained = _iterate_retained_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_open = preflight._open_directory
    original_rename = recipient_promotion._rename_path
    original_stat = preflight._stat_config_entry
    original_cleanup = recipient_promotion._remove_retained_copy
    second_opened = threading.Event()
    published_renamed = threading.Event()
    second_probed = threading.Event()
    retention_started = threading.Event()
    config_errors: list[BaseException] = []
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_open(path: Path, flags: int, *args: object, **kwargs: object) -> int:
        descriptor = original_open(path, flags, *args, **kwargs)
        if (
            path == recipient
            and threading.get_ident() == thread_ids.get("second")
            and not second_opened.is_set()
        ):
            second_opened.set()
            assert published_renamed.wait(30)
        return descriptor

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retention_started.is_set()
        ):
            retention_started.set()
            assert second_opened.wait(30)
            original_rename(source, destination)
            return
        original_rename(source, destination)

    def observed_stat(*args: object, **kwargs: object) -> object:
        try:
            return original_stat(*args, **kwargs)
        except OSError as exc:
            config_errors.append(exc)
            if isinstance(exc, NotADirectoryError):
                second_probed.set()
            raise

    def observed_cleanup(*args: object, **kwargs: object) -> None:
        published_renamed.set()
        assert second_probed.wait(30)
        original_cleanup(*args, **kwargs)

    monkeypatch.setattr(preflight, "_open_directory", observed_open)
    monkeypatch.setattr(preflight, "_stat_config_entry", observed_stat)
    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", observed_cleanup)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "ready"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert any(isinstance(exc, NotADirectoryError) for exc in config_errors)
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_refuses_a_parent_that_traverses_a_staging_creation_root(
    tmp_path: Path,
) -> None:
    """Both writer-produced creation-root spellings are refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    token = "a" * 32
    for index, name in enumerate(
        (f"..site.stage.init-{token}", f"..site.stage.init-{token}.new")
    ):
        creation_root = tmp_path / name
        creation_root.mkdir()
        alias = tmp_path / f"via-{index}"
        alias.symlink_to(Path(name) / "..")
        spelling = alias / "site"
        report = run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
        )

        assert report.status == "blocked"
        assert any("stable parent path" in b for b in report.blockers), report.blockers
        assert (recipient / "quickscale.yml").is_file()


def test_iterate_accepts_a_stable_parent_with_a_similar_promotion_name(
    tmp_path: Path,
) -> None:
    """An ordinary ancestor whose name starts like a promotion path is accepted."""
    donor = _write_donor(tmp_path)
    parent = tmp_path / ".site.stage-backups"
    parent.mkdir()
    recipient = parent / "site"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_defers_a_config_round_trip_before_a_settled_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retain/restore around the config probe defers instead of refusing."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    original_stat = preflight._stat_config_entry
    moved = False

    def round_trip(*args: object, **kwargs: object) -> object:
        nonlocal moved
        if not moved:
            moved = True
            recipient.rename(retained)
            retained.rename(recipient)
            raise FileNotFoundError(2, "No such file or directory")
        return original_stat(*args, **kwargs)

    monkeypatch.setattr(preflight, "_stat_config_entry", round_trip)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert moved
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_accepts_a_parent_named_like_the_stage(tmp_path: Path) -> None:
    """The recipient's parent may share the owned stage's exact basename."""
    donor = _write_donor(tmp_path)
    parent = tmp_path / ".site.stage"
    parent.mkdir()
    recipient = parent / "site"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


@pytest.mark.parametrize("spelling", ["new", "creation"])
def test_iterate_refuses_a_journaled_creation_root_spelling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, spelling: str
) -> None:
    """A real writer interruption is refused through its own creation spelling."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stage = _iterate_stage_dir(recipient)
    if spelling == "new":
        original_write = regeneration._write_promotion_journal

        def stop_after_creation_identity(journal_path: Path, **kwargs: object) -> None:
            original_write(journal_path, **kwargs)
            if (
                kwargs.get("creation_identity") is not None
                and kwargs.get("run_identity") is None
                and kwargs.get("stage_identity") is None
            ):
                raise SystemExit("simulated termination after the creation identity")

        monkeypatch.setattr(
            regeneration, "_write_promotion_journal", stop_after_creation_identity
        )
    else:
        original_rename = regeneration._rename_path

        def stop_before_stage_rename(source: Path, destination: Path) -> None:
            if destination == stage and source.name.startswith(f".{stage.name}.init-"):
                raise SystemExit("simulated termination before the stage rename")
            original_rename(source, destination)

        monkeypatch.setattr(regeneration, "_rename_path", stop_before_stage_rename)

    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    journal = recipient_promotion._iterate_promotion_journal(recipient)
    token = json.loads(journal.read_text())["token"]
    creation_root = tmp_path / (
        f"..{recipient.name}.stage.init-{token}"
        if spelling == "creation"
        else f"..{recipient.name}.stage.init-{token}.new"
    )
    assert creation_root.is_dir()
    journal_bytes = journal.read_bytes()
    root_identity = recipient_promotion._stable_identity(creation_root)
    root_contents = sorted(
        str(path.relative_to(creation_root)) for path in creation_root.rglob("*")
    )
    prior_identity = recipient_promotion._directory_identity(recipient)
    prior_entries = sorted(path.name for path in recipient.iterdir())
    prior_config_bytes = (recipient / "quickscale.yml").read_bytes()
    prior_text_bytes = (recipient / "prior.txt").read_bytes()
    monkeypatch.undo()
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    lock_path.unlink(missing_ok=True)
    alias = tmp_path / "via"
    alias.symlink_to(Path(creation_root.name) / "..")
    traversal = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=alias / recipient.name
        )
    )

    assert traversal.status == "blocked"
    assert any("stable parent path" in b for b in traversal.blockers), (
        traversal.blockers
    )
    assert not lock_path.exists()
    assert journal.read_bytes() == journal_bytes
    assert recipient_promotion._stable_identity(creation_root) == root_identity
    assert (
        sorted(
            str(path.relative_to(creation_root)) for path in creation_root.rglob("*")
        )
        == root_contents
    )
    assert recipient_promotion._directory_identity(recipient) == prior_identity
    assert sorted(path.name for path in recipient.iterdir()) == prior_entries
    assert (recipient / "quickscale.yml").read_bytes() == prior_config_bytes
    assert (recipient / "prior.txt").read_bytes() == prior_text_bytes

    _install_subprocess_stub(monkeypatch, template=template)
    recovered = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert recovered.status == "ready"
    assert not journal.exists()
    assert not creation_root.exists()
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


def test_iterate_refuses_an_unproven_empty_creation_root(tmp_path: Path) -> None:
    """An empty creation root with no identity is preserved, not adopted."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    token = "c" * 32
    stage = _iterate_stage_dir(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    recipient_promotion._write_promotion_journal(
        journal,
        recipient=recipient,
        project_dir=stage / "run" / "recipient",
        retained_dir=_iterate_retained_dir(recipient),
        recipient_identity=recipient_promotion._stable_identity(recipient),
        recipient_was_empty=False,
        staged_identity=None,
        token=token,
        phase="initializing",
    )
    creation_root = tmp_path / f"..recipient.stage.init-{token}.new"
    creation_root.mkdir()
    journal_bytes = journal.read_bytes()

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "it is empty and no creation-root identity is recorded" in b
        for b in report.blockers
    ), report.blockers
    assert creation_root.is_dir()
    assert journal.read_bytes() == journal_bytes
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_report_admission_defers_a_disappearing_reserved_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A marker removed before the identity comparison is not an alias."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    marker = _iterate_stage_dir(recipient) / "run" / promotion_filesystem._STAGE_MARKER
    marker.parent.mkdir(parents=True)
    marker.write_text("a" * 32)
    report_path = tmp_path / "report.json"
    report_path.write_text("{}\n")
    original_samefile = Path.samefile
    removed = False

    def samefile(candidate: Path, other: Path) -> bool:
        nonlocal removed
        if not removed and Path(other) == marker:
            removed = True
            marker.unlink()
            raise FileNotFoundError(2, "No such file or directory")
        return original_samefile(candidate, other)

    monkeypatch.setattr(Path, "samefile", samefile)
    admitted = promotion_paths._validate_report_path(
        WebsiteMigrationInput(
            mode="iterate",
            donor=donor,
            recipient=recipient,
            report_path=report_path,
        )
    )

    assert admitted == report_path
    assert removed


def test_iterate_public_run_survives_a_disappearing_reserved_marker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A public run completes when a reserved marker disappears at admission."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    stage = _iterate_stage_dir(recipient)
    marker = stage / "run" / promotion_filesystem._STAGE_MARKER
    marker.parent.mkdir(parents=True)
    marker.write_text("a" * 32)
    report_path = tmp_path / "report.json"
    report_path.write_text("{}\n")
    original_samefile = Path.samefile
    removed = False

    def samefile(candidate: Path, other: Path) -> bool:
        nonlocal removed
        if not removed and Path(other) == marker:
            removed = True
            shutil.rmtree(stage)
            raise FileNotFoundError(2, "No such file or directory")
        return original_samefile(candidate, other)

    monkeypatch.setattr(Path, "samefile", samefile)
    _install_subprocess_stub(monkeypatch, template=template)
    exit_code = run_website_migration_cli(
        [
            "iterate",
            "--donor",
            str(donor),
            "--recipient",
            str(recipient),
            "--report-path",
            str(report_path),
        ],
        stdout=io.StringIO(),
    )

    assert exit_code == 0
    assert removed
    assert json.loads(report_path.read_text())["status"] == "ready"
    assert not stage.exists()
