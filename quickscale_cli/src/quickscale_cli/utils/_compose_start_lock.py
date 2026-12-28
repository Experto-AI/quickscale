"""Cross-checkout serialization for apply's Compose startup.

The per-project advisory lock is checkout-scoped.  Two checkouts that resolve
the same Compose project name (for example a copied directory) can both pass
the first-start absence check before either starts, so one can attach the
volumes created by the other.  This lock is keyed by the effective Compose
project name in the local user's cache and serializes startup admission,
attachment and the following migration across that user's checkouts.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
from collections.abc import Iterator, Mapping
import signal
import time
from types import FrameType


def _namespace_path(project_name: str) -> Path:
    digest = hashlib.sha256(project_name.encode("utf-8")).hexdigest()[:16]
    base = Path.home() / ".cache" / "quickscale" / "locks"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"quickscale-compose-{digest}.lock"


class NamespaceBusy(OSError):
    """Another apply holds the namespace or its Docker outcome is uncertain."""


class NamespaceOwnerConflict(OSError):
    """Another checkout claims the same Compose namespace."""


class VerificationTimeout(RuntimeError):
    """A live-target verification exceeded its elapsed-time budget."""


#: Whole-verification budget for a completed-migration resume.
VERIFICATION_BUDGET_SECONDS = 30.0


@contextmanager
def verification_deadline(seconds: float) -> Iterator[None]:
    """Bound one live-target verification while the namespace admission is held.

    The evidence checks run several separately timed Docker and database
    queries.  A short whole-verification budget keeps a slow daemon and an
    unavailable database witness from holding both locks through their
    individual timeouts.  The apply CLI runs on the main thread.
    """

    def _expire(_signum: int, _frame: object) -> None:
        raise VerificationTimeout()

    previous_remaining, previous_interval = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    previous = signal.signal(signal.SIGALRM, _expire)
    if previous_remaining > 0 and previous_remaining < seconds:
        # The caller's deadline is earlier: keep its handler armed so it
        # fires at its own instant inside the scope instead of being
        # postponed until this verification exits. A returning handler
        # resumes this scope's own remaining budget behind it.
        if callable(previous):
            previous_handler = previous

            def _dispatch(signum: int, frame: FrameType | None) -> None:
                previous_handler(signum, frame)
                remaining_inner = seconds - (time.monotonic() - started)
                if remaining_inner > 0:
                    signal.signal(signal.SIGALRM, _expire)
                    signal.setitimer(signal.ITIMER_REAL, remaining_inner)

            signal.signal(signal.SIGALRM, _dispatch)
        else:
            signal.signal(signal.SIGALRM, previous)
        signal.setitimer(signal.ITIMER_REAL, previous_remaining, previous_interval)
    else:
        signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        elapsed = time.monotonic() - started
        signal.signal(signal.SIGALRM, previous)
        if previous_remaining > 0:
            # The caller's timer (for example a test timeout on the same
            # ITIMER_REAL clock) stays effective across this deadline, less
            # the time the verification itself consumed. An outer timer that
            # already fired one-shot during the scope is not rearmed; a
            # periodic outer timer keeps the kernel's own rearm.
            remaining = previous_remaining - elapsed
            if remaining > 0:
                signal.setitimer(signal.ITIMER_REAL, remaining, previous_interval)
            elif previous_interval == 0:
                signal.setitimer(signal.ITIMER_REAL, 0)
        else:
            signal.setitimer(signal.ITIMER_REAL, 0)


def pending_settlement(project_name: str) -> Path | None:
    """Return the namespace's settlement marker while a Docker effect is unproven.

    :func:`record_docker_effect` creates the marker under the namespace lock
    before a Docker mutation and removes it only after the caller observes
    completion.  Apply startup, migration and a volume teardown all use it.  A
    retry that finds it must not rewrite the checkout's mounted inputs, replace
    the recovery evidence that identifies the target, or start another Docker
    operation in the namespace until an operator confirms the earlier Docker
    operations have stopped.
    """
    marker = _namespace_path(project_name).with_suffix(".pending")
    try:
        marker.lstat()
    except FileNotFoundError:
        return None
    return marker


@contextmanager
def first_start_lock(project_name: str, *, blocking: bool = True) -> Iterator[None]:
    """Serialize apply operations under the same local namespace."""
    path = _namespace_path(project_name)
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            flags = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
            fcntl.flock(descriptor, flags)
        except BlockingIOError as error:
            raise NamespaceBusy("Another apply holds the Compose namespace") from error
        marker = path.with_suffix(".pending")
        try:
            marker.lstat()
        except FileNotFoundError:
            pass
        else:
            raise NamespaceBusy(
                f"An earlier apply may still be changing Docker, or an interrupted "
                f"'quickscale down --volumes' may still be finishing a volume "
                f"teardown. Keep {marker} until an operator confirms the earlier "
                "Docker operations have stopped"
            )
        yield
    finally:
        os.close(descriptor)


def _owner_path(project_name: str) -> Path:
    return _namespace_path(project_name).with_suffix(".owner")


def _read_owner(project_name: str) -> tuple[dict | None, str | None]:
    """Return the parsed owner record and a conflict reason when unreadable."""
    path = _owner_path(project_name)
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, None
    except OSError as error:
        return (
            None,
            f"the Compose namespace owner record {path} cannot be read: {error}",
        )
    try:
        record = json.loads(raw)
    except TypeError, json.JSONDecodeError:
        return None, f"the Compose namespace owner record {path} is unreadable"
    if not isinstance(record, dict) or not isinstance(record.get("checkout"), str):
        return None, f"the Compose namespace owner record {path} is incomplete"
    return record, None


def namespace_owner_conflict(project_name: str, project_dir: Path) -> str | None:
    """Return a reason when another checkout claims this Compose namespace.

    The owner record is the durable checkout witness for an established target,
    whose volumes carry only the Compose project and logical-volume labels.
    A missing record is not a conflict by itself; the caller requires an
    independent container witness before claiming an occupied namespace.
    """
    record, reason = _read_owner(project_name)
    if reason is not None:
        return reason
    if record is None:
        return None
    try:
        recorded_dir = Path(record["checkout"]).resolve()
        current_dir = Path(project_dir).resolve()
    except OSError as error:
        return f"the Compose namespace owner record cannot be resolved: {error}"
    if recorded_dir != current_dir:
        return (
            f"the Compose namespace is claimed by the checkout at {recorded_dir}; "
            f"this checkout is {current_dir}"
        )
    return None


def namespace_owner_recorded(project_name: str) -> bool:
    """Return whether a checkout has claimed this Compose namespace."""
    record, _reason = _read_owner(project_name)
    return record is not None


def namespace_owner_database(project_name: str) -> dict | None:
    """Return the database target recorded with the namespace owner."""
    record, _reason = _read_owner(project_name)
    if record is None:
        return None
    database = record.get("database")
    return database if isinstance(database, dict) else None


def namespace_owner_daemon(project_name: str) -> str | None:
    """Return the Docker daemon recorded with the namespace's database target."""
    record, _reason = _read_owner(project_name)
    if record is None:
        return None
    daemon = record.get("daemon")
    return daemon if isinstance(daemon, str) and daemon else None


def claim_namespace_owner(
    project_name: str,
    project_dir: Path,
    *,
    database: Mapping[str, object] | None = None,
    daemon: str | None = None,
    clear_database: bool = False,
) -> None:
    """Record this checkout, its daemon and database target under the held lock.

    A claim without *database* keeps an existing recorded target, so a
    first-provision claim made before startup is completed by the later
    evidence checkpoint instead of erasing it.  *clear_database* retires that
    target after its volumes were removed and the next start creates a new
    cluster.
    """
    path = _owner_path(project_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    existing, _reason = _read_owner(project_name)
    if existing is not None:
        try:
            same_checkout = (
                Path(existing["checkout"]).resolve() == Path(project_dir).resolve()
            )
        except OSError:
            same_checkout = False
        if not same_checkout:
            raise NamespaceOwnerConflict(
                "the Compose namespace is claimed by another checkout"
            )
    recorded_database: Mapping[str, object] | None = database
    recorded_daemon: str | None = daemon
    if clear_database:
        recorded_database = None
        recorded_daemon = None
    elif recorded_database is None and existing is not None:
        previous = existing.get("database")
        if isinstance(previous, Mapping):
            recorded_database = previous
        previous_daemon = existing.get("daemon")
        if isinstance(previous_daemon, str) and previous_daemon:
            recorded_daemon = previous_daemon
    temporary = path.with_name(path.name + ".tmp")
    payload = json.dumps(
        {
            "checkout": str(Path(project_dir).resolve()),
            "daemon": recorded_daemon,
            "database": dict(recorded_database) if recorded_database else None,
        },
        sort_keys=True,
    ).encode("utf-8")
    descriptor = os.open(temporary, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    try:
        try:
            os.write(descriptor, payload)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)
        os.replace(temporary, path)
    except OSError as error:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass
        raise NamespaceOwnerConflict(
            f"Cannot record the Compose namespace owner at {path}: {error}"
        ) from error


def retire_namespace_database(
    project_name: str,
    project_dir: Path,
    *,
    removed_volumes: tuple[str, ...] | list[str] = (),
    expected_database: Mapping[str, object] | None = None,
    expected_daemon: str | None = None,
    bound: bool = False,
    lock_held: bool = False,
) -> None:
    """Clear the recorded database target after its own volume was removed.

    Retirement holds the namespace lock around its check and write, and a
    *bound* retirement also requires the current record to match the daemon and
    database target observed before removal.  A replacement published by an
    admitted startup cannot be cleared by volume name alone or between the
    comparison and the write.  *lock_held* serves a caller that already holds
    the same namespace lock; the flock is not reentrant.
    """
    if lock_held:
        _retire_namespace_database_locked(
            project_name,
            project_dir,
            removed_volumes=removed_volumes,
            expected_database=expected_database,
            expected_daemon=expected_daemon,
            bound=bound,
        )
        return
    try:
        with first_start_lock(project_name):
            _retire_namespace_database_locked(
                project_name,
                project_dir,
                removed_volumes=removed_volumes,
                expected_database=expected_database,
                expected_daemon=expected_daemon,
                bound=bound,
            )
    except OSError:
        # A stale record is still handled by the vacant-reset proof.
        return


def _retire_namespace_database_locked(
    project_name: str,
    project_dir: Path,
    *,
    removed_volumes: tuple[str, ...] | list[str],
    expected_database: Mapping[str, object] | None,
    expected_daemon: str | None,
    bound: bool,
) -> None:
    """Apply one retirement decision while the namespace lock is held."""
    record, _reason = _read_owner(project_name)
    if record is None:
        return
    try:
        same_checkout = (
            Path(record["checkout"]).resolve() == Path(project_dir).resolve()
        )
    except OSError:
        return
    if not same_checkout:
        return
    database = record.get("database")
    if bound:
        recorded_daemon = record.get("daemon")
        current_daemon = (
            recorded_daemon
            if isinstance(recorded_daemon, str) and recorded_daemon
            else None
        )
        current_database = database if isinstance(database, Mapping) else None
        if (
            current_database
            != (dict(expected_database) if expected_database is not None else None)
            or current_daemon != expected_daemon
        ):
            return
    recorded_volume = (
        database.get("storage_volume") if isinstance(database, Mapping) else None
    )
    if isinstance(recorded_volume, str) and recorded_volume not in removed_volumes:
        return
    try:
        claim_namespace_owner(project_name, project_dir, clear_database=True)
    except OSError:
        # A stale record is still handled by the vacant-reset proof.
        return


@contextmanager
def record_docker_effect(project_name: str) -> Iterator[None]:
    """Under the namespace lock, leave evidence if a Docker effect is uncertain.

    A dead client is not proof that its daemon request has finished. Clear
    only on normal return, once the caller has observed successful completion.
    """
    marker = _namespace_path(project_name).with_suffix(".pending")
    descriptor = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    directory = os.open(marker.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
        yield
        marker.unlink()
        os.fsync(directory)
    finally:
        os.close(directory)
