"""Donor and recipient path-traversal guards for the iterate website-migration mode."""

from __future__ import annotations

import io
import json
import shutil
from pathlib import Path
import pytest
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
    _install_repeated_donor_link_chain,
    _install_subprocess_stub,
    _interrupt_project_rename,
    _write_donor,
    _write_previous_recipient,
)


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
