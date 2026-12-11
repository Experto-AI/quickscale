"""Validation tests for the purge-history registration contract.

A malformed declaration must fail at registration, before a dump exclusion or
marker hook can exist that does not match the table it is meant to protect.
"""

from __future__ import annotations

import uuid

import pytest

import quickscale_core._purge_authority_registration as registration


def _registration(**overrides: object) -> str:
    values: dict[str, object] = {
        "read": None,
        "reapply": None,
        "prepare_restore": None,
        "mark_replay_pending": None,
        "clear_replay_pending": None,
        "begin_restore_attempt": None,
        "finish_restore_attempt": None,
        "complete_restore_attempt": None,
        "mark_on_lease": None,
        "clear_on_lease": None,
    }
    values.update(overrides)
    return registration._validated_purge_history_registration(
        "history",
        **values,  # type: ignore[arg-type]
    )


def _read() -> tuple[object, ...]:
    return ()


def _reapply(_records: object) -> None:
    return None


def _marker(_records: object) -> None:
    return None


def _clearer(_token: object, _attempt_id: uuid.UUID | None) -> None:
    return None


def _begin(_attempt: object) -> None:
    return None


def _finish(_attempt: object, _detail: str) -> None:
    return None


def _complete(_attempt: object) -> None:
    return None


def _mark_on_lease(_cursor: object, _attempt: object) -> object:
    return object()


def _clear_on_lease(_cursor: object, _token: object, _attempt_id: uuid.UUID) -> None:
    return None


def test_restore_preparer_must_be_callable() -> None:
    """A non-callable preparer is refused before any restore can run it."""
    with pytest.raises(TypeError, match="restore preparer must be callable"):
        _registration(prepare_restore=object())


def test_lease_hooks_require_the_complete_marker_pair() -> None:
    """A lease hook without its paired marker hooks cannot be finalized."""
    with pytest.raises(TypeError, match="lease-bound restore hooks require"):
        _registration(mark_on_lease=_mark_on_lease)
    with pytest.raises(TypeError, match="lease-bound restore hooks require"):
        _registration(
            read=_read,
            reapply=_reapply,
            mark_replay_pending=_marker,
            clear_replay_pending=_clearer,
            mark_on_lease=_mark_on_lease,
        )


def test_lease_hooks_must_accept_the_lease_call_shape() -> None:
    """A lease hook whose signature cannot bind the host's call is refused."""
    with pytest.raises(TypeError, match="invalid signature"):
        _registration(
            read=_read,
            reapply=_reapply,
            mark_replay_pending=_marker,
            clear_replay_pending=_clearer,
            mark_on_lease=lambda _only_one: None,
            clear_on_lease=_clear_on_lease,
        )
    with pytest.raises(TypeError, match="invalid signature"):
        _registration(
            read=_read,
            reapply=_reapply,
            mark_replay_pending=_marker,
            clear_replay_pending=_clearer,
            mark_on_lease=_mark_on_lease,
            clear_on_lease=lambda _cursor: None,
        )


def test_source_hooks_must_be_callable() -> None:
    """The reader and replayer pair accepts only callables."""
    with pytest.raises(TypeError, match="reader must be callable"):
        _registration(read=object(), reapply=_reapply)
    with pytest.raises(TypeError, match="replayer must be callable"):
        _registration(read=_read, reapply=object())


def test_marker_hooks_must_be_callable() -> None:
    """The marker pair accepts only callables."""
    with pytest.raises(TypeError, match="marker must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            mark_replay_pending=object(),
            clear_replay_pending=_clearer,
        )
    with pytest.raises(TypeError, match="clearer must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            mark_replay_pending=_marker,
            clear_replay_pending=object(),
        )


def test_clearer_with_an_unreadable_signature_is_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unreadable signature is left to fail when the host calls it."""

    def unreadable(*_args: object, **_kwargs: object) -> None:
        return None

    monkeypatch.setattr(
        registration.inspect,
        "signature",
        lambda _callback: (_ for _ in ()).throw(ValueError("unreadable")),
    )

    normalized = _registration(
        read=_read,
        reapply=_reapply,
        mark_replay_pending=_marker,
        clear_replay_pending=unreadable,
    )

    assert normalized == "history"


def test_attempt_hooks_require_their_pair() -> None:
    """A begin hook without a finisher is a partial evidence declaration."""
    with pytest.raises(TypeError, match="both restore-attempt hooks"):
        _registration(read=_read, reapply=_reapply, begin_restore_attempt=_begin)


def test_attempt_hooks_require_the_history_pair() -> None:
    """Attempt evidence without a reader and replayer is refused."""
    with pytest.raises(TypeError, match="only with its read and reapply hooks"):
        _registration(
            begin_restore_attempt=_begin,
            finish_restore_attempt=_finish,
        )


def test_attempt_evidence_hooks_must_be_callable() -> None:
    """Each attempt hook accepts only a callable."""
    with pytest.raises(TypeError, match="recorder must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            begin_restore_attempt=object(),
            finish_restore_attempt=_finish,
        )
    with pytest.raises(TypeError, match="finisher must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            begin_restore_attempt=_begin,
            finish_restore_attempt=object(),
        )


def test_completion_hook_requires_its_begin_hook() -> None:
    """A completion without a begin hook has no attempt to complete."""
    with pytest.raises(TypeError, match="only with its begin hook"):
        _registration(
            read=_read,
            reapply=_reapply,
            complete_restore_attempt=_complete,
        )


def test_completion_hook_must_be_callable() -> None:
    """A completion hook accepts only a callable."""
    with pytest.raises(TypeError, match="completion must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            begin_restore_attempt=_begin,
            finish_restore_attempt=_finish,
            complete_restore_attempt=object(),
        )
