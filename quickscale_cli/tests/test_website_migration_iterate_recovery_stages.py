"""Staging and scratch lifecycle recovery tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import pytest
from quickscale_cli.commands import (
    _generation as cli_generation,
    _git_ops as cli_git_ops,
)
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_paths as promotion_paths
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
import quickscale_devtools.website_migration.promotion_staging as promotion_staging
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.website_migration.regeneration as regeneration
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
