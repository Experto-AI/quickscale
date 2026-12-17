"""Behavioral tests for the iterate website-migration mode's planning, admission and
regeneration flow. The recovery, report-path, path and concurrency suites live in
sibling modules."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace
import click
import pytest
from click.testing import CliRunner
from quickscale_cli.commands import _generation as cli_generation, _types
from quickscale_cli.commands._finalize import _confirm_destructive_remote_phase
from quickscale_cli.commands.apply_support import _confirm_apply
import quickscale_devtools.website_migration.preflight as preflight
import quickscale_devtools.website_migration.promotion_filesystem as promotion_filesystem
import quickscale_devtools.website_migration.promotion_paths as promotion_paths
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
import quickscale_devtools.website_migration.regeneration as regeneration
from quickscale_devtools.website_migration import (
    MODE_REQUIRED_SPECS,
    REGENERATION_APPLY_ARGV,
    REGENERATION_APPLY_STDIN,
    WebsiteMigrationInput,
    _iterate_retained_dir,
    _iterate_stage_dir,
    parse_cli_args,
    plan_website_migration,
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
        "modules:\n"
        + "".join(
            (
                f"  {name}:\n    posthog_host: https://eu.i.posthog.com\n"
                if name == "analytics"
                else f"  {name}: null\n"
            )
            for name in planned
        )
        + "docker: {}\n"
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
