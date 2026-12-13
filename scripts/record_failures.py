#!/usr/bin/env python3
"""
Failure replay for local iteration.

`make ci` and the E2E runner buffer or interleave their output, so after a long
run the failing tests are somewhere in a wall of text and the command that
re-runs just those has to be reconstructed by hand.  This helper removes that
step.

No new dependency is involved: pytest already records failing node ids in
`.pytest_cache/v/cache/lastfailed` under each rootdir.  ``record`` snapshots
those caches together with the CI stage that failed and writes
`.quickscale/last-failures.json`; ``replay`` turns that file back into the exact
``make`` commands (``make retry`` runs them).

The file keeps one record per stage, so a coverage failure and an integration
failure stay replayable together.  ``replay --stage-map`` names each command's
originating entries or stage fallback, so ``make retry`` can keep only what
still fails (dropping a fixed entry inside a still-red stage) and drop the
rest; a green retry clears every record it replayed.  A legacy single-record
file is still read.

``record --fallback-only`` records only a stage's own rerun command, for a
step whose setup a focused node-id command would skip (each ``make
ci-github`` hosted-parity step records one).  ``forget --stage`` drops the
named stages' records when that step passes again; with ``--recorded-before``
it drops only the ones an earlier run wrote, so a failing lane keeps what it
just recorded.  ``stages`` lists the recorded stage names.

The local-CI coverage and integration stages run concurrently, so each records
with ``--include-paths``/``--exclude-paths`` over the test paths it owns: a
failure another stage produced is not attributed to both records.  A stage
whose default rerun would not re-create the paired setup (the local-CI
integration stage's backups handoff) records ``--fallback``/``--always-fallback``
so the paired command replays even when individual node ids exist.

Known limitations: stages that run pytest with ``-p no:cacheprovider``
(``check-gate-suites``, ``test-postgres-provisioning``) write no cache, so those
produce a stage-level repro command rather than individual node ids.  Record
timestamps have whole-second resolution, so a record written in the second a
retry starts is conservatively kept and may replay once more.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from datetime import UTC, datetime
from pathlib import Path

import _record_failures_replay as _replay

REPO_ROOT = Path(__file__).resolve().parents[1]
# The override keeps hermetic controls from touching the checkout's record.
_FAILURE_RECORD_OVERRIDE = os.environ.get("_QS_FAILURE_RECORD")
RECORD_PATH = (
    Path(_FAILURE_RECORD_OVERRIDE)
    if _FAILURE_RECORD_OVERRIDE
    else REPO_ROOT / ".quickscale" / "last-failures.json"
)

STAGE_FALLBACK = {
    "install": "make ci ONLY=install",
    "static": "make ci ONLY=static",
    "coverage": "make ci ONLY=coverage",
    "integration": "make ci ONLY=integration",
    "e2e": "make test-e2e",
    "unit": "make test-unit",
}

RECORD_VERSION = 2

# Failed module names are interpolated into replay commands, so anything
# but a bare slug is refused at this boundary.
_MODULE_SLUG = re.compile(r"[A-Za-z0-9_-]+")


def _read_records() -> list[dict]:
    """Load the stage records; a legacy single-record file maps to one record."""
    if not RECORD_PATH.is_file():
        return []
    data = json.loads(RECORD_PATH.read_text(encoding="utf-8"))
    if isinstance(data, dict) and isinstance(data.get("records"), list):
        return [record for record in data["records"] if isinstance(record, dict)]
    if isinstance(data, dict) and isinstance(data.get("stage"), str):
        return [data]
    raise ValueError("unrecognized failure-record shape")


def _write_records(records: list[dict]) -> None:
    RECORD_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {"version": RECORD_VERSION, "records": records}
    RECORD_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def _recorded_before(record: dict, since: float) -> bool:
    """Return True when the record predates the run that may have replayed it."""
    try:
        return datetime.fromisoformat(str(record.get("recorded_at"))).timestamp() < since
    except ValueError:
        return True


def _upsert_record(records: list[dict], record: dict) -> list[dict]:
    """Replace the stage's record in place, or append a first record for it."""
    updated: list[dict] = []
    replaced = False
    for existing in records:
        if existing.get("stage") == record["stage"]:
            updated.append(record)
            replaced = True
        else:
            updated.append(existing)
    if not replaced:
        updated.append(record)
    return updated


def _roots() -> list[tuple[str, Path]]:
    """Every pytest rootdir that keeps its own cache, as (kind, path)."""
    roots: list[tuple[str, Path]] = [
        ("core", REPO_ROOT / "quickscale_core"),
        ("cli", REPO_ROOT / "quickscale_cli"),
        ("ui", REPO_ROOT / "quickscale_ui"),
    ]
    modules_dir = REPO_ROOT / "quickscale_modules"
    if modules_dir.is_dir():
        for module in sorted(modules_dir.iterdir()):
            if (module / "tests").is_dir():
                roots.append(("module", module))
    return roots


def _read_lastfailed(root: Path, since: float | None = None) -> list[str]:
    cache = root / ".pytest_cache" / "v" / "cache" / "lastfailed"
    if not cache.is_file():
        return []
    if since is not None:
        # pytest keeps lastfailed until a run clears it, so a cache untouched by
        # the run we are recording holds failures from some earlier, unrelated
        # session. Replaying those would be actively misleading, so anything
        # older than the stage start is ignored.
        try:
            if cache.stat().st_mtime < since:
                return []
        except OSError:
            return []
    try:
        data = json.loads(cache.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return []
    if not isinstance(data, dict):
        return []
    # Keys are node ids relative to the rootdir; values are truthy for failures.
    return sorted(str(key) for key, value in data.items() if value)


def _repo_test_path(kind: str, root: Path, node_id: str) -> str:
    """
    Return a cache node id as a repository-relative test file path.

    Package and module caches record ids relative to their own root, while the
    repository-root cache already records repository-relative paths.  Local-CI
    stage recording uses this to attribute a failure to the stage that ran it
    when two stages share the checkout.
    """
    path = node_id.split("::", 1)[0]
    if kind in {"core", "cli", "ui", "module"}:
        return f"{root.relative_to(REPO_ROOT).as_posix()}/{path}"
    return path


def _path_prefixes(value: str) -> tuple[str, ...]:
    """Normalise a comma-separated path-prefix option to trailing-slash prefixes."""
    prefixes: list[str] = []
    for part in value.split(","):
        prefix = part.strip()
        if not prefix:
            continue
        prefixes.append(prefix.rstrip("/") + "/")
    return tuple(prefixes)


def _path_selected(
    path: str, include_paths: tuple[str, ...], exclude_paths: tuple[str, ...]
) -> bool:
    """Apply a stage's include/exclude path scope to one repository-relative path."""
    if exclude_paths and any(path.startswith(prefix) for prefix in exclude_paths):
        return False
    if include_paths and not any(path.startswith(prefix) for prefix in include_paths):
        return False
    return True


def _test_names(node_ids: list[str]) -> list[str]:
    """
    Reduce node ids to bare test-function names for a ``-k`` expression.

    ``-k`` is used rather than raw node ids because the make targets already
    pass a test *directory* as pytest's positional argument; appending a node id
    would add a second selection instead of narrowing the first.  Parametrised
    ids are trimmed to the function name, and a name that also exists in another
    file may pull in that sibling too -- an over-selection that still runs in
    seconds, which is the point.
    """
    names: list[str] = []
    for node_id in node_ids:
        name = node_id.rsplit("::", 1)[-1]
        name = name.split("[", 1)[0].strip()
        if name and name not in names:
            names.append(name)
    return names


def _repro(stage: str, kind: str, root: Path, names: list[str]) -> str:
    """
    Build the make command that re-runs one rootdir's failures.

    The target is chosen from the rootdir kind rather than from the stage:
    `make test-integration` only runs module suites, so a core or CLI failure
    must map to `test-unit` (or `test-e2e`) whatever stage surfaced it.  A node
    id the repository-root cache does not attribute to a package keeps the
    all-section unit target.
    """
    if kind == "module":
        parts = ["make", "test-integration", f"MODULE={root.name}"]
    elif kind == "coverage-root":
        parts = ["make", "test"]
    elif kind.startswith("coverage-"):
        parts = ["make", "test", f"SECTIONS={kind.removeprefix('coverage-')}"]
    elif kind == "root":
        parts = ["make", "test-unit"]
    elif stage == "e2e":
        parts = ["make", "test-e2e"]
    else:
        parts = ["make", "test-unit", f"SECTIONS={kind}"]
    keyword = " or ".join(names)
    if keyword:
        parts.append(f"K={shlex.quote(keyword)}")
    return " ".join(parts)


def _root_groups(node_ids: list[str]) -> list[tuple[str, str | None, Path, list[str]]]:
    """
    Group repository-root cache node ids by the package root their path names.

    The combined coverage phase runs one pytest invocation for
    ``quickscale_core/tests`` and ``quickscale_cli/tests`` from the repository
    root, so its cache holds ids for both packages (and, for any other
    root-run lane, modules too).  Each group replays through its own target.
    """
    groups: dict[tuple[str, str | None, Path], list[str]] = {}
    for node_id in node_ids:
        parts = Path(node_id.split("::", 1)[0]).parts
        if len(parts) >= 3 and parts[0] == "quickscale_modules":
            module = parts[1]
            key: tuple[str, str | None, Path] = (
                "module",
                module,
                REPO_ROOT / "quickscale_modules" / module,
            )
        elif parts and parts[0] in {"quickscale_core", "quickscale_cli", "quickscale_ui"}:
            package = parts[0]
            # The combined coverage phase runs its package tests with the
            # wider "not e2e" marker, so replay through `make test`, which
            # keeps integration-marked core/CLI/UI tests selectable.
            key = (
                f"coverage-{package.removeprefix('quickscale_')}",
                None,
                REPO_ROOT / package,
            )
        else:
            key = ("coverage-root", None, REPO_ROOT)
        groups.setdefault(key, []).append(node_id)
    return [(kind, module, root, ids) for (kind, module, root), ids in groups.items()]


def _entry_repro(
    stage: str,
    kind: str,
    root: Path,
    node_ids: list[str],
    fallback_repro: str | None = None,
) -> str:
    """
    Build a group's rerun command.

    pytest records a collection error under its file path rather than a
    ``::``-separated node id, which a ``-k`` expression cannot match.  A
    collection error therefore replays the originating stage's effective
    fallback (the recorded ``--fallback`` when one is configured, so paired CI
    keeps its single backups handoff), whose settings match the lane that saw
    it, instead of a stricter focused target.
    """
    if any("::" not in node_id for node_id in node_ids):
        if stage == "unit":
            # Section-scoped replays instead of one shared fallback.
            return _repro(stage, kind, root, [])
        return fallback_repro or STAGE_FALLBACK.get(stage, "make ci")
    return _repro(stage, kind, root, _test_names(node_ids))


def _add_entry(entries: list[dict], seen_repros: set[str], entry: dict) -> None:
    """Append one entry unless the same rerun command is already present."""
    repro = entry["repro"]
    if repro in seen_repros:
        return
    seen_repros.add(repro)
    entries.append(entry)


def _read_name_lines(name_file: Path | None, *, strip: bool = True) -> list[str]:
    """Read the deduplicated, sorted lines of a name-list file."""
    if name_file is None or not name_file.is_file():
        return []
    try:
        lines = name_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return sorted({line.strip() if strip else line for line in lines if line.strip()})


def _failed_modules(failed_modules_file: Path | None) -> list[str]:
    """Failed module names exactly as written (padding is not sanitized away)."""
    return _read_name_lines(failed_modules_file, strip=False)


def _add_failed_module_entries(
    entries: list[dict],
    seen_repros: set[str],
    seen_modules: set[str],
    stage: str,
    failed_modules_file: Path | None,
) -> None:
    """Add a replay entry per failed module that left no cached node ids."""
    for name in _failed_modules(failed_modules_file):
        if name in seen_modules or not _MODULE_SLUG.fullmatch(name):
            continue
        root = REPO_ROOT / "quickscale_modules" / name
        _add_entry(
            entries,
            seen_repros,
            {
                "kind": "module",
                "root": f"quickscale_modules/{name}",
                "module": name,
                "ids": [],
                "repro": _repro(stage, "module", root, []),
            },
        )


def _collect(
    stage: str,
    since: float | None = None,
    failed_sections_file: Path | None = None,
    include_paths: tuple[str, ...] = (),
    exclude_paths: tuple[str, ...] = (),
    fallback_repro: str | None = None,
    always_fallback: bool = False,
    failed_modules_file: Path | None = None,
) -> dict:
    entries: list[dict] = []
    seen_repros: set[str] = set()
    seen_kinds: set[str] = set()
    seen_modules: set[str] = set()
    failed_module_names = set(_failed_modules(failed_modules_file))
    effective_fallback = fallback_repro or STAGE_FALLBACK.get(stage, "make ci")
    for kind, root in _roots():
        node_ids = [
            node_id
            for node_id in _read_lastfailed(root, since)
            if _path_selected(_repo_test_path(kind, root, node_id), include_paths, exclude_paths)
        ]
        if not node_ids:
            continue
        if _replay._is_named_collection_error(kind, root.name, node_ids, failed_module_names):
            continue
        _add_entry(
            entries,
            seen_repros,
            {
                "kind": kind,
                "root": str(root.relative_to(REPO_ROOT)),
                "module": root.name if kind == "module" else None,
                "ids": node_ids,
                "repro": _entry_repro(stage, kind, root, node_ids, effective_fallback),
            },
        )
        seen_kinds.add(kind)
        if kind == "module":
            seen_modules.add(root.name)
    root_node_ids = [
        node_id
        for node_id in _read_lastfailed(REPO_ROOT, since)
        if _path_selected(node_id.split("::", 1)[0], include_paths, exclude_paths)
    ]
    for kind, module, root, node_ids in _root_groups(root_node_ids):
        if _replay._is_named_collection_error(kind, module, node_ids, failed_module_names):
            continue
        _add_entry(
            entries,
            seen_repros,
            {
                "kind": kind,
                "root": "." if root == REPO_ROOT else str(root.relative_to(REPO_ROOT)),
                "module": module,
                "ids": node_ids,
                "repro": _entry_repro(stage, kind, root, node_ids, effective_fallback),
            },
        )
        seen_kinds.add(kind.removeprefix("coverage-"))
        if kind == "module" and module is not None:
            seen_modules.add(module)
    roots_by_kind = dict(_roots())
    for kind in _read_name_lines(failed_sections_file):
        if kind in seen_kinds or kind not in roots_by_kind:
            continue
        root = roots_by_kind[kind]
        _add_entry(
            entries,
            seen_repros,
            {
                "kind": kind,
                "root": str(root.relative_to(REPO_ROOT)),
                "module": None,
                "ids": [],
                "repro": _repro(stage, kind, root, []),
            },
        )
    _add_failed_module_entries(entries, seen_repros, seen_modules, stage, failed_modules_file)
    record = {
        "stage": stage,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "entries": entries,
        "fallback_repro": effective_fallback,
    }
    if always_fallback:
        record["always_fallback"] = True
    return record


def _cmd_record(args: argparse.Namespace) -> int:
    try:
        records = _read_records()
    except OSError, ValueError:
        # Recording is a convenience; a corrupt record must not fail the stage.
        records = []
    if args.fallback_only:
        # The step's own command is the only faithful rerun (it owns setup a
        # focused node-id command would skip), so no pytest cache is read.
        record = {
            "stage": args.stage,
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "entries": [],
            "fallback_repro": args.fallback or STAGE_FALLBACK.get(args.stage, "make ci"),
        }
    else:
        record = _collect(
            args.stage,
            args.since,
            args.failed_sections_file,
            _path_prefixes(args.include_paths),
            _path_prefixes(args.exclude_paths),
            args.fallback or None,
            args.always_fallback,
            args.failed_modules_file,
        )
    if args.clear_when_empty and not record["entries"]:
        if args.since is None:
            records = []
        else:
            # The run replayed every record older than its start.
            records = [record for record in records if not _recorded_before(record, args.since)]
        if not records:
            try:
                RECORD_PATH.unlink()
            except FileNotFoundError:
                pass
            print("No failures recorded — cleared the failure record.")
            return 0
        _write_records(records)
        stages = ", ".join(str(item.get("stage", "unknown")) for item in records)
        print(f"Cleared the replayed failures — kept newer record(s): {stages}.")
        return 0
    records = _upsert_record(records, record)
    _write_records(records)
    count = sum(len(item.get("ids", [])) for item in record["entries"])
    if count:
        print(f"Recorded {count} failing test(s) — re-run them with: make retry")
    elif record["entries"]:
        sections = ", ".join(entry["kind"] for entry in record["entries"])
        print(f"Recorded failing section(s) {sections} — re-run them with: make retry")
    else:
        # No cache means the stage failed outside pytest, or ran with
        # -p no:cacheprovider. The stage-level command is still worth having.
        print("No fresh pytest failure cache found — re-run the stage with: make retry")
    return 0


def _cmd_forget(args: argparse.Namespace) -> int:
    """Drop the named stages' records, leaving every other stage's record in place."""
    if not RECORD_PATH.is_file():
        return 0
    try:
        records = _read_records()
    except (OSError, ValueError) as exc:
        print(f"ERROR: unreadable {RECORD_PATH}: {exc}", file=sys.stderr)
        return 2
    kept = [
        record
        for record in records
        if record.get("stage") not in args.stage
        or (args.recorded_before is not None and not _recorded_before(record, args.recorded_before))
    ]
    if len(kept) == len(records):
        return 0
    if kept:
        _write_records(kept)
    else:
        RECORD_PATH.unlink(missing_ok=True)
    return 0


def _cmd_stages(_args: argparse.Namespace) -> int:
    """Print every recorded stage name, one per line."""
    try:
        records = _read_records()
    except (OSError, ValueError) as exc:
        print(f"ERROR: unreadable {RECORD_PATH}: {exc}", file=sys.stderr)
        return 2
    for record in records:
        if isinstance(record.get("stage"), str):
            print(record["stage"])
    return 0


def _cmd_retain(args: argparse.Namespace) -> int:
    """Keep only the entries or stage fallbacks whose replay still failed."""
    keep = _replay._parse_keep(args.keep)
    if not RECORD_PATH.is_file():
        print("No recorded failures to retain.")
        return 0
    try:
        records = _read_records()
    except (OSError, ValueError) as exc:
        print(f"ERROR: unreadable {RECORD_PATH}: {exc}", file=sys.stderr)
        return 2
    retained: list[dict] = []
    for record in records:
        if args.since is not None and not _recorded_before(record, args.since):
            # Written while the retry ran, so it was not replayed; selectors
            # from the older snapshot do not describe this record.
            retained.append(record)
            continue
        stage = str(record.get("stage", "unknown"))
        selectors = keep.get(stage)
        if selectors is None:
            continue
        entries = record.get("entries", [])
        if not entries:
            retained.append(record)
            continue
        kept_entries = [
            entry for index, entry in enumerate(entries) if f"entry:{index}" in selectors
        ]
        if "fallback" in selectors:
            # The stage fallback still fails.  Keep it, and keep only the
            # focused entries that also still failed: an entry that passed
            # must not ride along with the fallback.
            retained.append({**record, "entries": kept_entries})
            continue
        if kept_entries:
            kept = {**record, "entries": kept_entries}
            # The stage fallback passed; do not replay it again.
            kept.pop("always_fallback", None)
            retained.append(kept)
    if retained:
        _write_records(retained)
        stages = ", ".join(str(item.get("stage", "unknown")) for item in retained)
        print(f"Kept the still-failing record(s): {stages}.")
    else:
        try:
            RECORD_PATH.unlink()
        except FileNotFoundError:
            pass
        print("Cleared the failure record.")
    return 0


def _print_replay(records: list[dict], commands: list[str]) -> None:
    """Print the readable replay summary for a non-quiet caller."""
    if len(records) == 1 and not records[0].get("entries"):
        print("No individual failing tests were recorded.")
        print(f"Nearest re-run: {commands[0]}")
        return
    stages = ", ".join(str(record.get("stage", "unknown")) for record in records)
    recorded = records[-1].get("recorded_at", "unknown")
    print(f"Last failing stage(s): {stages} (recorded {recorded})")
    for record in records:
        for entry in record.get("entries", []):
            print(f"  {entry['root']}: {len(entry['ids'])} failing")
    print("")
    for command in commands:
        print(command)


def _cmd_replay(args: argparse.Namespace) -> int:
    if not RECORD_PATH.is_file():
        # Deliberately not falling back to a live cache scan: pytest keeps
        # lastfailed until a run clears it, so an unbounded scan would happily
        # replay failures from days ago as if they were current.
        message = (
            "No recorded failures. Run `make ci` (or a make test target) first; "
            "the failing stage writes .quickscale/last-failures.json."
        )
        if args.quiet:
            return 0
        print(message)
        return 0

    try:
        records = _read_records()
    except (OSError, ValueError) as exc:
        print(f"ERROR: unreadable {RECORD_PATH}: {exc}", file=sys.stderr)
        return 2

    if args.stage_map:
        for line in _replay._stage_map_lines(records):
            print(line)
        return 0

    # One failing root record is enough; two stages can snapshot the same cache.
    commands = list(
        dict.fromkeys(command for record in records for command in _replay._record_commands(record))
    )
    if not commands:
        message = "No recorded failures. Run `make ci` (or a make test target) first."
        if args.quiet:
            return 0
        print(message)
        return 0

    if args.quiet:
        for command in commands:
            print(command)
        return 0

    _print_replay(records, commands)
    return 0


def _cmd_stage(args: argparse.Namespace) -> int:
    """Print the newest recorded stage so a retry can re-record with its mapping."""
    if not RECORD_PATH.is_file():
        print("unit")
        return 0
    try:
        records = _read_records()
    except (OSError, ValueError) as exc:
        print(f"ERROR: unreadable {RECORD_PATH}: {exc}", file=sys.stderr)
        return 2
    if not records:
        print("unit")
        return 0
    newest = records[0]
    for record in records[1:]:
        if str(record.get("recorded_at") or "") >= str(newest.get("recorded_at") or ""):
            newest = record
    print(newest.get("stage") or "unit")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    record = sub.add_parser("record", help="snapshot pytest failure caches")
    record.add_argument("--stage", default="unit", help="CI stage that failed")
    record.add_argument(
        "--since",
        type=float,
        default=None,
        help="ignore failure caches not modified at or after this epoch time",
    )
    record.add_argument(
        "--failed-sections-file",
        type=Path,
        default=None,
        help=(
            "file listing unit sections that failed without failing node ids "
            "(for example a section that missed its coverage threshold)"
        ),
    )
    record.add_argument(
        "--clear-when-empty",
        action="store_true",
        help="remove the record instead of writing a stage fallback when no failure remains",
    )
    record.add_argument(
        "--include-paths",
        default="",
        help=(
            "comma-separated repository-relative path prefixes to record; empty records every path"
        ),
    )
    record.add_argument(
        "--exclude-paths",
        default="",
        help="comma-separated repository-relative path prefixes to ignore",
    )
    record.add_argument(
        "--fallback",
        default="",
        help="stage-level rerun command to record instead of the built-in stage fallback",
    )
    record.add_argument(
        "--always-fallback",
        action="store_true",
        help="replay the stage fallback even when individual node ids were recorded",
    )
    record.add_argument(
        "--fallback-only",
        action="store_true",
        help="record only the stage fallback command and read no pytest cache",
    )
    record.add_argument(
        "--failed-modules-file",
        type=Path,
        help="integration modules that failed without a pytest failure cache",
    )
    record.set_defaults(func=_cmd_record)

    forget = sub.add_parser("forget", help="drop stages' records (they passed)")
    forget.add_argument(
        "--stage",
        required=True,
        action="append",
        help="stage whose record to drop; repeat for several",
    )
    forget.add_argument(
        "--recorded-before",
        type=float,
        default=None,
        metavar="EPOCH",
        help="drop only records written before this Unix time (an earlier run's)",
    )
    forget.set_defaults(func=_cmd_forget)

    stages = sub.add_parser("stages", help="print the recorded stage names")
    stages.set_defaults(func=_cmd_stages)

    replay = sub.add_parser("replay", help="print the commands that re-run the failures")
    replay.add_argument(
        "--quiet",
        action="store_true",
        help="print only the commands, one per line (used by `make retry`)",
    )
    replay.add_argument(
        "--stage-map",
        action="store_true",
        help="prefix each command with its record's stage, tab-separated (used by `make retry`)",
    )
    replay.set_defaults(func=_cmd_replay)

    stage = sub.add_parser("stage", help="print the recorded stage")
    stage.set_defaults(func=_cmd_stage)

    retain = sub.add_parser("retain", help="keep only what still failed")
    retain.add_argument(
        "--keep",
        default="",
        help=(
            "comma-separated stage:selector tokens that still failed (entry:<index> or fallback)"
        ),
    )
    retain.add_argument(
        "--since",
        type=float,
        default=None,
        help="also keep records recorded at or after this epoch time (not replayed)",
    )
    retain.set_defaults(func=_cmd_retain)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
