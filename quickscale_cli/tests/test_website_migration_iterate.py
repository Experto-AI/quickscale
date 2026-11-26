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
import quickscale_devtools.website_migration.execution as execution
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_paths as promotion_paths
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
import quickscale_devtools.website_migration.promotion_rollback as promotion_rollback
import quickscale_devtools.website_migration.promotion_staging as promotion_staging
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


def test_iterate_retry_discards_an_apply_scratch_sibling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The apply's scratch is inside the run directory and discarded with it."""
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

    assert retry.status == "ready"
    assert not journal.exists()
    assert not scratch.exists()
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
    temporary_runs = list(stage_dir.glob(".run-*"))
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
        "different ownership marker" in blocker for blocker in report.blockers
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

    temporary_runs = list(stage_dir.glob(".run-*"))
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


def test_iterate_retry_finishes_venv_cleanup_after_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    (template / ".venv").mkdir()
    (template / ".venv" / "marker.txt").write_text("venv\n")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    journal = recipient_promotion._iterate_promotion_journal(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_remove = recipient_promotion._remove_recipient_entry

    def stop_at_venv(
        recipient_path: Path,
        expected_identity: tuple[int, int],
        name: str,
        *,
        directory: bool,
    ) -> None:
        if name == ".venv":
            raise SystemExit("simulated venv cleanup interruption")
        original_remove(recipient_path, expected_identity, name, directory=directory)

    monkeypatch.setattr(recipient_promotion, "_remove_recipient_entry", stop_at_venv)
    with pytest.raises(SystemExit):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

    assert (recipient / ".venv").is_dir()
    assert json.loads(journal.read_text())["phase"] == "published"
    monkeypatch.setattr(recipient_promotion, "_remove_recipient_entry", original_remove)
    _install_subprocess_stub(monkeypatch, template=None, apply_returncode=1)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "blocked"
    assert not (recipient / ".venv").exists()
    assert journal.is_file()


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
    assert created[0].parent == project_dir.parent
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"

    monkeypatch.setattr(tempfile, "mkdtemp", original_mkdtemp)
    _install_subprocess_stub(monkeypatch, template=template)
    retry = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert retry.status == "ready"
    assert not created[0].exists()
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

    temporary_run = next(stage_dir.glob(".run-*"))
    for entry in list(temporary_run.iterdir()):
        entry.unlink()
    token = json.loads(journal.read_text())["token"]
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


def test_iterate_refuses_an_active_promotion_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    lock_descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        report = run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )
    finally:
        os.close(lock_descriptor)

    assert report.status == "blocked"
    assert any("another promotion is active" in blocker for blocker in report.blockers)
    assert not _iterate_retained_dir(recipient).exists()
    assert not recipient_promotion._iterate_promotion_journal(recipient).exists()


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


def test_promotion_lock_survives_a_parent_only_termination(tmp_path: Path) -> None:
    recipient = tmp_path / "recipient"
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    child: subprocess.Popen[bytes] | None = None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            pass_fds=(descriptor,),
        )
        os.close(descriptor)
        descriptor = -1

        with pytest.raises(recipient_promotion.PromotionContentionError):
            with recipient_promotion._promotion_lock(recipient):
                pass
    finally:
        if descriptor != -1:
            os.close(descriptor)
        if child is not None:
            child.terminate()
            child.wait(timeout=10)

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

    with pytest.raises(ValueError, match="outside the DONOR"):
        run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
        )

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
    staged = _iterate_stage_dir(tmp_path / "recipient") / "iterate-donor"
    staged.mkdir(parents=True)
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
    report_path.write_bytes(b"")
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=tmp_path / "donor", recipient=tmp_path / "recipient"
    )
    report = _make_report(inputs, phase="dry-run")
    original_open = report_rendering.os.open

    def open_after_alias(
        path: object,
        flags: int,
        mode: int = 0o777,
        *,
        dir_fd: int | None = None,
    ) -> int:
        if Path(str(path)) == report_path and not reserved.exists():
            report_rendering.os.link(report_path, reserved)
        return original_open(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(report_rendering.os, "open", open_after_alias)

    with pytest.raises(ValueError, match="reserved path"):
        write_report_file(report, report_path, reserved_paths=[reserved])

    assert reserved.read_bytes() == b""
    assert report_path.read_bytes() == b""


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
