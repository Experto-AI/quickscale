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
import os
from pathlib import Path
from collections.abc import Iterator
import signal


def _namespace_path(project_name: str) -> Path:
    digest = hashlib.sha256(project_name.encode("utf-8")).hexdigest()[:16]
    base = Path.home() / ".cache" / "quickscale" / "locks"
    base.mkdir(parents=True, exist_ok=True)
    return base / f"quickscale-compose-{digest}.lock"


class NamespaceBusy(OSError):
    """Another apply holds the namespace or its Docker outcome is uncertain."""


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

    previous = signal.signal(signal.SIGALRM, _expire)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def pending_settlement(project_name: str) -> Path | None:
    """Return the namespace's settlement marker while a Docker effect is unproven.

    :func:`record_docker_effect` creates the marker under the namespace lock
    before a Docker mutation and removes it only after the caller observes
    completion.  A retry that finds it must not rewrite the checkout's mounted
    inputs or replace the recovery evidence that identifies the target until
    an operator confirms the earlier Docker operations have stopped.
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
                f"An earlier apply may still be changing Docker. Keep {marker} "
                "until an operator confirms the earlier Docker operations have stopped"
            )
        yield
    finally:
        os.close(descriptor)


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
