"""Retry-recovery tests for the iterate website-migration mode."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
import pytest
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
import quickscale_devtools.website_migration.promotion_staging as promotion_staging
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.website_migration.regeneration as regeneration
from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    _iterate_retained_dir,
    _iterate_stage_dir,
    run_website_migration,
)

from _website_migration_iterate_helpers import (
    _generate_project,
    _install_subprocess_stub,
    _interrupt_project_rename_hard,
    _write_previous_recipient,
)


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
