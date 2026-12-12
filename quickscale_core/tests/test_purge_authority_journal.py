"""The retired file purge journal fails closed on unusable input.

The reader is read-only and only called by the one-shot database import.  An
empty journal is unavailable authority, not an empty purge history, so it must
raise instead of reading as no events.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core._purge_authority_journal import FilesystemPurgeAuthority
from quickscale_core._purge_authority_types import PurgeAuthorityError


def test_empty_journal_raises_instead_of_reading_as_no_events(
    tmp_path: Path,
) -> None:
    """An empty journal is a refusal, not an empty history."""
    (tmp_path / "organization.jsonl").write_text("", encoding="utf-8")
    authority = FilesystemPurgeAuthority(
        base_dir=tmp_path,
        journal_directory=tmp_path,
    )

    with pytest.raises(PurgeAuthorityError, match="is empty"):
        authority.read_pending()
