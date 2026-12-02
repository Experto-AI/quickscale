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
        "finish_restore_attempt": None,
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


def _finish(_attempt: object, _detail: str) -> None:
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


def test_attempt_hook_requires_the_history_pair() -> None:
    """Failed-attempt evidence without a reader and replayer is refused."""
    with pytest.raises(TypeError, match="only with its read and reapply hooks"):
        _registration(finish_restore_attempt=_finish)


def test_attempt_hook_must_be_callable() -> None:
    """The failed-attempt hook accepts only a callable."""
    with pytest.raises(TypeError, match="finisher must be callable"):
        _registration(
            read=_read,
            reapply=_reapply,
            finish_restore_attempt=object(),
        )


def test_approved_hook_set_is_the_public_source_contract() -> None:
    """The registered source exposes exactly the approved lifecycle hooks."""
    from dataclasses import fields

    from quickscale_core.purge_authority import PurgeHistorySource

    hook_fields = tuple(
        field.name for field in fields(PurgeHistorySource) if field.name != "table_name"
    )
    assert hook_fields == registration.APPROVED_PURGE_HISTORY_HOOKS
    assert len(hook_fields) <= 10


def test_each_hook_needs_its_own_implementation() -> None:
    """One callable cannot serve two lifecycle hooks."""
    with pytest.raises(TypeError, match="own implementation"):
        _registration(read=_read, reapply=_reapply, prepare_restore=_read)


def test_hook_set_is_capped_at_ten() -> None:
    """The approved set may never grow past the audit's ten-hook ceiling."""
    with pytest.raises(TypeError, match="more than 10 lifecycle hooks"):
        registration._validate_hook_implementations(
            **{f"hook_{index}": object() for index in range(11)}
        )
