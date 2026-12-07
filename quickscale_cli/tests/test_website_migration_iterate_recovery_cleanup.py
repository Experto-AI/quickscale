"""Cleanup, marker and quarantine recovery tests for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
import pytest
from quickscale_cli.commands import _generation as cli_generation
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_recovery as promotion_recovery
import quickscale_devtools.website_migration.promotion_validation as promotion_validation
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
    _write_donor,
    _write_previous_recipient,
)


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


def test_iterate_accepts_a_parent_named_like_the_stage(tmp_path: Path) -> None:
    """The recipient's parent may share the owned stage's exact basename."""
    donor = _write_donor(tmp_path)
    parent = tmp_path / ".site.stage"
    parent.mkdir()
    recipient = parent / "site"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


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
