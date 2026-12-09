"""Journal, promotion and discard recovery tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import os
import shutil
from pathlib import Path
import pytest
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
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
