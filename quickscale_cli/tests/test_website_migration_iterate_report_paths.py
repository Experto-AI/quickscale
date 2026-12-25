"""Report-path admission and publication tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import os
import threading
from pathlib import Path
import fcntl
import pytest
import quickscale_devtools.website_migration.cli as website_migration_cli
import quickscale_devtools.website_migration.execution as execution
import quickscale_devtools.website_migration.execution_verification as execution_verification
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_paths as promotion_paths
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.report_rendering as report_rendering
from quickscale_devtools.report_rendering import _reserved_prefix_match
from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    _iterate_retained_dir,
    _iterate_stage_dir,
    _make_report,
    run_website_migration,
    run_website_migration_cli,
    write_report_file,
)

from _website_migration_iterate_helpers import (
    _generate_project,
    _install_subprocess_stub,
    _interrupt_project_rename_hard,
    _write_donor,
    _write_previous_recipient,
)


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
    monkeypatch.setattr(execution_verification, "_validate_report_path", flaky)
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
