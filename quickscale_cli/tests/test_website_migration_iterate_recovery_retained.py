"""Retained-recipient restore and rollback tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path
import pytest
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_rollback as promotion_rollback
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
    _interrupt_project_rename,
    _interrupt_project_rename_hard,
    _write_donor,
    _write_previous_recipient,
)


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
