"""Concurrent-run, lock and promotion-serialization tests for the iterate website-migration mode."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from pathlib import Path
import fcntl
import pytest
import quickscale_devtools.website_migration.execution as execution
import quickscale_devtools.website_migration.preflight as preflight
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
    _write_donor,
    _write_previous_recipient,
)


def test_iterate_waits_for_an_active_promotion_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    lock_descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    fcntl.flock(lock_descriptor, fcntl.LOCK_EX)
    released = threading.Event()

    def release() -> None:
        time.sleep(0.4)
        fcntl.flock(lock_descriptor, fcntl.LOCK_UN)
        os.close(lock_descriptor)
        released.set()

    thread = threading.Thread(target=release)
    thread.start()
    started = time.monotonic()
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )
    elapsed = time.monotonic() - started
    thread.join()

    assert released.is_set()
    assert elapsed >= 0.3
    assert report.status == "ready"
    assert (recipient / "MIGRATION_PROMPT.md").is_file()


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

    def assert_locked(report: object, *, lock_fd: int | None = None) -> object:
        assert isinstance(lock_fd, int)
        descriptor = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)
        return original_execute(report, lock_fd=lock_fd)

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


def test_promotion_lock_waits_for_a_child_surviving_the_parent(
    tmp_path: Path,
) -> None:
    recipient = tmp_path / "recipient"
    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    child: subprocess.Popen[bytes] | None = None
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                (
                    "import fcntl, sys, time\n"
                    "fcntl.flock(int(sys.argv[1]), fcntl.LOCK_EX)\n"
                    "time.sleep(0.4)\n"
                ),
                str(descriptor),
            ],
            pass_fds=(descriptor,),
        )
        os.close(descriptor)
        descriptor = -1

        started = time.monotonic()
        with recipient_promotion._promotion_lock(recipient):
            elapsed = time.monotonic() - started
    finally:
        if descriptor != -1:
            os.close(descriptor)
        if child is not None:
            child.wait(timeout=10)

    assert elapsed >= 0.3
    with recipient_promotion._promotion_lock(recipient):
        pass


def test_iterate_refuses_a_recipient_spelling_that_traverses_the_moved_recipient(
    tmp_path: Path,
) -> None:
    """A '..' through the recipient is refused before any promotion artifact."""
    donor = _write_donor(tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    recipient = work / "site"
    _write_previous_recipient(recipient)
    spelling = work / "site" / ".." / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert (recipient / "quickscale.yml").is_file()
    assert not (work / ".site.previous").exists()
    assert not (work / ".site.stage").exists()
    assert not (work / ".site.promotion.json").exists()
    assert not (work / ".site.promotion.lock").exists()


def test_iterate_defers_a_recipient_that_disappears_during_prelock_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A transient pre-lock disappearance defers to the under-lock check."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    original_iterdir = Path.iterdir
    failed = False

    def transient(path: Path) -> object:
        nonlocal failed
        if path == recipient and not failed:
            failed = True
            raise FileNotFoundError(2, "No such file or directory")
        return original_iterdir(path)

    monkeypatch.setattr(preflight, "_list_directory", transient)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert failed


def test_iterate_refuses_a_symlinked_parent_that_traverses_the_moved_recipient(
    tmp_path: Path,
) -> None:
    """A symlinked parent that passes through the recipient is refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    alias = tmp_path / "via"
    alias.symlink_to(Path("site") / "..")
    spelling = alias / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert (recipient / "quickscale.yml").is_file()
    assert not (tmp_path / ".site.previous").exists()


def test_iterate_accepts_a_stable_dotdot_parent_spelling(tmp_path: Path) -> None:
    """A '..' through an ordinary sibling does not depend on the moved recipient."""
    donor = _write_donor(tmp_path)
    tools = tmp_path / "tools"
    tools.mkdir()
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=tools / ".." / "recipient"
    )

    assert regeneration._preflight_iterate_paths(inputs) is None


def test_iterate_defers_a_recipient_retained_after_prelock_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retention rename after the pre-lock listing defers to the lock."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    original_iterdir = Path.iterdir
    moved = False

    def retain(path: Path) -> object:
        nonlocal moved
        if path == recipient and not moved:
            moved = True
            entries = list(original_iterdir(path))
            recipient.rename(retained)
            return iter(entries)
        return original_iterdir(path)

    monkeypatch.setattr(preflight, "_list_directory", retain)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert moved
    assert retained.is_dir()


def test_iterate_refuses_a_parent_that_traverses_the_retained_recipient(
    tmp_path: Path,
) -> None:
    """A retry spelling that depends on the retained directory is refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    recipient.rename(retained)
    alias = tmp_path / "via"
    alias.symlink_to(Path(".site.previous") / "..")
    spelling = alias / "site"
    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
    )

    assert report.status == "blocked"
    assert any("stable parent path" in b for b in report.blockers), report.blockers
    assert retained.is_dir()


def test_iterate_config_check_is_bound_to_the_enumerated_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipient config is read through the enumerated directory handle."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    config_path = recipient / "quickscale.yml"
    original_is_file = Path.is_file

    def refuse_path_probe(candidate: Path) -> bool:
        if candidate == config_path:
            raise AssertionError("the config probe must use the enumerated handle")
        return original_is_file(candidate)

    monkeypatch.setattr(Path, "is_file", refuse_path_probe)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None


@pytest.mark.parametrize("pause_after_enumeration", [False, True])
def test_iterate_second_run_waits_through_retention_at_enumeration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pause_after_enumeration: bool
) -> None:
    """The second invocation waits through retention at either enumeration edge."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_list = preflight._list_directory
    original_rename = recipient_promotion._rename_path
    original_flock = recipient_promotion._flock
    second_paused = threading.Event()
    retained_event = threading.Event()
    second_contended = threading.Event()
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_list(directory: Path) -> object:
        entries = list(original_list(directory))
        if (
            directory == recipient
            and threading.get_ident() == thread_ids.get("second")
            and not second_paused.is_set()
        ):
            second_paused.set()
            assert retained_event.wait(10)
            if not pause_after_enumeration:
                return original_list(directory)
        return iter(entries)

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retained_event.is_set()
        ):
            assert second_paused.wait(10)
            original_rename(source, destination)
            retained_event.set()
            assert second_contended.wait(10)
            return
        if source == project_dir and threading.get_ident() == thread_ids.get("first"):
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    def observed_flock(descriptor: int, operation: int) -> None:
        if (
            threading.get_ident() == thread_ids.get("second")
            and not second_contended.is_set()
        ):
            try:
                original_flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                second_contended.set()
            else:
                original_flock(descriptor, fcntl.LOCK_UN)
                pytest.fail("the second invocation acquired the lock before contention")
        original_flock(descriptor, operation)

    monkeypatch.setattr(preflight, "_list_directory", observed_list)
    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_flock", observed_flock)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "blocked"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_second_run_waits_at_the_lock_after_retention(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second invocation defers a retained recipient and waits at the lock."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    project_dir = _iterate_stage_dir(recipient) / "run" / "iterate-donor"
    _install_subprocess_stub(monkeypatch, template=template)
    original_rename = recipient_promotion._rename_path
    original_flock = recipient_promotion._flock
    retained_event = threading.Event()
    second_contended = threading.Event()
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retained_event.is_set()
        ):
            original_rename(source, destination)
            retained_event.set()
            assert second_contended.wait(10)
            return
        if source == project_dir and threading.get_ident() == thread_ids.get("first"):
            raise OSError("simulated final-move failure")
        original_rename(source, destination)

    def observed_flock(descriptor: int, operation: int) -> None:
        if (
            threading.get_ident() == thread_ids.get("second")
            and not second_contended.is_set()
        ):
            try:
                original_flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                second_contended.set()
            else:
                original_flock(descriptor, fcntl.LOCK_UN)
                pytest.fail("the second invocation acquired the lock before contention")
        original_flock(descriptor, operation)

    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_flock", observed_flock)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    assert retained_event.wait(30)
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "blocked"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_second_run_defers_a_superseded_recipient_after_publication(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A pre-lock inspection of the old recipient defers after publication."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    template = _generate_project(tmp_path / "template-root", "iterate-donor")
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    (recipient / "prior").mkdir()
    (recipient / "prior" / "config.yml").write_text("previous\n")
    (recipient / "quickscale.yml").unlink()
    (recipient / "quickscale.yml").symlink_to(recipient / "prior" / "config.yml")
    (template / "prior").write_text("new template prior\n")
    retained = _iterate_retained_dir(recipient)
    _install_subprocess_stub(monkeypatch, template=template)
    original_open = preflight._open_directory
    original_rename = recipient_promotion._rename_path
    original_stat = preflight._stat_config_entry
    original_cleanup = recipient_promotion._remove_retained_copy
    second_opened = threading.Event()
    published_renamed = threading.Event()
    second_probed = threading.Event()
    retention_started = threading.Event()
    config_errors: list[BaseException] = []
    thread_ids: dict[str, int] = {}
    reports: dict[str, object] = {}
    errors: list[BaseException] = []

    def observed_open(path: Path, flags: int, *args: object, **kwargs: object) -> int:
        descriptor = original_open(path, flags, *args, **kwargs)
        if (
            path == recipient
            and threading.get_ident() == thread_ids.get("second")
            and not second_opened.is_set()
        ):
            second_opened.set()
            assert published_renamed.wait(30)
        return descriptor

    def observed_rename(source: Path, destination: Path) -> None:
        if (
            source == recipient
            and destination == retained
            and not retention_started.is_set()
        ):
            retention_started.set()
            assert second_opened.wait(30)
            original_rename(source, destination)
            return
        original_rename(source, destination)

    def observed_stat(*args: object, **kwargs: object) -> object:
        try:
            return original_stat(*args, **kwargs)
        except OSError as exc:
            config_errors.append(exc)
            if isinstance(exc, NotADirectoryError):
                second_probed.set()
            raise

    def observed_cleanup(*args: object, **kwargs: object) -> None:
        published_renamed.set()
        assert second_probed.wait(30)
        original_cleanup(*args, **kwargs)

    monkeypatch.setattr(preflight, "_open_directory", observed_open)
    monkeypatch.setattr(preflight, "_stat_config_entry", observed_stat)
    monkeypatch.setattr(recipient_promotion, "_rename_path", observed_rename)
    monkeypatch.setattr(recipient_promotion, "_remove_retained_copy", observed_cleanup)

    def invoke(name: str) -> None:
        thread_ids[name] = threading.get_ident()
        try:
            reports[name] = run_website_migration(
                WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
            )
        except BaseException as exc:  # pragma: no cover - asserted empty below
            errors.append(exc)

    first = threading.Thread(target=invoke, args=("first",))
    first.start()
    second = threading.Thread(target=invoke, args=("second",))
    second.start()
    first.join(timeout=180)
    second.join(timeout=180)

    assert not first.is_alive()
    assert not second.is_alive()
    assert errors == []
    assert reports["first"].status == "ready"  # type: ignore[union-attr]
    assert reports["second"].status == "ready"  # type: ignore[union-attr]
    assert any(isinstance(exc, NotADirectoryError) for exc in config_errors)
    assert not retained.exists()
    assert (recipient / "quickscale.yml").is_file()


def test_iterate_refuses_a_parent_that_traverses_a_staging_creation_root(
    tmp_path: Path,
) -> None:
    """Both writer-produced creation-root spellings are refused."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "site"
    _write_previous_recipient(recipient)
    token = "a" * 32
    for index, name in enumerate(
        (f"..site.stage.init-{token}", f"..site.stage.init-{token}.new")
    ):
        creation_root = tmp_path / name
        creation_root.mkdir()
        alias = tmp_path / f"via-{index}"
        alias.symlink_to(Path(name) / "..")
        spelling = alias / "site"
        report = run_website_migration(
            WebsiteMigrationInput(mode="iterate", donor=donor, recipient=spelling)
        )

        assert report.status == "blocked"
        assert any("stable parent path" in b for b in report.blockers), report.blockers
        assert (recipient / "quickscale.yml").is_file()


def test_iterate_defers_a_config_round_trip_before_a_settled_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A retain/restore around the config probe defers instead of refusing."""
    donor = _write_donor(tmp_path)
    recipient = tmp_path / "recipient"
    _write_previous_recipient(recipient)
    retained = _iterate_retained_dir(recipient)
    original_stat = preflight._stat_config_entry
    moved = False

    def round_trip(*args: object, **kwargs: object) -> object:
        nonlocal moved
        if not moved:
            moved = True
            recipient.rename(retained)
            retained.rename(recipient)
            raise FileNotFoundError(2, "No such file or directory")
        return original_stat(*args, **kwargs)

    monkeypatch.setattr(preflight, "_stat_config_entry", round_trip)
    inputs = WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)

    assert regeneration._preflight_iterate_paths(inputs) is None
    assert moved
    assert (recipient / "quickscale.yml").is_file()
