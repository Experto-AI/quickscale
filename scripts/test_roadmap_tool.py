"""
Controls for the roadmap tool and the live roadmap schedule.

These replace the controls that lived in
``quickscale_core/tests/test_roadmap_consistency.py``. Synthetic IDs keep the
structural controls independent of the live backlog.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import _roadmap_state as state
import pytest
import roadmap_tool as tool

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "docs/technical/roadmap.md"
NOW = datetime(2026, 11, 20, 21, 0, tzinfo=UTC)
_STATES_HEADER = "| " + " | ".join(state.STATE_COLUMNS) + " |"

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

COMBINED_TEXT = (
    ROADMAP_TEXT.replace(
        "| QST901 | Second delivery | 2 | QST900 | Required |",
        "| QST901 | Second delivery | 1 | QST900 | Required |",
    )
    .replace("| 1 | — | QST900 | — |", "| 1 | — | QST900+QST901 | — |")
    .replace("| 2 | — | QST901 → QST902 | — |", "| 2 | — | QST902 | — |")
    .replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900+QST901 | yes: no open dependency |",
    )
    .replace(
        "| 2 | QST901 | yes: no open dependency |",
        "| 2 | QST902 | yes: no open dependency |",
    )
)

CLOSED_TEXT = (
    COMBINED_TEXT.replace("- [ ] **QST900", "- [x] **QST900")
    .replace("- [ ] **QST901", "- [x] **QST901")
    .replace("| QST900 | First delivery | 1 | — | Required |\n", "")
    .replace("| QST901 | Second delivery | 1 | QST900 | Required |\n", "")
    .replace(
        "| QST903 | Later delivery | 1 | QST901 | Optional |",
        "| QST903 | Later delivery | 1 | — | Optional |",
    )
    .replace(
        "| 1 | QST900+QST901 | yes: no open dependency |",
        "| 1 | QST900+QST901 | in progress; partial merged |",
    )
)

STALE_GROUP_TEXT = (
    ROADMAP_TEXT.replace(
        "| QST901 | Second delivery | 2 | QST900 | Required |",
        "| QST901 | Second delivery | 1 | QST900 | Required |",
    )
    .replace("| 1 | — | QST900 | — |", "| 1 | — | QST901 → QST900 | — |")
    .replace("| 2 | — | QST901 → QST902 | — |", "| 2 | — | QST902 | — |")
    .replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900+QST901 | yes: no open dependency |",
    )
    .replace(
        "| 2 | QST901 | yes: no open dependency |",
        "| 2 | QST902 | yes: no open dependency |",
    )
)


def test_roadmap_schedule() -> None:
    state.validate(ROADMAP.read_text())


def test_live_roadmap_parses() -> None:
    roadmap = state.parse(ROADMAP.read_text())
    assert tuple(sorted(roadmap.open_ids)) == tuple(sorted(roadmap.rows))


def test_docs_index_links_to_roadmap() -> None:
    text = (ROOT / "docs/index.md").read_text()
    assert re.search(r"\[[^\]]+\]\(technical/roadmap\.md\)", text)


AUDIT_INDEXES: dict[str, dict[str, Any]] = {
    "arch": {"items": []},
    "tech": {"items": []},
    "coherence": {"items": [], "gaps": []},
}


def test_audit_links_live() -> None:
    tool.check_audits(ROADMAP.read_text())


def test_audit_links_require_a_cited_open_slug() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "open-finding", "status": "open"}]},
    }
    cited = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. **Audit** `open-finding`.",
    )
    tool.check_audits(cited, indexes)
    with pytest.raises(tool.RoadmapError, match="open-finding"):
        tool.check_audits(ROADMAP_TEXT, indexes)


def test_audit_links_reject_an_unknown_cited_slug() -> None:
    text = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. why → arch `missing-finding`",
    )
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(text, AUDIT_INDEXES)


def test_audit_links_reject_an_unknown_audit_field_slug() -> None:
    text = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. **Audit** `missing-finding`.",
    )
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(text, AUDIT_INDEXES)


def test_audit_links_accept_a_deferred_open_slug() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "watch-finding", "status": "open"}]},
    }
    text = (
        ROADMAP_TEXT
        + "\n## Deferred and monitored\n\n"
        + "| Watch item | Track on promotion | Trigger and disposition |\n"
        + "| --- | --- | --- |\n"
        + "| `watch-finding` | 1 | test |\n"
    )
    tool.check_audits(text, indexes)


def test_audit_links_reject_a_deferred_prose_slug() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "prose-finding", "status": "open"}]},
    }
    text = (
        ROADMAP_TEXT
        + "\n## Deferred and monitored\n\n"
        + "| Watch item | Track on promotion | Trigger and disposition |\n"
        + "| --- | --- | --- |\n"
        + "| other | 1 | test |\n"
        + "\nThe `prose-finding` watch stays in prose.\n"
    )
    with pytest.raises(tool.RoadmapError, match="prose-finding"):
        tool.check_audits(text, indexes)


def test_audit_links_reject_a_gap_linked_to_missing_item() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "coherence": {
            "items": [],
            "gaps": [{"id": 9, "state": "open", "linked_item": "missing-finding"}],
        },
    }
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(ROADMAP_TEXT, indexes)


def test_audit_links_reject_an_unlinked_open_gap() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "coherence": {"items": [], "gaps": [{"id": 9, "state": "open"}]},
    }
    with pytest.raises(tool.RoadmapError, match="gap 9"):
        tool.check_audits(ROADMAP_TEXT, indexes)


def test_audit_links_reject_a_malformed_index() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": {}},
    }
    with pytest.raises(tool.RoadmapError, match="not a list"):
        tool.check_audits(ROADMAP_TEXT, indexes)


def test_audit_links_reject_an_explicit_null_collection() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "coherence": {"items": [], "gaps": None},
    }
    with pytest.raises(tool.RoadmapError, match="gaps is not a list"):
        tool.check_audits(ROADMAP_TEXT, indexes)


def test_audit_links_validate_audit_sections() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "open-finding", "status": "open"}]},
    }
    text = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. **Audit** `open-finding`.",
    )
    text += (
        "\n### Audit integration and sizing\n\n"
        + "| Finding | Root change |\n"
        + "| --- | --- |\n"
        + "| `missing-finding` | test |\n"
    )
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(text, indexes)


def test_audit_links_reject_a_malformed_deferred_table() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "watch-finding", "status": "open"}]},
    }
    text = (
        ROADMAP_TEXT
        + "\n## Deferred and monitored\n\n"
        + "| Watch item | Track |\n"
        + "| --- | --- |\n"
        + "| `watch-finding` | 1 |\n"
    )
    with pytest.raises(tool.RoadmapError, match="header"):
        tool.check_audits(text, indexes)


def test_audit_links_require_a_backticked_citation() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "open-finding", "status": "open"}]},
    }
    text = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. open-finding",
    )
    with pytest.raises(tool.RoadmapError, match="open-finding"):
        tool.check_audits(text, indexes)


def test_audit_links_validate_decision_sources() -> None:
    text = (
        ROADMAP_TEXT
        + "\n## Decisions locked\n\n"
        + "| Topic | Source | Choice |\n"
        + "| --- | --- | --- |\n"
        + "| Test | arch `missing-finding` | choice |\n"
    )
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(text, AUDIT_INDEXES)


@pytest.mark.parametrize("package", ["quickscale-ui", "quickscale_ui"])
def test_audit_links_reject_a_package_name_in_a_decision_source(package: str) -> None:
    text = (
        ROADMAP_TEXT
        + "\n## Decisions locked\n\n"
        + "| Topic | Source | Choice |\n"
        + "| --- | --- | --- |\n"
        + f"| Test | arch `{package}` | choice |\n"
    )
    with pytest.raises(tool.RoadmapError, match=package):
        tool.check_audits(text, AUDIT_INDEXES)


def test_audit_links_handle_an_escaped_pipe_in_a_decision_topic() -> None:
    text = (
        ROADMAP_TEXT
        + "\n## Decisions locked\n\n"
        + "| Topic | Source | Choice |\n"
        + "| --- | --- | --- |\n"
        + "| Apply \\| resume | arch `missing-finding` | choice |\n"
    )
    with pytest.raises(tool.RoadmapError, match="missing-finding"):
        tool.check_audits(text, AUDIT_INDEXES)


def test_audit_links_accept_a_historical_decision_source() -> None:
    text = (
        ROADMAP_TEXT
        + "\n## Decisions locked\n\n"
        + "| Topic | Source | Choice |\n"
        + "| --- | --- | --- |\n"
        + "| Test | arch `apply-resume-unbound-intent` | choice |\n"
    )
    tool.check_audits(text, AUDIT_INDEXES)


def test_audit_links_ignore_decision_choice_formatting() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "open-finding", "status": "open"}]},
    }
    text = ROADMAP_TEXT.replace(
        "  Before publication. **Files** `shared.py`.",
        "  Before publication. **Files** `shared.py`. **Audit** `open-finding`.",
    )
    text += (
        "\n## Decisions locked\n\n"
        + "| Topic | Source | Choice |\n"
        + "| --- | --- | --- |\n"
        + "| Test | arch `open-finding` | `no-op` |\n"
    )
    tool.check_audits(text, indexes)


def test_synthetic_valid_roadmap() -> None:
    state.validate(ROADMAP_TEXT)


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
        state.validate(ROADMAP_TEXT.replace(old, new, 1))


def test_rejects_duplicate_schedule() -> None:
    table = ROADMAP_TEXT[ROADMAP_TEXT.index("| Ticket") : ROADMAP_TEXT.index("- [x]")]
    with pytest.raises(AssertionError, match="one canonical schedule"):
        state.validate(ROADMAP_TEXT + table)


def test_rejects_closed_ticket_in_open_schedule() -> None:
    closed = ROADMAP_TEXT.replace("QST903", "QST263").replace("- [ ] **QST263", "- [x] **QST263")
    with pytest.raises(AssertionError, match="schedule coverage mismatch"):
        state.validate(closed)


def test_accepts_checked_ticket_outside_open_schedule() -> None:
    closed = ROADMAP_TEXT.replace("- [ ] **QST903", "- [x] **QST903").replace(
        "| QST903 | Later delivery | 1 | QST901 | Optional |\n",
        "",
    )
    state.validate(closed)


def _worktree(tmp_path: Path, track: str = "2") -> tool.Worktree:
    git_dir = tmp_path / f"git-track{track}"
    git_dir.mkdir()
    return tool.Worktree(tmp_path / f"quickscale-wt-track{track}", git_dir, f"wt-track{track}")


def _git_worktree_with_roadmap(tmp_path: Path, track: str = "1") -> tool.Worktree:
    worktree = _git_worktree(tmp_path, track)
    path = worktree.path / "docs/technical/roadmap.md"
    path.parent.mkdir(parents=True)
    path.write_text(ROADMAP_TEXT)
    subprocess.run(
        ["git", "-C", str(worktree.path), "add", str(path)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(worktree.path),
            "-c",
            "user.email=tests@example.com",
            "-c",
            "user.name=Tests",
            "commit",
            "-m",
            "roadmap",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(worktree.path), "branch", "-f", "v90", "HEAD"], check=True)
    return worktree


def _git_worktree(tmp_path: Path, track: str = "1") -> tool.Worktree:
    repo = tmp_path / f"quickscale-wt-track{track}"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=tests@example.com",
            "-c",
            "user.name=Tests",
            "commit",
            "--allow-empty",
            "-m",
            "base",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(repo), "branch", "v90"], check=True)
    return tool.Worktree(repo, repo / ".git", "v90")


def test_ready_reports_live_track_state(tmp_path: Path) -> None:
    worktree = _git_worktree(tmp_path)
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["base_branch"] == "v90"
    assert [track["track"] for track in report["tracks"]] == ["1", "2", "3", "4"]
    assert report["tracks"][0]["head"] == "QST900"
    assert report["tracks"][0]["can_start"] is True
    assert report["tracks"][1]["head"] == "QST901"
    assert report["tracks"][2]["head"] is None


def test_ready_requires_a_base_branch(tmp_path: Path) -> None:
    worktree = tool.Worktree(tmp_path / "quickscale-wt-track1", tmp_path / "git", None)
    with pytest.raises(tool.GitError, match="no branch"):
        tool.ready_report(
            state.parse(ROADMAP_TEXT),
            tracked=set(),
            worktrees=[worktree],
            now=NOW,
        )


def test_ready_uses_the_written_queue(tmp_path: Path) -> None:
    stale = ROADMAP_TEXT.replace("| 1 | — | QST900 | — |", "| 1 | — | — | — |")
    worktree = _git_worktree(tmp_path)
    report = tool.ready_report(
        state.parse(stale),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["head"] is None
    synced = state.sync_text(stale, claims={}, running={})
    assert "| 1 | — | QST900 | QST903 |" in synced


def test_ready_ignores_generated_roadmap_dirt_but_not_body_edits(
    tmp_path: Path,
) -> None:
    worktree = _git_worktree_with_roadmap(tmp_path)
    path = worktree.path / "docs/technical/roadmap.md"
    generated = path.read_text().replace("| 1 | — | QST900 | — |", "| 1 | — | QST900 | QST903 |")
    path.write_text(generated)
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "IDLE"
    path.write_text(
        generated.replace(
            "Before publication. **Files** `shared.py`.",
            "Before publication. **Files** `shared.py`. edited",
        )
    )
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    path.write_text(
        generated.replace(
            "| 2 | QST901 | yes: no open dependency | — | — | — | — |",
            "| 2 | QST901 | yes: no open dependency | — | extra proof | — | — |",
        )
    )
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    body = generated.replace(
        "Before publication. **Files** `shared.py`.",
        "Before publication. **Files** `shared.py`. staged",
    )
    path.write_text(body)
    subprocess.run(
        ["git", "-C", str(worktree.path), "add", str(path)],
        check=True,
        capture_output=True,
    )
    path.write_text(generated)
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    path.write_text(generated)
    subprocess.run(
        ["git", "-C", str(worktree.path), "reset", "-q", "HEAD", str(path)],
        check=True,
        capture_output=True,
    )
    (worktree.path / "scripts").mkdir()
    (worktree.path / "scripts/x.py").write_text("x")
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"


def test_ready_ignores_a_generated_post_closure_successor(tmp_path: Path) -> None:
    worktree = _git_worktree_with_roadmap(tmp_path)
    path = worktree.path / "docs/technical/roadmap.md"
    path.write_text(CLOSED_TEXT)
    subprocess.run(
        ["git", "-C", str(worktree.path), "add", str(path)],
        check=True,
        capture_output=True,
    )
    subprocess.run(
        [
            "git",
            "-C",
            str(worktree.path),
            "-c",
            "user.email=tests@example.com",
            "-c",
            "user.name=Tests",
            "commit",
            "-m",
            "closed",
        ],
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "-C", str(worktree.path), "branch", "-f", "v90", "HEAD"], check=True)
    synced = state.sync_text(CLOSED_TEXT, claims={}, running={})
    assert tool._diff_confined_to_generated(CLOSED_TEXT, synced) is True
    path.write_text(synced)
    report = tool.ready_report(
        state.parse(synced),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["head"] == "QST903"
    assert report["tracks"][0]["status"] == "IDLE"


def test_ready_treats_a_worktree_recorded_marker_as_running(tmp_path: Path) -> None:
    worktree = _git_worktree_with_roadmap(tmp_path)
    path = worktree.path / "docs/technical/roadmap.md"
    path.write_text(
        path.read_text().replace(
            "| 1 | QST900 | yes: no open dependency |",
            "| 1 | QST900+QST901 | in progress; partial merged |",
        )
    )
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"


def test_recorded_progress_does_not_transfer_to_a_successor() -> None:
    rows = {"QST903": state.Row("QST903", "", "1", (), "Required")}
    roadmap = state.Roadmap(
        lines=(),
        rows=rows,
        entries={},
        open_ids=("QST903",),
        board={
            "1": ("QST903", "—", "—"),
            "2": ("—", "—", "—"),
            "3": ("—", "—", "—"),
            "4": ("—", "—", "—"),
        },
        board_lines={},
        state_cells={
            "1": ("1", "QST900+QST901", "in progress; partial merged", "—", "—", "—", "—"),
            "2": ("2", "—", "—", "—", "—", "—", "—"),
            "3": ("3", "—", "—", "—", "—", "—", "—"),
            "4": ("4", "—", "—", "—", "—", "—", "—"),
        },
        state_lines={},
        diagram_lines={},
        next_line=0,
    )
    assert state.recorded_marker(roadmap, "1") is None
    roadmap.state_cells["1"] = (
        "1",
        "QST903",
        "in progress; partial merged",
        "—",
        "—",
        "—",
        "—",
    )
    assert state.recorded_marker(roadmap, "1") == "in progress; partial merged"


def test_sync_keeps_the_recorded_delivery_on_a_split_queue() -> None:
    split = COMBINED_TEXT.replace(
        "| 1 | — | QST900+QST901 | — |", "| 1 | — | QST900 → QST901 | — |"
    ).replace(
        "| 1 | QST900+QST901 | yes: no open dependency |",
        "| 1 | QST900+QST901 | in progress; partial merged |",
    )
    synced = state.sync_text(split, claims={}, running={"1": "in progress; partial merged"})
    assert "| 1 | QST900+QST901 | in progress; partial merged |" in synced
    assert state.check_sync(synced)[0] == 0


def test_recorded_delivery_conflict_raises() -> None:
    rows = {
        "QST900": state.Row("QST900", "", "1", (), "Required"),
        "QST901": state.Row("QST901", "", "1", ("QST900",), "Required"),
        "QST903": state.Row("QST903", "", "1", (), "Required"),
    }
    roadmap = state.Roadmap(
        lines=(),
        rows=rows,
        entries={},
        open_ids=("QST900", "QST901", "QST903"),
        board={
            "1": ("QST903", "—", "—"),
            "2": ("—", "—", "—"),
            "3": ("—", "—", "—"),
            "4": ("—", "—", "—"),
        },
        board_lines={},
        state_cells={
            "1": ("1", "QST900+QST901", "in progress; partial merged", "—", "—", "—", "—"),
            "2": ("2", "—", "—", "—", "—", "—", "—"),
            "3": ("3", "—", "—", "—", "—", "—", "—"),
            "4": ("4", "—", "—", "—", "—", "—", "—"),
        },
        state_lines={},
        diagram_lines={},
        next_line=0,
    )
    with pytest.raises(state.RoadmapError, match="reconcile the board"):
        state.recorded_marker(roadmap, "1")


def test_recorded_delivery_survives_a_split_queue_head() -> None:
    rows = {
        "QST900": state.Row("QST900", "", "1", (), "Required"),
        "QST901": state.Row("QST901", "", "1", ("QST900",), "Required"),
    }
    roadmap = state.Roadmap(
        lines=(),
        rows=rows,
        entries={},
        open_ids=("QST900", "QST901"),
        board={
            "1": ("QST900", "—", "—"),
            "2": ("—", "—", "—"),
            "3": ("—", "—", "—"),
            "4": ("—", "—", "—"),
        },
        board_lines={},
        state_cells={
            "1": ("1", "QST900+QST901", "in progress; partial merged", "—", "—", "—", "—"),
            "2": ("2", "—", "—", "—", "—", "—", "—"),
            "3": ("3", "—", "—", "—", "—", "—", "—"),
            "4": ("4", "—", "—", "—", "—", "—", "—"),
        },
        state_lines={},
        diagram_lines={},
        next_line=0,
    )
    assert state.recorded_marker(roadmap, "1") == "in progress; partial merged"


def test_ready_does_not_group_separate_queue_entries() -> None:
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    report = tool.ready_report(
        state.parse(STALE_GROUP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["head"] == "QST901"
    assert report["tracks"][0]["blocked_by"] == ["QST900"]
    assert report["tracks"][0]["can_start"] is False


def test_ready_reports_shared_path_overlap() -> None:
    worktree = tool.Worktree(Path("/nonexistent"), Path("/nonexistent/.git"), "v90")
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    overlaps = {(overlap["a"], overlap["b"]): overlap["paths"] for overlap in report["overlaps"]}
    assert overlaps[("QST900", "QST901")] == ["shared.py"]
    assert overlaps[("QST901", "QST902")] == ["other.py"]


def test_ready_reports_unproven_paths() -> None:
    worktree = tool.Worktree(Path("/nonexistent"), Path("/nonexistent/.git"), "v90")
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tasks"]["QST903"]["files"] == "unproven"
    assert "QST903" in report["unproven"]
    assert report["tasks"]["QST900"]["files"] == "proven"
    assert "QST903 files: unproven" in tool.format_ready(report)


def test_files_for_requires_exact_tracked_paths() -> None:
    entry = state.Entry(
        "QST999",
        " ",
        " — Exact paths**",
        "  **Files** `shared/`, `scripts/*_parity.py`, `shared.py`.",
    )
    tracked = {"shared.py", "shared/a.py", "scripts/x_parity.py"}
    assert tool.files_for(entry, tracked) == {"shared.py"}


def test_claim_refuses_a_fresh_second_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    claim = tool.claim_track("2", "QST901", roadmap, [worktree], now=NOW)
    assert claim.path == worktree.git_dir / "track-active"
    assert claim.path.read_text().startswith("QST901 ")
    with pytest.raises(tool.ClaimError, match="claimed by QST901"):
        tool.claim_track("2", "QST902", roadmap, [worktree], now=NOW)


def test_claim_replaces_a_stale_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    path = worktree.git_dir / "track-active"
    path.write_text("QST901 old\n")
    old = NOW.timestamp() - 13 * 3600
    os.utime(path, (old, old))
    claim = tool.claim_track("2", "QST902", roadmap, [worktree], now=NOW)
    assert claim.ticket == "QST902"
    assert path.read_text().startswith("QST902 ")


def test_claim_is_exclusive_under_contention(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    barrier = threading.Barrier(2)
    results: list[str | None] = []
    lock = threading.Lock()

    def worker(ticket: str) -> None:
        barrier.wait()
        try:
            tool.claim_track("2", ticket, roadmap, [worktree], now=NOW)
            winner = ticket
        except tool.ClaimError:
            winner = None
        with lock:
            results.append(winner)

    threads = [threading.Thread(target=worker, args=(ticket,)) for ticket in ("QST901", "QST902")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len([result for result in results if result]) == 1


def test_claim_release_reclaim_uses_one_persistent_lock(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    first = tool.claim_track("2", "QST901", roadmap, [worktree], now=NOW)
    assert first.path.exists()
    assert tool.release_track("2", [worktree]) is True
    second = tool.claim_track("2", "QST902", roadmap, [worktree], now=NOW)
    assert second.ticket == "QST902"
    assert (worktree.git_dir / "track-active.lock").exists()
    assert (worktree.git_dir / "track-active").read_text().startswith("QST902 ")


def test_claim_refuses_a_different_delivery_while_one_is_recorded(
    tmp_path: Path,
) -> None:
    recorded = ROADMAP_TEXT.replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900 | in progress; partial merged |",
    )
    worktree = _worktree(tmp_path, "1")
    roadmap = state.parse(recorded)
    with pytest.raises(tool.ClaimError, match="records QST900 in progress"):
        tool.claim_track("1", "QST903", roadmap, [worktree], now=NOW)
    claim = tool.claim_track("1", "QST900", roadmap, [worktree], now=NOW)
    assert claim.ticket == "QST900"


def test_claim_refuses_a_successor_on_a_split_combined_queue(tmp_path: Path) -> None:
    split = COMBINED_TEXT.replace(
        "| 1 | — | QST900+QST901 | — |", "| 1 | — | QST900 → QST901 | — |"
    ).replace(
        "| 1 | QST900+QST901 | yes: no open dependency |",
        "| 1 | QST900+QST901 | in progress; partial merged |",
    )
    worktree = _worktree(tmp_path, "1")
    roadmap = state.parse(split)
    with pytest.raises(tool.ClaimError, match=r"records QST900\+QST901 in progress"):
        tool.claim_track("1", "QST903", roadmap, [worktree], now=NOW)
    claim = tool.claim_track("1", "QST900+QST901", roadmap, [worktree], now=NOW)
    assert claim.ticket == "QST900+QST901"


def test_claim_refuses_an_empty_fresh_marker(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    path = worktree.git_dir / "track-active"
    path.write_text("")
    os.utime(path, (NOW.timestamp(), NOW.timestamp()))
    with pytest.raises(tool.ClaimError, match="unreadable"):
        tool.claim_track("2", "QST901", state.parse(ROADMAP_TEXT), [worktree], now=NOW)


def test_claim_rejects_wrong_track_and_closed_ticket(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    with pytest.raises(tool.ClaimError, match="Track 2, not Track 1"):
        tool.claim_track("1", "QST901", roadmap, [worktree], now=NOW)
    with pytest.raises(tool.ClaimError, match="unknown or closed"):
        tool.claim_track("2", "QST899", roadmap, [worktree], now=NOW)


def test_release_removes_a_claim(tmp_path: Path) -> None:
    worktree = _worktree(tmp_path)
    roadmap = state.parse(ROADMAP_TEXT)
    tool.claim_track("2", "QST901", roadmap, [worktree], now=NOW)
    assert tool.release_track("2", [worktree]) is True
    assert not (worktree.git_dir / "track-active").exists()
    assert tool.release_track("2", [worktree]) is False


def test_sync_adds_a_missing_queue_ticket_and_passes_check() -> None:
    synced = state.sync_text(ROADMAP_TEXT, claims={}, running={})
    assert "| 1 | — | QST900 | QST903 |" in synced
    assert state.check_sync(synced)[0] == 0
    assert state.sync_text(synced, claims={}, running={}) == synced


def test_sync_check_rejects_a_stale_queue() -> None:
    status, diff = state.check_sync(ROADMAP_TEXT)
    assert status == 1
    assert "QST903" in diff


def test_sync_check_ignores_claim_lifecycle() -> None:
    claim = state.Claim("QST900", "quickscale-wt-track1", Path("claim"), 0.0, True)
    synced = state.sync_text(ROADMAP_TEXT, claims={"1": claim}, running={})
    assert "in progress in `quickscale-wt-track1`" in synced
    assert state.check_sync(synced)[0] == 0
    released = state.sync_text(ROADMAP_TEXT, claims={}, running={})
    assert state.check_sync(released)[0] == 0


def test_sync_check_still_rejects_a_wrong_ordinary_state() -> None:
    synced = state.sync_text(ROADMAP_TEXT, claims={}, running={})
    wrong = synced.replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900 | no: QST901 |",
    )
    assert state.check_sync(wrong)[0] == 1


def test_sync_drops_a_wrong_track_entry() -> None:
    wrong = ROADMAP_TEXT.replace(
        "| 2 | — | QST901 → QST902 | — |",
        "| 2 | — | QST901 → QST902 → QST900 | — |",
    )
    queues = state.board_queues(state.parse(wrong))
    assert "QST900" not in [token for phase in queues["2"] for token in phase]
    synced = state.sync_text(wrong, claims={}, running={})
    track_two = next(line for line in synced.splitlines() if line.startswith("| 2 | — |"))
    assert "QST900" not in track_two


def test_sync_requires_an_exact_phase_sentence() -> None:
    changed = ROADMAP_TEXT.replace(
        "  After release. **Files** the docs and tests.",
        "  After release of everything. **Files** the docs and tests.",
    )
    assert "QST903" in state.unplaced_tickets(state.parse(changed))
    with pytest.raises(state.SyncError, match="QST903"):
        state.sync_text(changed, claims={}, running={})


def test_sync_rejects_a_near_match_phase_sentence() -> None:
    changed = ROADMAP_TEXT.replace(
        "  After release. **Files** the docs and tests.",
        "  After release., **Files** the docs and tests.",
    )
    assert "QST903" in state.unplaced_tickets(state.parse(changed))
    with pytest.raises(state.SyncError, match="QST903"):
        state.sync_text(changed, claims={}, running={})


def test_sync_rejects_an_unplaced_open_ticket() -> None:
    missing = ROADMAP_TEXT.replace(
        "| 2 | — | QST901 → QST902 | — |", "| 2 | — | QST901 | — |"
    ).replace("  Before publication. **Files** `other.py`.", "  **Files** `other.py`.")
    with pytest.raises(state.SyncError, match="QST902"):
        state.sync_text(missing, claims={}, running={})
    status, message = state.check_sync(missing)
    assert status == 1
    assert "QST902" in message
    synced = state.sync_text(ROADMAP_TEXT, claims={}, running={})
    assert state.check_sync(synced)[0] == 0


def test_open_dependencies_is_deterministic_for_combined_deliveries() -> None:
    rows = {
        "QST900": state.Row("QST900", "", "1", ("QST902",), "Required"),
        "QST901": state.Row("QST901", "", "1", ("QST903",), "Required"),
        "QST902": state.Row("QST902", "", "1", (), "Required"),
        "QST903": state.Row("QST903", "", "1", (), "Required"),
    }
    roadmap = state.Roadmap(
        lines=(),
        rows=rows,
        entries={},
        open_ids=("QST900", "QST901", "QST902", "QST903"),
        board={},
        board_lines={},
        state_cells={},
        state_lines={},
        diagram_lines={},
        next_line=0,
    )
    assert state.open_dependencies("QST900+QST901", roadmap) == ["QST902", "QST903"]
    assert state.open_dependencies("QST901+QST900", roadmap) == ["QST903", "QST902"]


def test_sync_preserves_a_recorded_in_progress_delivery() -> None:
    recorded = ROADMAP_TEXT.replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900 | in progress; partial merged |",
    )
    synced = state.sync_text(recorded, claims={}, running={"1": "in progress; partial merged"})
    assert "in progress; partial merged" in synced
    assert "Next ready work: none ready" in synced
    assert state.check_sync(synced)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    report = tool.ready_report(
        state.parse(recorded),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    assert report["tracks"][0]["can_start"] is False


def test_release_restores_readiness_after_a_claim_marker() -> None:
    claim = state.Claim("QST900", "quickscale-wt-track1", Path("claim"), 0.0, True)
    claimed = state.sync_text(ROADMAP_TEXT, claims={"1": claim}, running={})
    assert "in progress in" in claimed
    released = state.sync_text(claimed, claims={}, running={})
    assert "in progress in" not in released
    assert state.check_sync(released)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    report = tool.ready_report(
        state.parse(claimed),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
        now=NOW,
    )
    assert report["tracks"][0]["status"] == "IDLE"


def test_explicit_progress_wins_over_a_live_claim() -> None:
    recorded = ROADMAP_TEXT.replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900 | in progress; partial merged |",
    )
    claim = state.Claim("QST900", "quickscale-wt-track1", Path("claim"), 0.0, True)
    synced = state.sync_text(
        recorded, claims={"1": claim}, running={"1": "in progress; partial merged"}
    )
    assert "in progress; partial merged" in synced
    assert "in progress in `quickscale-wt-track1`" not in synced
    assert state.check_sync(synced)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    markers = tool.state_markers(state.parse(recorded), {"1": claim}, [worktree], "v90", NOW)
    assert markers["1"] == "in progress; partial merged"


def test_sync_preserves_a_combined_delivery_and_its_running_state() -> None:
    running = {"1": "in progress in `quickscale-wt-track1` (dirty tree)"}
    synced = state.sync_text(COMBINED_TEXT, claims={}, running=running)
    assert "| 1 | QST900+QST901 | in progress in `quickscale-wt-track1` (dirty tree) |" in synced
    assert "Track 1: — ► QST900+QST901" in synced
    assert "Next ready work: QST902 (Track 2)" in synced
    assert state.check_sync(synced)[0] == 0
