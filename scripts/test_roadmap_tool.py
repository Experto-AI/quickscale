"""
Controls for the roadmap tool and the live roadmap schedule.

These replace the controls that lived in
``quickscale_core/tests/test_roadmap_consistency.py``. Synthetic IDs keep the
structural controls independent of the live backlog.
"""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import roadmap_tool as tool

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "docs/technical/roadmap.md"
NOW = datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
_STATES_HEADER = "| " + " | ".join(tool.STATE_COLUMNS) + " |"

ROADMAP_TEXT = f"""# Roadmap

| Ticket | Delivery | Track | Depends on | Release requirement |
| --- | --- | --- | --- | --- |
| QST900 | First delivery | 1 | — | Required |
| QST901 | Second delivery | 2 | QST900 | Required |
| QST902 | Third delivery | 2 | — | Optional |
| QST903 | Later delivery | 1 | QST901 | Optional |

### Track board

| Track | Before migration | Before publication | After release |
| --- | --- | --- | --- |
| 1 | — | QST900 | — |
| 2 | — | QST901 → QST902 | — |
| 3 | — | — | — |
| 4 | — | — | — |

```text
Track 1: — ► QST900 ► —
Track 2: — ► QST901 → QST902 ► —
Track 3: — ► — ► —
Track 4: — ► — ► —
Next ready work: QST900 (Track 1), QST901 (Track 2)
```

{_STATES_HEADER}
| --- | --- | --- | --- | --- | --- | --- |
| 1 | QST900 | yes: no open dependency | — | — | — | — |
| 2 | QST901 | yes: no open dependency | — | — | — | — |
| 3 | — | no queued work | — | — | — | — |
| 4 | — | no queued work | — | — | — | — |

- [x] **QST899 — Earlier delivery**
- [ ] **QST900 — First delivery**
  Before publication. **Files** `shared.py`.
- [ ] **QST901 — Second delivery**
  Before publication. **Ownership** `shared.py` and `other.py`.
- [ ] **QST902 — Third delivery**
  Before publication. **Files** `other.py`.
- [ ] **QST903 — Later delivery**
  After release. **Files** the docs and tests.
"""


def test_roadmap_schedule() -> None:
    tool.validate(ROADMAP.read_text())


def test_live_roadmap_parses() -> None:
    roadmap = tool.parse(ROADMAP.read_text())
    assert tuple(sorted(roadmap.open_ids)) == tuple(sorted(roadmap.rows))


def test_docs_index_links_to_roadmap() -> None:
    text = (ROOT / "docs/index.md").read_text()
    assert re.search(r"\[[^\]]+\]\(technical/roadmap\.md\)", text)


def test_synthetic_valid_roadmap() -> None:
    tool.validate(ROADMAP_TEXT)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("[ ] **QST900", "[y] **QST900", "unsupported ticket state"),
        ("- [ ] **QST900", "  - [X] **QST900", "unsupported ticket state"),
        ("[ ] **QST901", "[ ] **QST900", "duplicate roadmap"),
        ("| QST901 |", "| QST900 |", "duplicate scheduled"),
        ("| QST903 |", "| QST904 |", "schedule coverage"),
        ("| 1 |", "| 5 |", "invalid track"),
        ("| QST900 | Required", "| unknown | Required", "invalid dependencies"),
        ("| QST900 | Required", "| QST999 | Required", "unknown dependency"),
        ("| QST900 | Required", "| QST901 | Required", "self dependency"),
        ("| — | Required", "| QST901 | Required", "dependency cycle"),
        (
            "| QST901 | Second delivery | 2 | QST900 | Required |",
            "| QST901 | Second delivery | 2 | extra | QST900 | Required |",
            "row width",
        ),
        ("| Required |", "| Maybe |", "invalid release requirement"),
        ("| Required |", "| Deferred |", "invalid release requirement"),
        ("| — | Required", "| — | Optional", "non-required prerequisite"),
        (
            "**QST900 — First delivery**",
            "**QST900 — First delivery** `Track 1`",
            "header",
        ),
    ],
)
def test_rejects_invalid_roadmap(old: str, new: str, error: str) -> None:
    assert old in ROADMAP_TEXT
    with pytest.raises(AssertionError, match=error):
        tool.validate(ROADMAP_TEXT.replace(old, new, 1))


def test_rejects_duplicate_schedule() -> None:
    table = ROADMAP_TEXT[ROADMAP_TEXT.index("| Ticket") : ROADMAP_TEXT.index("- [x]")]
    with pytest.raises(AssertionError, match="one canonical schedule"):
        tool.validate(ROADMAP_TEXT + table)


def test_rejects_closed_ticket_in_open_schedule() -> None:
    closed = ROADMAP_TEXT.replace("QST903", "QST263").replace("- [ ] **QST263", "- [x] **QST263")
    with pytest.raises(AssertionError, match="schedule coverage mismatch"):
        tool.validate(closed)


def test_accepts_checked_ticket_outside_open_schedule() -> None:
    closed = ROADMAP_TEXT.replace("- [ ] **QST903", "- [x] **QST903").replace(
        "| QST903 | Later delivery | 1 | QST901 | Optional |\n",
        "",
    )
    tool.validate(closed)


def test_ready_reports_live_track_state() -> None:
    report = tool.ready_report(
        tool.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[],
        now=NOW,
    )
    assert report["base_branch"] == "HEAD"
    assert [track["track"] for track in report["tracks"]] == ["1", "2", "3", "4"]
    assert report["tracks"][0]["head"] == "QST900"
    assert report["tracks"][0]["can_start"] is True
    assert report["tracks"][1]["head"] == "QST901"
    assert report["tracks"][2]["head"] is None


def test_ready_reports_shared_path_overlap() -> None:
    report = tool.ready_report(
        tool.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[],
        now=NOW,
    )
    overlaps = {(overlap["a"], overlap["b"]): overlap["paths"] for overlap in report["overlaps"]}
    assert overlaps[("QST900", "QST901")] == ["shared.py"]
    assert overlaps[("QST901", "QST902")] == ["other.py"]


def test_ready_reports_unproven_paths() -> None:
    report = tool.ready_report(
        tool.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[],
        now=NOW,
    )
    assert report["tasks"]["QST903"]["files"] == "unproven"
    assert "QST903" in report["unproven"]
    assert report["tasks"]["QST900"]["files"] == "proven"
    assert "QST903 files: unproven" in tool.format_ready(report)


def _worktree(tmp_path: Path, track: str = "2") -> tool.Worktree:
    git_dir = tmp_path / f"git-track{track}"
    git_dir.mkdir()
    return tool.Worktree(tmp_path / f"quickscale-wt-track{track}", git_dir, f"wt-track{track}")


def test_claim_refuses_a_fresh_second_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = tool.parse(ROADMAP_TEXT)
    claim = tool.claim_track("2", "QST901", roadmap, [worktree], now=NOW)
    assert claim.path == worktree.git_dir / "track-active"
    assert claim.path.read_text().startswith("QST901 ")
    with pytest.raises(tool.ClaimError, match="claimed by QST901"):
        tool.claim_track("2", "QST902", roadmap, [worktree], now=NOW)


def test_claim_replaces_a_stale_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = tool.parse(ROADMAP_TEXT)
    path = worktree.git_dir / "track-active"
    path.write_text("QST901 old\n")
    old = NOW.timestamp() - 13 * 3600
    os.utime(path, (old, old))
    claim = tool.claim_track("2", "QST902", roadmap, [worktree], now=NOW)
    assert claim.ticket == "QST902"
    assert path.read_text().startswith("QST902 ")


def test_claim_rejects_wrong_track_and_closed_ticket(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = tool.parse(ROADMAP_TEXT)
    with pytest.raises(tool.ClaimError, match="Track 2, not Track 1"):
        tool.claim_track("1", "QST901", roadmap, [worktree], now=NOW)
    with pytest.raises(tool.ClaimError, match="unknown or closed"):
        tool.claim_track("2", "QST899", roadmap, [worktree], now=NOW)


def test_release_removes_a_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = tool.parse(ROADMAP_TEXT)
    tool.claim_track("2", "QST901", roadmap, [worktree], now=NOW)
    assert tool.release_track("2", [worktree]) is True
    assert not (worktree.git_dir / "track-active").exists()
    assert tool.release_track("2", [worktree]) is False


def test_sync_adds_a_missing_queue_ticket_and_passes_check() -> None:
    synced = tool.sync_text(ROADMAP_TEXT, claims={})
    assert "| 1 | — | QST900 | QST903 |" in synced
    assert tool.check_sync(synced, claims={})[0] == 0
    assert tool.sync_text(synced, claims={}) == synced


def test_sync_check_rejects_a_stale_queue() -> None:
    status, diff = tool.check_sync(ROADMAP_TEXT, claims={})
    assert status == 1
    assert "QST903" in diff


def test_sync_marks_a_fresh_claim_but_check_ignores_it() -> None:
    claim = tool.Claim("QST900", "quickscale-wt-track1", Path("claim"), 0.0, True)
    synced = tool.sync_text(ROADMAP_TEXT, claims={"1": claim})
    assert "in progress in `quickscale-wt-track1`" in synced
    assert tool.check_sync(synced, claims={"1": claim})[0] == 0
