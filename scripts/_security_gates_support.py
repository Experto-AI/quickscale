"""
Shared process, JSON and verified-download support for the security gate facade.

This module owns the gate error types, the fail-closed command runner, the
strict JSON decoder, the temporary-directory registry, the process cleanup
path, the verified release-archive cache, the POSIX advisory-lock helpers and
the safe archive extraction.  Every private sibling resolves those
collaborators here at call time, so a test's seam is the module that defines
the name (decisions.md, Split-Facade Seams).
"""

from __future__ import annotations

import atexit
import hashlib
import json
import os
import shutil
import signal
import stat
import subprocess
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
COMMAND_TIMEOUT = 180.0
DOWNLOAD_CHUNK_SIZE = 1024 * 1024
CACHE_ROOT_ENVIRONMENT = "XDG_CACHE_HOME"
#: Release archives live beside the lock files in the shared user cache.
TOOL_CACHE_PARTS = ("quickscale", "tools")


class GateError(RuntimeError):
    """An expected gate failure, reported as infrastructure exit 2."""


class FindingsError(GateError):
    """The scanner returned findings which were not accountable."""


@dataclass(frozen=True)
class Completed:
    returncode: int
    stdout: str
    stderr: str


_temporary_paths: list[Path] = []
_active_processes: set[subprocess.Popen[str]] = set()
_cleanup_started = False


def _terminate_process_group(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=2)
    except ProcessLookupError, subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=2)
        except ProcessLookupError, subprocess.TimeoutExpired:
            pass


def _cleanup() -> None:
    global _cleanup_started
    if _cleanup_started:
        return
    _cleanup_started = True
    for process in tuple(_active_processes):
        _terminate_process_group(process)
    _active_processes.clear()
    for path in reversed(_temporary_paths):
        shutil.rmtree(path, ignore_errors=True)
    _temporary_paths.clear()


def _signal_handler(signum: int, _frame: Any) -> None:
    _cleanup()
    raise SystemExit(128 + signum)


atexit.register(_cleanup)
for _signal in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(_signal, _signal_handler)


def run_command(
    argv: list[str],
    *,
    cwd: Path | None = None,
    timeout: float = COMMAND_TIMEOUT,
    pass_fds: tuple[int, ...] = (),
) -> Completed:
    """Run a command in its own process group and fail closed on timeout."""
    process: subprocess.Popen[str] | None = None
    try:
        process = subprocess.Popen(
            argv,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
            close_fds=True,
            pass_fds=pass_fds,
        )
        _active_processes.add(process)
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            _terminate_process_group(process)
            raise GateError(f"command timed out after {timeout:g}s: {' '.join(argv)}") from exc
        return Completed(process.returncode, stdout, stderr)
    except OSError as exc:
        raise GateError(f"could not execute {' '.join(argv)}: {exc}") from exc
    finally:
        if process is not None:
            _active_processes.discard(process)


def strict_json(text: str, *, source: str) -> Any:
    """Decode JSON while rejecting duplicate object keys and trailing data."""

    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise GateError(f"duplicate JSON key {key!r} in {source}")
            result[key] = value
        return result

    try:
        return json.loads(text, object_pairs_hook=reject_duplicates)
    except (json.JSONDecodeError, TypeError) as exc:
        raise GateError(f"malformed JSON from {source}: {exc}") from exc


def _new_temp_dir(prefix: str) -> Path:
    path = Path(tempfile.mkdtemp(prefix=prefix))
    _temporary_paths.append(path)
    return path


def user_cache_root() -> Path:
    """Return the user cache root, honoring an absolute ``XDG_CACHE_HOME``."""
    configured = os.environ.get(CACHE_ROOT_ENVIRONMENT, "")
    if configured and Path(configured).is_absolute():
        return Path(configured)
    return Path.home() / ".cache"


def tools_cache_directory(program: str, version: str) -> Path:
    """Return the per-version release-archive cache directory for one tool."""
    return user_cache_root().joinpath(*TOOL_CACHE_PARTS, f"{program}-{version}")


def _require_fcntl() -> Any:
    """Return ``fcntl`` or fail closed on a host without POSIX file locking."""
    try:
        import fcntl
    except ImportError as exc:
        raise GateError(
            "POSIX file locking is unavailable on this host; supported hosts are "
            "Linux and macOS (Windows uses WSL)"
        ) from exc
    return fcntl


def acquire_file_lock(path: Path, *, exclusive: bool) -> int:
    """Acquire a POSIX advisory lock on *path* and return its descriptor."""
    fcntl = _require_fcntl()
    try:
        descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as exc:
        raise GateError(f"could not open the cache lock {path}: {exc}") from exc
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
    except OSError as exc:
        os.close(descriptor)
        raise GateError(f"could not lock {path}: {exc}") from exc
    return descriptor


def convert_file_lock(descriptor: int, *, exclusive: bool) -> None:
    """Change a held advisory lock between shared and exclusive modes."""
    fcntl = _require_fcntl()
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)
    except OSError as exc:
        raise GateError(f"could not change the cache lock mode: {exc}") from exc


def release_file_lock(descriptor: int) -> None:
    """Release an advisory lock by closing its descriptor."""
    os.close(descriptor)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(DOWNLOAD_CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def _verified_archive(path: Path, expected_sha256: str) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    try:
        return _sha256_file(path) == expected_sha256
    except OSError:
        return False


def _download(
    url: str,
    destination: Path,
    *,
    user_agent: str,
    timeout: float = COMMAND_TIMEOUT,
) -> None:
    """Download one pinned release asset over HTTPS."""
    if urlparse(url).scheme != "https":
        raise GateError("scanner acquisition URL must use HTTPS")
    try:
        request = Request(url, headers={"User-Agent": user_agent})
        with (
            urlopen(request, timeout=timeout) as response,
            destination.open("wb") as output,
        ):
            while chunk := response.read(DOWNLOAD_CHUNK_SIZE):
                output.write(chunk)
    except OSError as exc:
        raise GateError(f"scanner download failed: {exc}") from exc


def _remove_abandoned_downloads(cache_directory: Path, archive_name: str) -> None:
    """Remove temporary files an interrupted download left for one archive."""
    prefix = f".{archive_name}."
    try:
        for candidate in cache_directory.iterdir():
            if candidate.name.startswith(prefix) and candidate.name.endswith(".tmp"):
                candidate.unlink()
    except OSError as exc:
        raise GateError(f"could not clear abandoned downloads in {cache_directory}: {exc}") from exc


def acquire_verified_archive(
    *,
    program: str,
    version: str,
    archive_name: str,
    url: str,
    expected_sha256: str,
    user_agent: str,
    timeout: float = COMMAND_TIMEOUT,
) -> Path:
    """Return the checksum-verified cached archive, downloading it on a miss."""
    cache_directory = tools_cache_directory(program, version)
    archive_path = cache_directory / archive_name
    if _verified_archive(archive_path, expected_sha256):
        return archive_path
    try:
        cache_directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise GateError(
            f"could not create the {program} cache directory {cache_directory}: {exc}"
        ) from exc
    lock_descriptor = acquire_file_lock(cache_directory / "download.lock", exclusive=True)
    try:
        # Another gate process may have finished the same download while we
        # waited for the lock, so a stale miss is re-checked before the fetch.
        if _verified_archive(archive_path, expected_sha256):
            return archive_path
        _remove_abandoned_downloads(cache_directory, archive_name)
        temporary_path: Path | None = None
        try:
            descriptor, temporary_name = tempfile.mkstemp(
                dir=cache_directory, prefix=f".{archive_name}.", suffix=".tmp"
            )
            os.close(descriptor)
            temporary_path = Path(temporary_name)
            _download(url, temporary_path, user_agent=user_agent, timeout=timeout)
            digest = _sha256_file(temporary_path)
            if digest != expected_sha256:
                raise GateError(
                    f"{program} archive checksum mismatch: expected {expected_sha256}, got {digest}"
                )
            os.replace(temporary_path, archive_path)
        except OSError as exc:
            raise GateError(
                f"could not write the {program} cache archive {archive_path}: {exc}"
            ) from exc
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink()
                except FileNotFoundError:
                    pass
        return archive_path
    finally:
        release_file_lock(lock_descriptor)


def safe_archive_members(
    archive: tarfile.TarFile, destination: Path, *, program: str
) -> list[tarfile.TarInfo]:
    """Reject symlink, link, non-file, and escaping archive members."""
    safe: list[tarfile.TarInfo] = []
    destination = destination.resolve()
    for member in archive.getmembers():
        if member.issym() or member.islnk() or not member.isfile():
            raise GateError(f"unsafe {program} archive member: {member.name}")
        member_path = (destination / member.name).resolve()
        try:
            member_path.relative_to(destination)
        except ValueError as exc:
            raise GateError(
                f"{program} archive path escapes extraction directory: {member.name}"
            ) from exc
        safe.append(member)
    return safe


def extract_archive_executable(
    archive_path: Path, destination: Path, executable_name: str, *, program: str
) -> Path:
    """Extract one regular executable from a verified archive into *destination*."""
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise GateError(f"could not create the {program} extraction directory: {exc}") from exc
    try:
        with tarfile.open(archive_path, mode="r:gz") as archive:
            for member in safe_archive_members(archive, destination, program=program):
                archive.extract(member, destination)
    except (OSError, tarfile.TarError) as exc:
        raise GateError(f"{program} archive extraction failed: {exc}") from exc
    executable = destination / executable_name
    if not executable.is_file() or executable.is_symlink():
        raise GateError(f"{program} archive did not contain a regular {executable_name} executable")
    try:
        executable.chmod(executable.stat().st_mode | stat.S_IXUSR)
    except OSError as exc:
        raise GateError(f"could not make the {program} executable runnable: {exc}") from exc
    return executable
