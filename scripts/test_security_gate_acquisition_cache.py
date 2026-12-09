"""
Contracts for the shared verified-download cache and the Trivy database cache.

The archive tests prove that a verified release is reused, re-checked on every
use, replaced after corruption or interruption, and keyed by version.  The
Trivy tests prove the shared vulnerability-database cache: one refresh under an
exclusive lock, scans under a shared lock inherited by the scanner child, and
fail-closed refresh errors.  No test reaches the network or a real scanner.
"""

from __future__ import annotations

import fcntl
import hashlib
import io
import json
import os
import select
import subprocess
import sys
import tarfile
import threading
import time
from pathlib import Path

import _security_gates_probes as probes
import _security_gates_support as support
import _security_gates_trivy as trivy_module
import pytest

PROGRAM = "probe"
VERSION = "1.0.0"
ARCHIVE_NAME = "probe_1.0.0_linux_amd64.tar.gz"
USER_AGENT = "quickscale-test-gate/1"


@pytest.fixture(autouse=True)
def _isolated_cache(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Keep every cache write inside the test's temporary directory."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def _archive_bytes(member_name: str = PROGRAM, content: bytes = b"#!/bin/sh\n") -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        member = tarfile.TarInfo(member_name)
        member.size = len(content)
        member.mode = 0o755
        archive.addfile(member, io.BytesIO(content))
    return buffer.getvalue()


def _acquire(payload: bytes, *, version: str = VERSION, archive_name: str = ARCHIVE_NAME) -> Path:
    return support.acquire_verified_archive(
        program=PROGRAM,
        version=version,
        archive_name=archive_name,
        url=f"https://example.invalid/{archive_name}",
        expected_sha256=hashlib.sha256(payload).hexdigest(),
        user_agent=USER_AGENT,
    )


@pytest.mark.parametrize("configured", [None, "", "relative-cache", "~/literal-tilde"])
def test_cache_root_falls_back_unless_the_override_is_absolute(
    monkeypatch: pytest.MonkeyPatch, configured: str | None
) -> None:
    """A missing, empty, relative or literal-tilde override selects ~/.cache."""
    if configured is None:
        monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CACHE_HOME", configured)
    assert support.user_cache_root() == Path.home() / ".cache"


def test_cache_root_honors_an_absolute_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An absolute override is used exactly as given."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert support.user_cache_root() == tmp_path


def test_warm_archive_cache_skips_the_download(monkeypatch: pytest.MonkeyPatch) -> None:
    """A verified cached archive is reused without touching the network."""
    payload = _archive_bytes()
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    cache.mkdir(parents=True)
    (cache / ARCHIVE_NAME).write_bytes(payload)
    monkeypatch.setattr(support, "_download", lambda *_args, **_kwargs: pytest.fail("downloaded"))
    assert _acquire(payload) == cache / ARCHIVE_NAME


def test_corrupted_cached_archive_is_refused_and_replaced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cached archive that fails the pinned digest is downloaded again."""
    payload = _archive_bytes()
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    cache.mkdir(parents=True)
    (cache / ARCHIVE_NAME).write_bytes(b"corrupted")
    downloads: list[str] = []

    def _download(url: str, destination: Path, **_kwargs: object) -> None:
        downloads.append(url)
        destination.write_bytes(payload)

    monkeypatch.setattr(support, "_download", _download)
    archive = _acquire(payload)
    assert archive.read_bytes() == payload
    assert len(downloads) == 1


def test_archive_is_reverified_on_every_use(monkeypatch: pytest.MonkeyPatch) -> None:
    """A cached archive is never trusted: use re-reads its pinned digest."""
    payload = _archive_bytes()
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    cache.mkdir(parents=True)
    (cache / ARCHIVE_NAME).write_bytes(payload)
    _acquire(payload)
    (cache / ARCHIVE_NAME).write_bytes(b"tampered")
    monkeypatch.setattr(
        support,
        "_download",
        lambda _url, destination, **_kwargs: destination.write_bytes(b"tampered"),
    )
    with pytest.raises(support.GateError, match="checksum mismatch"):
        _acquire(payload)


def test_abandoned_partial_download_is_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A temporary file left by an interrupted run does not survive a retry."""
    payload = _archive_bytes()
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    cache.mkdir(parents=True)
    abandoned = cache / f".{ARCHIVE_NAME}.abandoned.tmp"
    abandoned.write_bytes(b"partial")
    monkeypatch.setattr(
        support,
        "_download",
        lambda _url, destination, **_kwargs: destination.write_bytes(payload),
    )
    assert _acquire(payload).read_bytes() == payload
    assert not abandoned.exists()


def test_checksum_mismatch_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A downloaded archive that fails its pin never becomes the cached archive."""
    payload = _archive_bytes()
    monkeypatch.setattr(
        support,
        "_download",
        lambda _url, destination, **_kwargs: destination.write_bytes(b"tampered"),
    )
    with pytest.raises(support.GateError, match="checksum mismatch"):
        _acquire(payload)
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    assert not (cache / ARCHIVE_NAME).exists()
    assert sorted(cache.glob("*.tmp")) == []


def test_interrupted_download_then_rerun_publishes(monkeypatch: pytest.MonkeyPatch) -> None:
    """A mid-write failure fails closed and the next run publishes the archive."""
    payload = _archive_bytes()

    def _interrupted(_url: str, destination: Path, **_kwargs: object) -> None:
        destination.write_bytes(b"partial")
        raise OSError("connection reset")

    monkeypatch.setattr(support, "_download", _interrupted)
    with pytest.raises(support.GateError, match="could not write the probe cache archive"):
        _acquire(payload)
    monkeypatch.setattr(
        support,
        "_download",
        lambda _url, destination, **_kwargs: destination.write_bytes(payload),
    )
    assert _acquire(payload).read_bytes() == payload
    cache = support.tools_cache_directory(PROGRAM, VERSION)
    assert sorted(cache.glob("*.tmp")) == []


def test_cache_is_keyed_by_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """Two versions share no archive even under the same program name."""
    first = _archive_bytes(content=b"first")
    second = _archive_bytes(content=b"second")
    payloads = {"probe_1.0.0.tar.gz": first, "probe_2.0.0.tar.gz": second}
    monkeypatch.setattr(
        support,
        "_download",
        lambda url, destination, **_kwargs: destination.write_bytes(
            payloads[url.rsplit("/", 1)[-1]]
        ),
    )
    first_path = _acquire(first, archive_name="probe_1.0.0.tar.gz")
    second_path = _acquire(second, version="2.0.0", archive_name="probe_2.0.0.tar.gz")
    assert first_path.parent != second_path.parent
    assert first_path.read_bytes() == first
    assert second_path.read_bytes() == second


def test_extraction_rejects_archive_traversal(tmp_path: Path) -> None:
    """Archives may not write outside their extraction directory."""
    archive = tarfile.open(fileobj=io.BytesIO(), mode="w")
    member = tarfile.TarInfo("../../outside")
    member.size = 1
    archive.addfile(member, io.BytesIO(b"x"))
    try:
        with pytest.raises(support.GateError, match="escapes extraction directory"):
            support.safe_archive_members(archive, tmp_path, program=PROGRAM)
    finally:
        archive.close()


def test_extraction_rejects_symlink_members(tmp_path: Path) -> None:
    """Archives may not install symlink members."""
    archive = tarfile.open(fileobj=io.BytesIO(), mode="w")
    archive.addfile(tarfile.TarInfo(PROGRAM))
    member = tarfile.TarInfo("link")
    member.type = tarfile.SYMTYPE
    member.linkname = "/etc/passwd"
    archive.addfile(member)
    try:
        with pytest.raises(support.GateError, match="unsafe probe archive member"):
            support.safe_archive_members(archive, tmp_path, program=PROGRAM)
    finally:
        archive.close()


def test_extraction_returns_a_regular_executable(tmp_path: Path) -> None:
    """A safe archive member becomes an executable file in the target directory."""
    archive_path = tmp_path / ARCHIVE_NAME
    archive_path.write_bytes(_archive_bytes())
    executable = support.extract_archive_executable(
        archive_path, tmp_path / "extract", PROGRAM, program=PROGRAM
    )
    assert executable.read_bytes() == b"#!/bin/sh\n"
    assert executable.stat().st_mode & 0o100


def test_extraction_requires_the_named_executable(tmp_path: Path) -> None:
    """An archive without the expected regular executable fails closed."""
    archive_path = tmp_path / ARCHIVE_NAME
    archive_path.write_bytes(_archive_bytes(member_name="other"))
    with pytest.raises(support.GateError, match="did not contain a regular probe executable"):
        support.extract_archive_executable(
            archive_path, tmp_path / "extract", PROGRAM, program=PROGRAM
        )


def _prime_database(*, fresh: bool = True) -> Path:
    """Create a database and marker; a stale marker forces a refresh."""
    cache = trivy_module._database_cache_directory()
    (cache / "db").mkdir(parents=True, exist_ok=True)
    (cache / "db" / "trivy.db").write_bytes(b"database")
    marker = cache / trivy_module.DATABASE_MARKER_NAME
    marker.touch()
    if not fresh:
        stale = time.time() - trivy_module.DATABASE_FRESHNESS_SECONDS - 60
        os.utime(marker, (stale, stale))
    return cache


def _completed(returncode: int = 0, stdout: str = "{}", stderr: str = "") -> support.Completed:
    return support.Completed(returncode, stdout, stderr)


def _recording_runner(commands: list[list[str]]) -> object:
    def _run(argv: list[str], **_kwargs: object) -> support.Completed:
        commands.append(list(argv))
        return _completed()

    return _run


def _flag_value(command: list[str], flag: str) -> str:
    return command[command.index(flag) + 1]


def test_fresh_database_skips_refresh_and_carries_the_shared_flags(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fresh marker runs the scan directly with the shared cache directory."""
    cache = _prime_database()
    commands: list[list[str]] = []
    monkeypatch.setattr(support, "run_command", _recording_runner(commands))
    trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert len(commands) == 1
    command = commands[0]
    assert command[:2] == ["trivy", "fs"]
    assert "--download-db-only" not in command
    assert _flag_value(command, "--cache-dir") == str(cache)
    for flag in ("--skip-db-update", "--skip-version-check", "--disable-telemetry"):
        assert flag in command


def test_stale_database_refreshes_once_then_scans(monkeypatch: pytest.MonkeyPatch) -> None:
    """One stale caller downloads the database and rewrites the marker."""
    cache = _prime_database(fresh=False)
    commands: list[list[str]] = []
    monkeypatch.setattr(support, "run_command", _recording_runner(commands))
    trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert len(commands) == 2
    assert "--download-db-only" in commands[0]
    assert _flag_value(commands[0], "--cache-dir") == str(cache)
    assert "--download-db-only" not in commands[1]
    marker = cache / trivy_module.DATABASE_MARKER_NAME
    assert time.time() - marker.stat().st_mtime < 5


def test_refresh_failure_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed refresh never lets the gate scan on an unproved database."""
    cache = _prime_database(fresh=False)

    def _fail(_argv: list[str], **_kwargs: object) -> support.Completed:
        return _completed(2, "", "network down")

    monkeypatch.setattr(support, "run_command", _fail)
    with pytest.raises(support.GateError, match="Trivy database refresh failed"):
        trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert not (cache / trivy_module.DATABASE_MARKER_NAME).exists()


def test_rerun_after_interrupted_refresh_refreshes_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An interrupted refresh leaves no marker, so the next run refreshes again."""
    _prime_database(fresh=False)
    monkeypatch.setattr(
        support,
        "run_command",
        lambda _argv, **_kwargs: _completed(2, "", "interrupted"),
    )
    with pytest.raises(support.GateError, match="Trivy database refresh failed"):
        trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    commands: list[list[str]] = []
    monkeypatch.setattr(support, "run_command", _recording_runner(commands))
    trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert "--download-db-only" in commands[0]


def test_rerun_after_interrupted_refresh_recreates_a_missing_database(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A first refresh that left no database is downloaded and marked on retry."""
    cache = trivy_module._database_cache_directory()
    cache.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        support,
        "run_command",
        lambda _argv, **_kwargs: _completed(2, "", "interrupted"),
    )
    with pytest.raises(support.GateError, match="Trivy database refresh failed"):
        trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert not (cache / trivy_module.DATABASE_MARKER_NAME).exists()
    assert not (cache / "db" / "trivy.db").exists()
    commands: list[list[str]] = []
    scan_saw_published_database: list[bool] = []

    def _refresh(argv: list[str], **_kwargs: object) -> support.Completed:
        commands.append(list(argv))
        if "--download-db-only" in argv:
            (cache / "db").mkdir(parents=True, exist_ok=True)
            (cache / "db" / "trivy.db").write_bytes(b"database")
        else:
            scan_saw_published_database.append(
                (cache / "db" / "trivy.db").exists()
                and (cache / trivy_module.DATABASE_MARKER_NAME).exists()
            )
        return _completed()

    monkeypatch.setattr(support, "run_command", _refresh)
    trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
    assert len(commands) == 2
    assert "--download-db-only" in commands[0]
    assert "--download-db-only" not in commands[1]
    assert scan_saw_published_database == [True]
    assert (cache / "db" / "trivy.db").exists()
    assert (cache / trivy_module.DATABASE_MARKER_NAME).exists()


def test_two_stale_callers_share_one_completed_refresh(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent stale callers complete exactly one database refresh."""
    _prime_database(fresh=False)
    refreshes: list[list[str]] = []
    refresh_lock = threading.Lock()

    def _run(argv: list[str], **_kwargs: object) -> support.Completed:
        if "--download-db-only" in argv:
            with refresh_lock:
                refreshes.append(list(argv))
            time.sleep(0.2)
        return _completed()

    monkeypatch.setattr(support, "run_command", _run)
    errors: list[BaseException] = []

    def _scan() -> None:
        try:
            trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
        except BaseException as exc:  # pragma: no cover - failure capture
            errors.append(exc)

    threads = [threading.Thread(target=_scan) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert len(refreshes) == 1


def test_held_shared_lock_blocks_a_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scan holding the shared lock keeps a second caller from refreshing."""
    cache = _prime_database(fresh=False)
    holder = support.acquire_file_lock(cache / trivy_module.DATABASE_LOCK_NAME, exclusive=False)
    commands: list[list[str]] = []
    monkeypatch.setattr(support, "run_command", _recording_runner(commands))
    finished = threading.Event()

    def _scan() -> None:
        trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
        finished.set()

    thread = threading.Thread(target=_scan)
    thread.start()
    try:
        assert not finished.wait(0.5)
        assert commands == []
    finally:
        support.release_file_lock(holder)
    assert finished.wait(10)
    thread.join(timeout=10)
    assert any("--download-db-only" in command for command in commands)


def test_held_refresh_lock_blocks_a_scan(monkeypatch: pytest.MonkeyPatch) -> None:
    """A refresh holding the exclusive lock keeps a scan from starting."""
    cache = _prime_database()
    holder = support.acquire_file_lock(cache / trivy_module.DATABASE_LOCK_NAME, exclusive=True)
    commands: list[list[str]] = []
    monkeypatch.setattr(support, "run_command", _recording_runner(commands))
    finished = threading.Event()

    def _scan() -> None:
        trivy_module.run_vulnerability_scan(Path("trivy"), ["--offline-scan", "poetry.lock"])
        finished.set()

    thread = threading.Thread(target=_scan)
    thread.start()
    try:
        assert not finished.wait(0.5)
        assert commands == []
    finally:
        support.release_file_lock(holder)
    assert finished.wait(10)
    thread.join(timeout=10)
    assert len(commands) == 1


_FAKE_TRIVY_SCRIPT = """#!{interpreter}
import os
import sys
import time
from pathlib import Path

def _scanner_exited(fifo):
    try:
        descriptor = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return True
    try:
        try:
            data = os.read(descriptor, 1)
        except BlockingIOError:
            return False
        return data == b""
    finally:
        os.close(descriptor)


role = os.environ["QS_FAKE_ROLE"]
release = Path(os.environ["QS_FAKE_RELEASE"])
events = Path(os.environ["QS_EVENTS"])
download = "--download-db-only" in sys.argv
kind = "refresh" if download else "scan"
suffix = ""
if role == "contender" and download:
    suffix = "-dead" if _scanner_exited(os.environ["QS_EXIT_FIFO"]) else "-alive"
with events.open("a", encoding="utf-8") as stream:
    stream.write(f"{{role}}-{{kind}}{{suffix}}" + chr(10))
if role == "first":
    _witness = os.open(os.environ["QS_EXIT_FIFO"], os.O_WRONLY)
    ready = Path(os.environ["QS_FAKE_READY"])
    temporary = ready.with_name(ready.name + "." + str(os.getpid()))
    temporary.write_text(kind)
    os.replace(temporary, ready)
    while not release.exists():
        time.sleep(0.05)
    time.sleep(float(os.environ["QS_HOLD_SECONDS"]))
if download:
    cache = Path(sys.argv[sys.argv.index("--cache-dir") + 1])
    (cache / "db").mkdir(parents=True, exist_ok=True)
    (cache / "db" / "trivy.db").write_bytes(b"database")
else:
    sys.stdout.write("{{}}")
"""

_GATE_SCRIPT = """
import sys
from pathlib import Path

sys.path.insert(0, {scripts_dir!r})
import _security_gates_trivy as trivy

trivy.run_vulnerability_scan(Path(sys.argv[1]), ["--offline-scan", "poetry.lock"])
"""

_CONTENDER_SCRIPT = """
import os
import sys
from pathlib import Path

sys.path.insert(0, {scripts_dir!r})
import _security_gates_support as support
import _security_gates_trivy as trivy

events = Path(os.environ["QS_EVENTS"])
real_acquire = support.acquire_file_lock


def _record_lock(path, *, exclusive):
    with events.open("a", encoding="utf-8") as stream:
        stream.write("contender-at-lock" + chr(10))
    return real_acquire(path, exclusive=exclusive)


support.acquire_file_lock = _record_lock
trivy.run_vulnerability_scan(Path(sys.argv[1]), ["--offline-scan", "poetry.lock"])
"""


def _wait_for_text(path: Path, expected: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while True:
        try:
            if path.read_text(encoding="utf-8") == expected:
                return
        except OSError:
            pass
        if time.time() > deadline:
            raise AssertionError(f"timed out waiting for {expected!r} in {path}")
        time.sleep(0.02)


def _start_gate(
    gate_script: Path,
    fake_trivy: Path,
    *,
    role: str,
    ready: Path,
    release: Path,
    events: Path,
    exit_fifo: Path,
    hold_seconds: float = 0.0,
) -> subprocess.Popen[bytes]:
    environment = {
        **os.environ,
        "QS_FAKE_ROLE": role,
        "QS_FAKE_READY": str(ready),
        "QS_FAKE_RELEASE": str(release),
        "QS_EVENTS": str(events),
        "QS_EXIT_FIFO": str(exit_fifo),
        "QS_HOLD_SECONDS": str(hold_seconds),
    }
    return subprocess.Popen(
        [sys.executable, str(gate_script), str(fake_trivy)],
        env=environment,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _wait_for_event(events: Path, name: str, timeout: float = 10.0) -> None:
    deadline = time.time() + timeout
    while time.time() <= deadline:
        if events.exists() and name in events.read_text(encoding="utf-8").splitlines():
            return
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for the {name} event")


def _scanner_exited(fifo: Path) -> bool:
    """Return whether the FIFO's writer closed, independent of process reaping."""
    try:
        descriptor = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return True
    try:
        try:
            data = os.read(descriptor, 1)
        except BlockingIOError:
            return False
        return data == b""
    finally:
        os.close(descriptor)


def test_exit_witness_distinguishes_exit_from_reaping(tmp_path: Path) -> None:
    """A zombie scanner counts as exited: the witness reads EOF, not a live PID."""
    fifo = tmp_path / "witness.fifo"
    os.mkfifo(fifo)
    reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    pid = os.fork()
    if pid == 0:  # pragma: no cover - child process
        descriptor = os.open(fifo, os.O_WRONLY)
        os.write(descriptor, b"x")
        os._exit(0)
    try:
        readable, _, _ = select.select([reader], [], [], 10)
        assert readable, "the child never opened the FIFO writer"
        assert os.read(reader, 1) == b"x"
        deadline = time.time() + 10
        while True:
            status = os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT)
            if status is not None:
                break
            if time.time() > deadline:
                raise AssertionError("the child never became a waitable exited process")
            time.sleep(0.01)
        # The child is waitable and unreaped here; the witness must already say
        # exited, and the PID must still exist until the cleanup wait reaps it.
        assert _scanner_exited(fifo)
        os.kill(pid, 0)
    finally:
        os.waitpid(pid, 0)
        os.close(reader)


@pytest.mark.parametrize("mode", ["scan", "refresh"])
def test_gate_parent_death_keeps_the_lock_held_by_the_scanner_child(
    tmp_path: Path, mode: str
) -> None:
    """A killed gate leaves its lock to its child; a contender waits for its exit."""
    _prime_database(fresh=mode == "scan")
    cache = trivy_module._database_cache_directory()
    lock_path = cache / trivy_module.DATABASE_LOCK_NAME
    ready = tmp_path / "ready"
    release = tmp_path / "release"
    events = tmp_path / "events.log"
    fifo = tmp_path / "scanner-exit.fifo"
    os.mkfifo(fifo)
    reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    fake_trivy = tmp_path / "fake-trivy"
    fake_trivy.write_text(_FAKE_TRIVY_SCRIPT.format(interpreter=sys.executable), encoding="utf-8")
    fake_trivy.chmod(0o755)
    scripts_dir = Path(trivy_module.__file__).resolve().parent
    gate_script = tmp_path / "gate.py"
    gate_script.write_text(_GATE_SCRIPT.format(scripts_dir=str(scripts_dir)), encoding="utf-8")
    contender_script = tmp_path / "contender.py"
    contender_script.write_text(
        _CONTENDER_SCRIPT.format(scripts_dir=str(scripts_dir)), encoding="utf-8"
    )
    gate = _start_gate(
        gate_script,
        fake_trivy,
        role="first",
        ready=ready,
        release=release,
        events=events,
        exit_fifo=fifo,
        hold_seconds=2.0,
    )
    contender: subprocess.Popen[bytes] | None = None
    try:
        _wait_for_text(ready, mode)
        gate.kill()
        gate.wait(timeout=10)
        descriptor = os.open(lock_path, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(descriptor)
        if mode == "scan":
            (cache / trivy_module.DATABASE_MARKER_NAME).unlink()
        contender = _start_gate(
            contender_script,
            fake_trivy,
            role="contender",
            ready=ready,
            release=release,
            events=events,
            exit_fifo=fifo,
        )
        # The contender has reached the production lock call before the scanner
        # is allowed to finish, and the scanner still holds its exit witness.
        _wait_for_event(events, "contender-at-lock")
        assert contender.poll() is None
        assert not _scanner_exited(fifo)
        release.write_text("release", encoding="utf-8")
        assert contender.wait(timeout=20) == 0
        # The fake scanner records the first scanner's state at the instant the
        # refresh starts, so a delayed observer cannot change the verdict.
        lines = events.read_text(encoding="utf-8").splitlines()
        assert "contender-refresh-dead" in lines
        refresh_index = lines.index("contender-refresh-dead")
        assert any(line == "contender-scan" for line in lines[refresh_index + 1 :])
    finally:
        release.write_text("release", encoding="utf-8")
        if gate.poll() is None:
            gate.kill()
            gate.wait(timeout=10)
        if contender is not None and contender.poll() is None:
            contender.kill()
            contender.wait(timeout=10)
        os.close(reader)


def test_misconfig_command_carries_the_shared_cache_without_a_database_update() -> None:
    """The config scan keeps its embedded checks and takes the shared cache."""
    command = trivy_module._misconfig_command(Path("trivy"), Path("Dockerfile"))
    assert command[:2] == ["trivy", "config"]
    assert _flag_value(command, "--cache-dir") == str(trivy_module._database_cache_directory())
    for flag in ("--skip-check-update", "--skip-version-check", "--disable-telemetry"):
        assert flag in command
    assert "--skip-db-update" not in command


def test_probe_vulnerability_scan_uses_the_locked_runner(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The negative-probe vulnerability scan goes through the shared cache runner."""
    report = {
        "Results": [
            {
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": "CVE-0000-0000",
                        "PkgName": "probe-package",
                        "InstalledVersion": "1.0.0",
                    }
                ]
            }
        ]
    }
    calls: list[tuple[Path, list[str], Path | None]] = []

    def _scan(trivy: Path, arguments: list[str], *, cwd: Path | None = None) -> support.Completed:
        calls.append((trivy, list(arguments), cwd))
        return _completed(1, json.dumps(report), "")

    monkeypatch.setattr(trivy_module, "run_vulnerability_scan", _scan)
    probe_dir = tmp_path / "probe"
    probe_dir.mkdir()
    probes._run_trivy_probe(
        Path("trivy"),
        probe_dir,
        {
            "advisory": "CVE-0000-0000",
            "package": "probe-package",
            "version": "1.0.0",
        },
    )
    assert len(calls) == 1
    _trivy, arguments, cwd = calls[0]
    assert arguments[:2] == ["--scanners", "vuln"]
    assert "--offline-scan" in arguments
    assert cwd == probe_dir
