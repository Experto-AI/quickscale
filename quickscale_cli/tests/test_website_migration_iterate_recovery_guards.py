"""Recovery guard tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
from pathlib import Path
import pytest
from quickscale_cli.commands import (
    _generation as cli_generation,
    _git_ops as cli_git_ops,
)
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.website_migration.regeneration as regeneration
from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    _iterate_retained_dir,
    _iterate_stage_dir,
    run_website_migration,
    run_website_migration_cli,
)

from _website_migration_iterate_helpers import (
    _generate_project,
    _install_subprocess_stub,
    _interrupt_project_rename_hard,
    _write_donor,
    _write_previous_recipient,
)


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
