"""
Controls for the roadmap tool and the live roadmap schedule.

These replace the controls that lived in
``quickscale_core/tests/test_roadmap_consistency.py``. Synthetic IDs keep the
structural controls independent of the live backlog.
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import _roadmap_ids as ids
import _roadmap_state as state
import pytest
import roadmap_tool as tool

ROOT = Path(__file__).resolve().parents[1]
ROADMAP = ROOT / "docs/technical/roadmap.md"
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


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    hooks = repo.parent / f"{repo.name}-empty-hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            f"core.hooksPath={hooks}",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        check=True,
        capture_output=True,
        text=True,
    )


def _git_worktree_with_roadmap(tmp_path: Path, track: str = "1") -> tool.Worktree:
    worktree = _git_worktree(tmp_path, track)
    path = worktree.path / "docs/technical/roadmap.md"
    path.parent.mkdir(parents=True)
    path.write_text(ROADMAP_TEXT)
    _git(worktree.path, "add", str(path))
    _git(
        worktree.path,
        "-c",
        "user.email=tests@example.com",
        "-c",
        "user.name=Tests",
        "commit",
        "-m",
        "roadmap",
    )
    _git(worktree.path, "branch", "-f", "v90", "HEAD")
    return worktree


def _git_worktree(tmp_path: Path, track: str = "1") -> tool.Worktree:
    repo = tmp_path / f"quickscale-wt-track{track}"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(
        repo,
        "-c",
        "user.email=tests@example.com",
        "-c",
        "user.name=Tests",
        "commit",
        "--allow-empty",
        "-m",
        "base",
    )
    _git(repo, "branch", "v90")
    return tool.Worktree(repo, repo / ".git", "v90")


def test_ready_reports_live_track_state(tmp_path: Path) -> None:
    worktree = _git_worktree(tmp_path)
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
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
        )


def test_ready_uses_the_written_queue(tmp_path: Path) -> None:
    stale = ROADMAP_TEXT.replace("| 1 | — | QST900 | — |", "| 1 | — | — | — |")
    worktree = _git_worktree(tmp_path)
    report = tool.ready_report(
        state.parse(stale),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
    )
    assert report["tracks"][0]["head"] is None
    synced = state.sync_text(stale, running={})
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
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    body = generated.replace(
        "Before publication. **Files** `shared.py`.",
        "Before publication. **Files** `shared.py`. staged",
    )
    path.write_text(body)
    _git(worktree.path, "add", str(path))
    path.write_text(generated)
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    path.write_text(generated)
    _git(worktree.path, "reset", "-q", "HEAD", str(path))
    (worktree.path / "scripts").mkdir()
    (worktree.path / "scripts/x.py").write_text("x")
    report = tool.ready_report(
        state.parse(ROADMAP_TEXT),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
    )
    assert report["tracks"][0]["status"] == "RUNNING"


def test_ready_ignores_a_generated_post_closure_successor(tmp_path: Path) -> None:
    worktree = _git_worktree_with_roadmap(tmp_path)
    path = worktree.path / "docs/technical/roadmap.md"
    path.write_text(CLOSED_TEXT)
    _git(worktree.path, "add", str(path))
    _git(
        worktree.path,
        "-c",
        "user.email=tests@example.com",
        "-c",
        "user.name=Tests",
        "commit",
        "-m",
        "closed",
    )
    _git(worktree.path, "branch", "-f", "v90", "HEAD")
    synced = state.sync_text(CLOSED_TEXT, running={})
    assert tool._diff_confined_to_generated(CLOSED_TEXT, synced) is True
    path.write_text(synced)
    report = tool.ready_report(
        state.parse(synced),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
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
    synced = state.sync_text(split, running={"1": "in progress; partial merged"})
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


def test_sync_adds_a_missing_queue_ticket_and_passes_check() -> None:
    synced = state.sync_text(ROADMAP_TEXT, running={})
    assert "| 1 | — | QST900 | QST903 |" in synced
    assert state.check_sync(synced)[0] == 0
    assert state.sync_text(synced, running={}) == synced


def test_sync_check_rejects_a_stale_queue() -> None:
    status, diff = state.check_sync(ROADMAP_TEXT)
    assert status == 1
    assert "QST903" in diff


def test_sync_check_ignores_git_marker_lifecycle() -> None:
    marker = "in progress in `quickscale-wt-track1` (dirty tree)"
    synced = state.sync_text(ROADMAP_TEXT, running={"1": marker})
    assert marker in synced
    assert state.check_sync(synced)[0] == 0
    released = state.sync_text(ROADMAP_TEXT, running={})
    assert state.check_sync(released)[0] == 0


@pytest.mark.parametrize(
    ("text", "held_line", "expected_head", "dependencies"),
    [
        (ROADMAP_TEXT, "  Before publication. **Files** `shared.py`.", "QST900", []),
        (ROADMAP_TEXT, "  Before publication. **Ownership** `shared.py`", "QST901", ["QST900"]),
        (COMBINED_TEXT, "  Before publication. **Ownership** `shared.py`", "QST900+QST901", []),
    ],
    ids=["ordinary", "open-dependency", "joined-delivery"],
)
def test_operator_hold_blocks_the_queue_head_until_removed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str,
    held_line: str,
    expected_head: str,
    dependencies: list[str],
) -> None:
    worktree = _git_worktree_with_roadmap(tmp_path, "4")
    monkeypatch.setattr(tool, "ROOT", worktree.path)
    path = worktree.path / "docs/technical/roadmap.md"
    args = ["--roadmap", str(path), "--base", "v90"]
    hold = "  **Operator hold** Confirm `develop` | review the run\n"
    reason = "waiting on operator (Confirm `develop` | review the run)"
    board_reason = reason.replace("|", "&#124;")
    start = text.index(held_line)
    end = text.index("\n", start) + 1
    path.write_text(text[:end] + hold + text[end:])

    assert tool.main(["sync", *args]) == 0
    synced = path.read_text()
    answer = ", ".join(dependencies) if dependencies else board_reason
    assert f"| {expected_head} | no: {answer} |" in synced
    assert f"| {', '.join([*dependencies, board_reason])} |" in synced
    next_ready = next(line for line in synced.splitlines() if line.startswith("Next ready work:"))
    assert f"{expected_head} (Track " not in next_ready
    assert tool.main(["sync", *args]) == 0
    assert path.read_text() == synced
    assert tool.main(["sync", "--check", *args]) == 0
    capsys.readouterr()

    assert tool.main(["ready", *args, "--json"]) == 0
    tracks = json.loads(capsys.readouterr().out)["tracks"]
    track = next(track for track in tracks if track["head"] == expected_head)
    assert track["can_start"] is False
    assert track["blocked_by"] == [*dependencies, reason]
    assert tool.main(["ready", *args]) == 0
    assert f"can start: no | blocked by: {', '.join([*dependencies, reason])}" in (
        capsys.readouterr().out
    )

    path.write_text(synced.replace(hold, ""))
    assert tool.main(["sync", *args]) == 0
    released = path.read_text()
    assert "waiting on operator" not in released
    assert tool.main(["sync", "--check", *args]) == 0
    capsys.readouterr()
    assert tool.main(["ready", *args, "--json"]) == 0
    tracks = json.loads(capsys.readouterr().out)["tracks"]
    track = next(track for track in tracks if track["head"] == expected_head)
    assert track["can_start"] is (not dependencies)
    assert track["blocked_by"] == dependencies


@pytest.mark.parametrize(
    ("marker", "answer"),
    [
        ("in progress in `quickscale-wt-track1` (dirty tree)", "no: waiting on operator (Confirm)"),
        ("in progress; partial merged", "in progress; partial merged"),
    ],
)
def test_hold_keeps_recorded_progress_but_takes_priority_over_git_marker(
    marker: str, answer: str
) -> None:
    text = ROADMAP_TEXT.replace("| QST900 | yes: no open dependency |", f"| QST900 | {marker} |")
    text = text.replace("- [ ] **QST901", "  **Operator hold** Confirm\n- [ ] **QST901")
    synced = state.sync_text(text, running={"1": marker})
    assert f"| 1 | QST900 | {answer} | — | — | — | waiting on operator (Confirm) |" in synced
    assert "Next ready work: none ready" in synced
    assert state.check_sync(synced) == (0, "")


def test_hold_behind_head_keeps_board_output_unchanged() -> None:
    ordinary = state.sync_text(ROADMAP_TEXT, running={})
    held = "  **Operator hold** Confirm the publication\n"
    field = "  Before publication. **Files** `other.py`.\n"
    text = ROADMAP_TEXT.replace(field, field + held)
    assert state.sync_text(text, running={}).replace(held, "") == ordinary
    base = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    assert tool.ready_report(state.parse(text), tracked=set(), worktrees=[base]) == (
        tool.ready_report(state.parse(ROADMAP_TEXT), tracked=set(), worktrees=[base])
    )


@pytest.mark.parametrize(
    "hold",
    ["  **Operator hold**   \n", "  **Operator hold** First\n  **Operator hold** Second\n"],
)
def test_check_refuses_an_invalid_operator_hold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], hold: str
) -> None:
    path = tmp_path / "roadmap.md"
    path.write_text(ROADMAP_TEXT.replace("- [ ] **QST901", f"{hold}- [ ] **QST901"))
    assert tool.main(["check", "--roadmap", str(path)]) == 1
    assert "QST900" in capsys.readouterr().err


def test_sync_check_still_rejects_a_wrong_ordinary_state() -> None:
    synced = state.sync_text(ROADMAP_TEXT, running={})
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
    synced = state.sync_text(wrong, running={})
    track_two = next(line for line in synced.splitlines() if line.startswith("| 2 | — |"))
    assert "QST900" not in track_two


def test_sync_requires_an_exact_phase_sentence() -> None:
    changed = ROADMAP_TEXT.replace(
        "  After release. **Files** the docs and tests.",
        "  After release of everything. **Files** the docs and tests.",
    )
    assert "QST903" in state.unplaced_tickets(state.parse(changed))
    with pytest.raises(state.SyncError, match="QST903"):
        state.sync_text(changed, running={})


def test_sync_rejects_a_near_match_phase_sentence() -> None:
    changed = ROADMAP_TEXT.replace(
        "  After release. **Files** the docs and tests.",
        "  After release., **Files** the docs and tests.",
    )
    assert "QST903" in state.unplaced_tickets(state.parse(changed))
    with pytest.raises(state.SyncError, match="QST903"):
        state.sync_text(changed, running={})


def test_sync_rejects_an_unplaced_open_ticket() -> None:
    missing = ROADMAP_TEXT.replace(
        "| 2 | — | QST901 → QST902 | — |", "| 2 | — | QST901 | — |"
    ).replace("  Before publication. **Files** `other.py`.", "  **Files** `other.py`.")
    with pytest.raises(state.SyncError, match="QST902"):
        state.sync_text(missing, running={})
    status, message = state.check_sync(missing)
    assert status == 1
    assert "QST902" in message
    synced = state.sync_text(ROADMAP_TEXT, running={})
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
    synced = state.sync_text(recorded, running={"1": "in progress; partial merged"})
    assert "in progress; partial merged" in synced
    assert "Next ready work: none ready" in synced
    assert state.check_sync(synced)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    report = tool.ready_report(
        state.parse(recorded),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
    )
    assert report["tracks"][0]["status"] == "RUNNING"
    assert report["tracks"][0]["can_start"] is False


def test_readiness_returns_when_git_evidence_clears() -> None:
    marker = "in progress in `quickscale-wt-track1` (dirty tree)"
    marked = state.sync_text(ROADMAP_TEXT, running={"1": marker})
    assert "in progress in" in marked
    released = state.sync_text(marked, running={})
    assert "in progress in" not in released
    assert state.check_sync(released)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    report = tool.ready_report(
        state.parse(marked),
        tracked={"shared.py", "other.py"},
        worktrees=[worktree],
    )
    assert report["tracks"][0]["status"] == "IDLE"


def test_explicit_progress_wins_over_git_evidence() -> None:
    recorded = ROADMAP_TEXT.replace(
        "| 1 | QST900 | yes: no open dependency |",
        "| 1 | QST900 | in progress; partial merged |",
    )
    synced = state.sync_text(recorded, running={"1": "in progress; partial merged"})
    assert "in progress; partial merged" in synced
    assert "in progress in `quickscale-wt-track1`" not in synced
    assert state.check_sync(synced)[0] == 0
    worktree = tool.Worktree(Path("/base"), Path("/base/.git"), "v90")
    markers = tool.state_markers(state.parse(recorded), [worktree], "v90")
    assert markers["1"] == "in progress; partial merged"


def test_sync_preserves_a_combined_delivery_and_its_running_state() -> None:
    running = {"1": "in progress in `quickscale-wt-track1` (dirty tree)"}
    synced = state.sync_text(COMBINED_TEXT, running=running)
    assert "| 1 | QST900+QST901 | in progress in `quickscale-wt-track1` (dirty tree) |" in synced
    assert "Track 1: — ► QST900+QST901" in synced
    assert "Next ready work: QST902 (Track 2)" in synced
    assert state.check_sync(synced)[0] == 0


UPSTREAM_TEXT = """# Release roadmap

| Ticket | Delivery | Track | Depends on | Release requirement |
| --- | --- | --- | --- | --- |
| QST800 | Upstream delivery | 1 | — | Required |

- [x] **QST799 — Closed upstream delivery**
- [ ] **QST800 — Upstream delivery**
  Before migration. **Audit** `upstream-only-slug`.
"""

DOWNSTREAM_TEXT = ROADMAP_TEXT.replace(
    "| QST902 | Third delivery | 2 | — | Optional |",
    "| QST902 | Third delivery | 2 | QST800 | Optional |",
)


def test_upstream_dependency_is_valid_and_open() -> None:
    with pytest.raises(AssertionError, match="unknown dependency"):
        state.validate(DOWNSTREAM_TEXT)
    upstream = state.upstream_index([UPSTREAM_TEXT])
    roadmap = state.parse(DOWNSTREAM_TEXT, upstream)
    assert state.open_dependencies("QST902", roadmap) == ["QST800"]


def test_closed_upstream_dependency_is_satisfied() -> None:
    closed = UPSTREAM_TEXT.replace("- [ ] **QST800", "- [x] **QST800").replace(
        "| QST800 | Upstream delivery | 1 | — | Required |\n", ""
    )
    roadmap = state.parse(DOWNSTREAM_TEXT, state.upstream_index([closed]))
    assert state.open_dependencies("QST902", roadmap) == []


def test_upstream_rejects_a_ticket_it_does_not_hold() -> None:
    text = DOWNSTREAM_TEXT.replace("| QST800 | Optional |", "| QST801 | Optional |")
    with pytest.raises(AssertionError, match="unknown dependency"):
        state.validate(text, state.upstream_index([UPSTREAM_TEXT]))


def test_upstream_cycle_is_rejected() -> None:
    upstream = UPSTREAM_TEXT.replace(
        "| QST800 | Upstream delivery | 1 | — | Required |",
        "| QST800 | Upstream delivery | 1 | QST902 | Required |",
    )
    with pytest.raises(AssertionError, match="dependency cycle"):
        state.validate(DOWNSTREAM_TEXT, state.upstream_index([upstream]))


def test_ticket_cannot_live_in_both_roadmaps() -> None:
    upstream = UPSTREAM_TEXT.replace("QST799", "QST899")
    with pytest.raises(AssertionError, match="also in upstream"):
        state.validate(DOWNSTREAM_TEXT, state.upstream_index([upstream]))


def test_sync_resolves_upstream_dependencies() -> None:
    upstream = state.upstream_index([UPSTREAM_TEXT])
    synced = state.sync_text(DOWNSTREAM_TEXT, running={}, upstream=upstream)
    assert state.check_sync(synced, upstream) == (0, "")


def test_audit_links_accept_an_open_slug_cited_upstream() -> None:
    indexes = {
        **AUDIT_INDEXES,
        "arch": {"items": [{"id": "upstream-only-slug", "status": "open"}]},
    }
    with pytest.raises(tool.RoadmapError, match="upstream-only-slug"):
        tool.check_audits(ROADMAP_TEXT, indexes)
    tool.check_audits(ROADMAP_TEXT, indexes, upstream_texts=[UPSTREAM_TEXT])


def test_cli_reads_a_named_roadmap_and_upstream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downstream = tmp_path / "roadmap-next.md"
    upstream = tmp_path / "roadmap.md"
    downstream.write_text(
        state.sync_text(
            DOWNSTREAM_TEXT, running={}, upstream=state.upstream_index([UPSTREAM_TEXT])
        ).replace("| 1 | — | QST900 | QST903 |", "| 1 | — | QST900 | — |")
    )
    upstream.write_text(UPSTREAM_TEXT)
    args = ["--roadmap", str(downstream), "--upstream", str(upstream)]
    assert tool.main(["check", *args]) == 0
    assert tool.main(["check", "--roadmap", str(downstream)]) == 1
    assert tool.main(["sync", "--check", *args]) == 1
    monkeypatch.setattr(tool, "list_worktrees", lambda root=tool.ROOT: [])
    monkeypatch.setattr(tool, "_repo_relative", lambda path: "docs/technical/roadmap-next.md")
    assert tool.main(["sync", "--base", "v91", *args]) == 0
    assert "| 1 | — | QST900 | QST903 |" in downstream.read_text()
    assert tool.main(["sync", "--check", *args]) == 0


def test_ready_base_option_changes_running_evidence(tmp_path: Path) -> None:
    worktree = _git_worktree(tmp_path)
    _git(
        worktree.path,
        "-c",
        "user.email=tests@example.com",
        "-c",
        "user.name=Tests",
        "commit",
        "--allow-empty",
        "-m",
        "delivery",
    )
    _git(worktree.path, "branch", "v91")
    roadmap = state.parse(ROADMAP_TEXT)
    default = tool.ready_report(roadmap, tracked=set(), worktrees=[worktree])
    assert default["tracks"][0]["status"] == "RUNNING"
    lane = tool.ready_report(roadmap, tracked=set(), worktrees=[worktree], base="v91")
    assert lane["base_branch"] == "v91"
    assert lane["tracks"][0]["status"] == "IDLE"


def test_state_markers_skip_a_track_with_no_queued_work(tmp_path: Path) -> None:
    worktree = _git_worktree(tmp_path, "3")
    (worktree.path / "dirty.txt").write_text("busy on the other board")
    markers = tool.state_markers(state.parse(ROADMAP_TEXT), [worktree], "v90")
    assert "3" not in markers
    busy = ROADMAP_TEXT.replace("| 3 | — | — | — |", "| 3 | — | — | QST903 |").replace(
        "| QST903 | Later delivery | 1 |", "| QST903 | Later delivery | 3 |"
    )
    markers = tool.state_markers(state.parse(busy), [worktree], "v90")
    assert markers["3"].startswith("in progress in")


def _id_tree(tmp_path: Path, files: dict[str, str]) -> list[str]:
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return sorted(files)


def test_ticket_ids_live_tree() -> None:
    ids.check_ids(tool.tracked_files(ROOT))


def test_ticket_ids_cli_live_tree() -> None:
    assert tool.main(["check-ids"]) == 0


def test_ticket_ids_exceptions_match_the_live_tree() -> None:
    tracked = tool.tracked_files(ROOT)
    for relative, values in ids.load_exceptions(ROOT).items():
        assert relative in tracked, relative
        text = (ROOT / relative).read_text(encoding="utf-8")
        present = {match.group(0).lower() for match in ids.TICKET_RE.finditer(text)}
        present |= {match.group(0).lower() for match in ids.TICKET_RE.finditer(relative)}
        assert values <= present, (relative, sorted(values - present))


def test_ticket_ids_derive_keeps_from_the_documented_inventory(
    tmp_path: Path,
) -> None:
    doc = (
        "# Ticket-ID exceptions\n\n"
        "## Enumerated step-identity keeps\n\n"
        "- Keep `sa365-tailwind4-theme` in "
        "`docs/technical/generated_file_ownership.md`.\n"
    )
    tracked = _id_tree(
        tmp_path,
        {
            "docs/planning/ticket-id-exceptions.md": doc,
            "docs/technical/generated_file_ownership.md": (
                "Adopt through the `sa365-tailwind4-theme` step.\n"
            ),
        },
    )
    assert ids.ticket_id_problems(tmp_path, tracked) == []
    withdrawn = doc.replace(
        "- Keep `sa365-tailwind4-theme` in `docs/technical/generated_file_ownership.md`.",
        "- Keep `sa999` in `other.md`.",
    )
    (tmp_path / "docs/planning/ticket-id-exceptions.md").write_text(withdrawn)
    problems = ids.ticket_id_problems(tmp_path, tracked)
    assert problems == [
        "docs/technical/generated_file_ownership.md:1: carries ticket id 'sa365-tailwind4-theme'"
    ]


def test_ticket_ids_require_an_explicit_keep_for_the_detector(
    tmp_path: Path,
) -> None:
    tracked = _id_tree(
        tmp_path,
        {
            "docs/planning/ticket-id-exceptions.md": (
                "# Ticket-ID exceptions\n\n"
                "## Enumerated step-identity keeps\n\n"
                "- Keep `sa365-tailwind4-theme` in "
                "`docs/technical/generated_file_ownership.md`.\n"
            ),
            "docs/technical/generated_file_ownership.md": (
                "Adopt through the `sa365-tailwind4-theme` step.\n"
            ),
            "scripts/_roadmap_ids.py": "# sa365-tailwind4-theme note\n",
        },
    )
    problems = ids.ticket_id_problems(tmp_path, tracked)
    assert problems == ["scripts/_roadmap_ids.py:1: carries ticket id 'sa365-tailwind4-theme'"]


@pytest.mark.parametrize(
    "content",
    [
        "# SA999 legacy reason\n",
        "# sa999-widget behaviour\n",
        "_sa999_fixture = 1\n",
        "class TestWidgetSA999:\n    pass\n",
    ],
)
def test_ticket_ids_reject_added_ids(tmp_path: Path, content: str) -> None:
    tracked = _id_tree(tmp_path, {"widget.py": content})
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert len(problems) == 1
    assert "widget.py:1" in problems[0]
    with pytest.raises(tool.RoadmapError, match="SA999|sa999"):
        ids.check_ids(tracked, root=tmp_path, exceptions={})


def test_ticket_ids_reject_an_id_in_a_path(tmp_path: Path) -> None:
    tracked = _id_tree(tmp_path, {"test_sa999_widget.py": "x = 1\n"})
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert problems == ["test_sa999_widget.py: ticket id in path: 'sa999'"]


def test_ticket_ids_reject_a_preserved_spelling_in_unrelated_prose(
    tmp_path: Path,
) -> None:
    keeps = {
        "quickscale_core/src/quickscale_core/data/project_contract.yml": frozenset(
            {"sa365-tailwind4-theme"}
        ),
        "docs/technical/generated_file_ownership.md": frozenset({"sa365-tailwind4-theme"}),
    }
    tracked = _id_tree(
        tmp_path,
        {
            "quickscale_core/src/quickscale_core/data/project_contract.yml": (
                "steps:\n  - id: sa365-tailwind4-theme\n"
            ),
            "docs/technical/generated_file_ownership.md": (
                "Adopt through the `sa365-tailwind4-theme` step.\n"
            ),
            "docs/index.md": (
                "This page is a follow-up to sa365-tailwind4-theme and is not adoption guidance.\n"
            ),
            "widget.py": 'STEP = "sa365-tailwind4-theme-v999"\n',
        },
    )
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions=keeps)
    assert problems == [
        "docs/index.md:1: carries ticket id 'sa365-tailwind4-theme'",
        "widget.py:1: carries ticket id 'sa365-tailwind4-theme-v999'",
    ]


def test_ticket_ids_scope_exceptions_to_their_path(tmp_path: Path) -> None:
    tracked = _id_tree(
        tmp_path,
        {
            "scripts/test_e2e.sh": (
                "label=com.quickscale.image-contract=sa142\n# SA142-QST999 follow-up\n"
            ),
            "widget.py": "# sa142 image contract\n",
        },
    )
    problems = ids.ticket_id_problems(
        tmp_path, tracked, exceptions={"scripts/test_e2e.sh": frozenset({"sa142"})}
    )
    assert problems == [
        "scripts/test_e2e.sh:2: carries ticket id 'SA142-QST999'",
        "widget.py:1: carries ticket id 'sa142'",
    ]


def test_ticket_ids_reject_an_id_in_a_binary_asset_name(tmp_path: Path) -> None:
    tracked = _id_tree(tmp_path, {"docs/assets/logo_QST999.png": "not a png\n"})
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert problems == ["docs/assets/logo_QST999.png: ticket id in path: 'QST999'"]


def test_ticket_ids_never_follow_a_tracked_symlink(tmp_path: Path) -> None:
    tracked = _id_tree(tmp_path, {"widget.py": "# SA999 legacy reason\n"})
    link = tmp_path / "bin" / "python"
    link.parent.mkdir(parents=True)
    link.symlink_to("/nonexistent/interpreter-424242")
    tracked.append("bin/python")
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert problems == ["widget.py:1: carries ticket id 'SA999'"]


def test_ticket_ids_scan_repository_text_beyond_source_suffixes(
    tmp_path: Path,
) -> None:
    tracked = _id_tree(
        tmp_path,
        {
            ".gitignore": "# local artifacts from QST999\n",
            "scripts/gates.mk": "# gate fan-out (SA999)\n",
        },
    )
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert problems == [
        ".gitignore:1: carries ticket id 'QST999'",
        "scripts/gates.mk:1: carries ticket id 'SA999'",
    ]


def test_ticket_ids_do_not_blanket_exempt_self_tests_or_declaration(
    tmp_path: Path,
) -> None:
    added = "QST" + "424242"
    tracked = _id_tree(
        tmp_path,
        {
            "scripts/test_roadmap_tool.py": f"# TODO({added}): remove this\n",
            "quickscale_core/src/quickscale_core/data/project_contract.yml": (
                f"# compatibility note ({added})\nsteps: []\n"
            ),
        },
    )
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert len(problems) == 2
    assert all(added in problem for problem in problems)


def test_ticket_ids_scan_unreleased_changelog_but_not_released_history(
    tmp_path: Path,
) -> None:
    added = "QST" + "424242"
    tracked = _id_tree(
        tmp_path,
        {
            "CHANGELOG.md": (
                "# Changelog\n\n"
                "- v0.91.0 — planned, not published\n"
                f"  - **Planned.** A follow-up ({added}).\n\n"
                "- v0.90.0 — released 2026-01-01\n"
                f"  - **Shipped.** A historical follow-up ({added}).\n"
            )
        },
    )
    problems = ids.ticket_id_problems(tmp_path, tracked, exceptions={})
    assert problems == [f"CHANGELOG.md:4: carries ticket id '{added}'"]


def test_ticket_ids_allow_allowed_paths_and_ordinary_words(tmp_path: Path) -> None:
    tracked = _id_tree(
        tmp_path,
        {
            "docs/technical/roadmap.md": "# SA999 in the roadmap\n",
            "docs/planning/notes.md": "# SA999 in planning\n",
            "widget.py": "# visa42 is an ordinary word\n",
        },
    )
    assert ids.ticket_id_problems(tmp_path, tracked, exceptions={}) == []
