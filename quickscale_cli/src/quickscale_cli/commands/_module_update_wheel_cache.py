"""Wheel-cache staging helpers for the module update flow.

Implementation detail of :mod:`quickscale_cli.commands._module_update_io`,
which re-exports these names so existing import paths keep working.
"""

import subprocess
from pathlib import Path
import tomllib
from typing import Any

import quickscale_cli.commands._module_update_journal as _module_update_journal


def _referenced_wheel_paths(module_names: list[str]) -> list[Path]:
    """Return wheel-cache files the current project pins reference.

    The set commit stages exactly those artifacts: a wheel the final
    pins do not reference (a rejected candidate left in the cache by an
    interrupted run) never enters Git through an update.  Module pins
    are read from the same install path dependency sync resolves,
    including the nested ``quickscale_modules/<name>`` layout.
    """
    from quickscale_cli.utils._dependency_io import (
        _load_poetry_dependencies,
        _load_toml_file,
        resolve_embedded_module_install_path,
    )

    root = Path.cwd().resolve()
    seen: dict[str, Path] = {}

    def _collect(pyproject_path: Path) -> None:
        if not pyproject_path.is_file():
            return
        dependencies = _load_poetry_dependencies(
            pyproject_path, _load_toml_file(pyproject_path)
        )
        for dep_value in dependencies.values():
            if not isinstance(dep_value, dict):
                continue
            raw_path = dep_value.get("path")
            if not isinstance(raw_path, str) or not raw_path.lower().endswith(".whl"):
                continue
            candidate = Path(raw_path)
            resolved = (
                (pyproject_path.parent / candidate).resolve()
                if not candidate.is_absolute()
                else candidate.resolve()
            )
            try:
                relative = resolved.relative_to(root)
            except ValueError:
                continue
            if relative.parts[:2] == (".quickscale", "wheels"):
                seen.setdefault(relative.as_posix(), relative)

    _collect(Path("pyproject.toml"))
    for module_name in module_names:
        install_path = resolve_embedded_module_install_path(root, module_name)
        if install_path is not None:
            _collect(install_path / "pyproject.toml")
    return list(seen.values())


def _unstage_wheel_cache(project_path: Path) -> None:
    """Unstage staged wheel-cache entries so a rollback commit cannot sweep them in.

    An interrupted set commit may already have staged a candidate wheel.
    The rollback commit must contain only restored paths: a wheel swept
    into it would make the next resume classify its own recovery commit
    as foreign.  Unstaging leaves the files in the worktree, still owned
    per file by their journal receipts, for the resumed set commit to
    stage again.
    """
    staged = subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "ls-files", "--cached", "--", ".quickscale/wheels"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        capture_output=True,
        text=True,
        check=True,
    )
    if not staged.stdout.strip():
        return
    subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
        ["git", "restore", "--staged", "--", ".quickscale/wheels"],  # noqa: S607 - PATH-resolved executable by design
        cwd=project_path,
        check=True,
        capture_output=True,
        text=True,
    )


_WHEEL_CACHE_PREFIX = ".quickscale/wheels/"


def _unreproduced_journal_wheels(project_path: Path, journal: Any) -> list[str]:
    """Return live receipted wheel paths the current wheelhouse cannot reproduce.

    A wheel the interrupted run actually published is receipted by intent
    and output digest.  An intent whose atomic rename never landed has
    no live file and needs no reproduction; a live file (receipted by
    intent or output) does.  Reproduction is exact: the wheelhouse wheel
    must reproduce the live receipted wheel's bytes, so an intent that a
    later publication superseded never accepts its superseded wheel.
    A baseline-equal wheel with a publication receipt needs exact
    reproduction too.  Publication receipts are recorded separately from
    outputs ownership history; a journal written before that separation
    cannot prove a baseline-equal wheel unpublished, so it takes the
    exact check as well and refuses when no exact wheel is available.
    Resuming without a wheelhouse holding those exact bytes would restore
    root pins while module repins keep candidate references — divergent
    pins or unowned residue — so refuse instead.
    """
    from quickscale_cli.commands._module_update_ownership import _commit_path_digest
    from quickscale_cli.utils._dependency_io import _resolve_wheelhouse_dir

    recorded, publications, publications_recorded = _journal_wheel_records(journal)
    wheelhouse = _resolve_wheelhouse_dir()
    missing: list[str] = []
    for relative in sorted(recorded):
        if not (
            relative.startswith(_WHEEL_CACHE_PREFIX)
            and relative.lower().endswith(".whl")
        ):
            continue
        if not (project_path / relative).is_file():
            continue
        baseline = _commit_path_digest(
            project_path, getattr(journal, "pre_update_head", ""), relative
        )
        live = project_path / relative
        live_digest = _module_update_journal._digest_bytes(live.read_bytes())
        if (
            live_digest == baseline
            and publications_recorded
            and live_digest not in publications.get(relative, ())
        ):
            continue
        candidate = wheelhouse / Path(relative).name if wheelhouse else None
        candidate_digest = (
            _module_update_journal._digest_bytes(candidate.read_bytes())
            if candidate is not None and candidate.is_file()
            else None
        )
        if not _wheel_is_reproduced(
            live_digest, baseline, candidate_digest, recorded[relative]
        ):
            missing.append(relative)
    return missing


def _journal_wheel_records(
    journal: Any,
) -> tuple[dict[str, set[str]], dict[str, Any], bool]:
    """Return the journal's recorded digests, publications and receipt flag."""
    recorded: dict[str, set[str]] = {}
    for relative, digests in (getattr(journal, "outputs", {}) or {}).items():
        recorded.setdefault(relative, set()).update(digests)
    publications = getattr(journal, "publications", {}) or {}
    publications_recorded = getattr(journal, "publications_recorded", False)
    for relative, digest in (getattr(journal, "intents", {}) or {}).items():
        recorded.setdefault(relative, set()).add(digest)
    return recorded, publications, publications_recorded


def _wheel_is_reproduced(
    live_digest: str,
    baseline: str,
    candidate_digest: str | None,
    recorded_digests: set[str],
) -> bool:
    """Return whether the wheelhouse candidate exactly reproduces *live_digest*.

    Baseline bytes are themselves authoritative, so an exact wheelhouse copy
    reproduces them even when an older journal recorded no ownership entry
    for the live digest; any other live digest must also be recorded.
    """
    if candidate_digest is None or candidate_digest != live_digest:
        return False
    return live_digest == baseline or live_digest in recorded_digests


def _journal_wheel_refusal(project_path: Path, journal: Any) -> str | None:
    """Return the resume refusal message for unreproduced wheels, if any."""
    unreproduced = _unreproduced_journal_wheels(project_path, journal)
    if not unreproduced:
        return None
    return (
        "The interrupted update left wheel(s) the current "  # noqa: S608
        f"wheelhouse cannot reproduce: {', '.join(unreproduced)}. "
        "Restore QS_LOCAL_WHEELHOUSE (or the staged install wheelhouse) "
        "containing those exact wheels and re-run 'quickscale update', "
        "or remove the live wheel file(s) from .quickscale/wheels "
        "and reconcile the module set manually."
    )


def _set_commit_references_wheel(
    project_path: Path, set_commit: str, journal: Any, filename: str
) -> bool:
    """Return whether any effective pyproject at *set_commit* pins the wheel.

    Staging resolves each module through the nested-first install path, so
    the proof reads exactly that pyproject per module: the nested layout
    when it exists at the set commit, otherwise the flat one.  A shadowed
    flat pyproject naming an abandoned wheel must not strand the set.
    """

    def _show(relative: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(  # noqa: S603 - fixed argv list, shell disabled
            ["git", "show", f"{set_commit}:{relative}"],  # noqa: S607
            cwd=project_path,
            capture_output=True,
            check=False,
        )

    shown_results = [_show("pyproject.toml")]
    for target in getattr(journal, "targets", ()) or ():
        nested = _show(
            f"modules/{target.name}/quickscale_modules/{target.name}/pyproject.toml"
        )
        if nested.returncode == 0:
            shown_results.append(nested)
        else:
            shown_results.append(_show(f"modules/{target.name}/pyproject.toml"))
    for shown in shown_results:
        if shown.returncode != 0:
            continue
        try:
            data = tomllib.loads(shown.stdout.decode())
        except tomllib.TOMLDecodeError, UnicodeDecodeError:
            continue
        dependencies = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
        for dep_value in dependencies.values():
            if (
                isinstance(dep_value, dict)
                and Path(str(dep_value.get("path", ""))).name == filename
            ):
                return True
    return False
