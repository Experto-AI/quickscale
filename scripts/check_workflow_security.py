#!/usr/bin/env python3
"""
Blocking workflow-security gate for the publishing supply chain.

Runs ``zizmor`` over the GitHub Actions workflows and fails on every finding at
medium severity and medium confidence or above.  That floor is exactly the
workflow-security contract:

* ``unpinned-uses`` (high severity, high confidence) -- every third-party
  ``uses:`` reference must be pinned to a full commit SHA, so a moved tag or
  branch cannot change what runs inside a job that holds a publishing identity.
* ``excessive-permissions`` (medium severity, medium confidence) -- a job that
  inherits an undeclared token scope.  That audit is satisfied by a job-level
  ``permissions:`` block, so the gate additionally requires a top-level
  ``permissions:`` declaration in every workflow it scans: the workflow-security contract is
  a workflow-level block, not merely a bounded one somewhere in the file.

With ``--generated-template`` the gate additionally renders the
generator's ``ci.yml.j2`` template offline into a scratch project and scans the
rendered workflow under the same contract, so the template cannot drift back
onto mutable action tags or lose its top-level ``permissions:`` block.  The
gate registry's ``make check-workflow-security`` recipe passes the flag; an
explicit workflow-directory argument scans only that directory.

``--no-ignores`` disables zizmor's ignore mechanism -- inline
``# zizmor: ignore[...]`` comments and any ``zizmor.yml`` ignore rules -- so the
pinning and permissions contract cannot be suppressed from inside the
repository it governs.

Advisory findings below the floor (the low-confidence ``cache-poisoning`` and
``artipacked`` notes, the informational ``template-injection`` and
``superfluous-actions`` notes) do not fail this gate.

Failure policy: a missing ``zizmor`` executable, an unparseable report, or a
report that disagrees with the process exit status fails closed as
infrastructure exit 2.  Findings fail as exit 1.  A clean tree exits 0.

``zizmor`` is a Poetry dev dependency pinned in ``pyproject.toml``; this gate
reads that pin instead of carrying its own copy, so a bump cannot leave the
gate reporting a stale version. A worktree whose ``.venv`` predates the pin
(or was never re-synced after ``poetry.lock`` changed) is missing zizmor. This
gate itself fails immediately on that, before running zizmor, with the exact
remediation (``poetry install``) rather than a bare "not found on PATH" -- and
`make check` additionally preflights this same resolution as its very first
step, so an unsynced worktree fails before lint, typecheck, or any of the
other repository gates run. A resolved executable outside the current Python
environment (a stray global install shadowing the unsynced Poetry env) is
flagged as an advisory warning, since it may not be the pinned version.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import tomllib
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WORKFLOWS = ROOT / ".github" / "workflows"
PYPROJECT_PATH = ROOT / "pyproject.toml"
EXECUTABLE = "zizmor"
INSTALL_REMEDIATION = "poetry install"
EXACT_VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
# The two named conditions of the workflow-security contract live at or above this floor; everything
# below it is advisory and must not block the pipeline.
FLOOR_ARGS = ("--min-severity", "medium", "--min-confidence", "medium")
# Inline `# zizmor: ignore[...]` comments must not be able to suppress the
# pinning or permissions contract.
IGNORE_ARGS = ("--no-ignores",)
# Scan the generator's rendered CI template in addition to the workflows
# directory.  The gate registry's recipe passes this flag.
GENERATED_TEMPLATE_FLAG = "--generated-template"
GENERATED_PROBE_SLUG = "generated_ci_probe"
COMMAND_TIMEOUT = 180.0
EXIT_FINDINGS = 1
EXIT_INFRASTRUCTURE = 2
WORKFLOW_SUFFIXES = (".yml", ".yaml")


class GateError(RuntimeError):
    """An expected gate failure, reported as infrastructure exit 2."""


def _finding_path(finding: dict[str, Any]) -> str:
    """Return the file a finding points at, or a stable placeholder."""
    for location in finding.get("locations", []):
        symbolic = location.get("symbolic") if isinstance(location, dict) else None
        key = symbolic.get("key") if isinstance(symbolic, dict) else None
        local = key.get("Local") if isinstance(key, dict) else None
        verbatim = local.get("verbatim_path") if isinstance(local, dict) else None
        if isinstance(verbatim, str) and verbatim:
            return verbatim
    return "<unknown file>"


def _finding_position(finding: dict[str, Any]) -> str:
    """Return ``row:column`` for a finding, or a stable placeholder."""
    for location in finding.get("locations", []):
        concrete = location.get("concrete") if isinstance(location, dict) else None
        point = (
            concrete.get("location", {}).get("start_point") if isinstance(concrete, dict) else None
        )
        if isinstance(point, dict) and "row" in point and "column" in point:
            return f"{point['row']}:{point['column']}"
    return "?"


def _workflow_files(target: Path) -> list[Path]:
    """Return the workflow files the gate must inspect."""
    if target.is_dir():
        files = sorted(
            path
            for path in target.rglob("*")
            if path.is_file() and path.suffix in WORKFLOW_SUFFIXES
        )
    else:
        files = [target]
    if not files:
        raise GateError(f"no workflow files found under {target}")
    return files


def _missing_top_level_permissions(target: Path) -> list[Path]:
    """
    Return workflows that declare no top-level ``permissions:`` block.

    zizmor's ``excessive-permissions`` audit is satisfied by a job-level block,
    so the workflow-level requirement the workflow-security contract states is enforced here
    instead.
    """
    missing: list[Path] = []
    for path in _workflow_files(target):
        try:
            document = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise GateError(f"could not parse {path}: {exc}") from exc
        if not isinstance(document, dict):
            raise GateError(f"{path} is not a workflow mapping")
        if "permissions" not in document:
            missing.append(path)
    return missing


def _pinned_version() -> str:
    """
    Read the exact ``zizmor`` pin from ``pyproject.toml``.

    The gate must not carry its own copy of the version: a hand copy silently
    drifts when the dependency is bumped. A missing, unreadable, or non-exact
    pin fails closed as infrastructure instead of reporting a guessed version.
    """
    try:
        document = tomllib.loads(PYPROJECT_PATH.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise GateError(f"could not read {PYPROJECT_PATH}: {exc}") from exc
    section: Any = document
    for key in ("tool", "poetry", "group", "dev", "dependencies"):
        if not isinstance(section, dict):
            section = None
            break
        section = section.get(key)
    version = section.get(EXECUTABLE) if isinstance(section, dict) else None
    if not isinstance(version, str) or EXACT_VERSION_RE.fullmatch(version) is None:
        raise GateError(
            f"{PYPROJECT_PATH} must pin {EXECUTABLE} to an exact version under "
            "[tool.poetry.group.dev.dependencies]"
        )
    return version


def _resolve_zizmor() -> str | None:
    """Locate ``zizmor`` on ``PATH``."""
    return shutil.which(EXECUTABLE)


def _warn_if_outside_project_environment(executable: str, pinned_version: str) -> None:
    """
    Flag a resolved ``zizmor`` that is not this interpreter's own environment.

    ``shutil.which`` returns the first ``PATH`` hit, which can silently be a
    stray global install (e.g. from ``pipx`` or a system package) rather than
    the pinned version from ``pyproject.toml``. That masks a Poetry
    environment that was never (re)installed with the pinned dependency --
    the run still succeeds, but against an unverified, potentially different
    zizmor version. This is advisory, not blocking: a correctly pinned
    non-Poetry environment (e.g. the repo-local ``.venv`` fallback used
    elsewhere in this repo) also resolves outside the environment's own
    scripts directory only when invoked without ``poetry run``.

    ``sysconfig.get_path("scripts")`` is used instead of
    ``Path(sys.executable).parent`` because the latter follows the
    interpreter symlink: a Poetry venv's ``python`` is typically a symlink to
    a pyenv/uv-managed base interpreter, so resolving it lands outside the
    venv entirely and this check would warn even for a correctly synced
    Poetry install with zizmor sitting right next to it in ``.venv/bin``.
    """
    project_scripts_dir = Path(sysconfig.get_path("scripts")).resolve()
    resolved = Path(executable).resolve()
    if resolved.parent != project_scripts_dir:
        print(
            f"⚠ zizmor resolved from {resolved}, outside this interpreter's "
            f"environment ({project_scripts_dir}). The {EXECUTABLE} "
            f"{pinned_version} pinned by pyproject.toml may not be installed "
            f"here — if findings look stale or wrong, run: {INSTALL_REMEDIATION}",
            file=sys.stderr,
        )


def _run_zizmor(executable: str, workflows: Path) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            [
                executable,
                "--no-progress",
                "--format",
                "json",
                *FLOOR_ARGS,
                *IGNORE_ARGS,
                str(workflows),
            ],
            capture_output=True,
            text=True,
            timeout=COMMAND_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise GateError(f"could not run {EXECUTABLE}: {exc}") from exc
    return completed.returncode, completed.stdout, completed.stderr


def _parse_zizmor_report(stdout: str, stderr: str) -> list[dict[str, Any]]:
    """Parse one zizmor JSON report, failing closed on a malformed shape."""
    try:
        findings = json.loads(stdout)
    except json.JSONDecodeError as exc:
        detail = stderr.strip() or stdout.strip()[:200]
        raise GateError(f"unparseable {EXECUTABLE} report: {exc}; output: {detail}") from exc
    if not isinstance(findings, list):
        raise GateError(f"unexpected {EXECUTABLE} report shape: {type(findings).__name__}")
    for finding in findings:
        if not isinstance(finding, dict):
            raise GateError(f"unexpected {EXECUTABLE} finding shape")
    return findings


def _render_generated_workflows(destination: Path) -> Path:
    """
    Render a generated project offline and return its workflow directory.

    The direct generator API with ``QS_SKIP_POETRY_LOCK=1`` is the same
    offline render path the other generated-project gates use; the rendered
    ``.github/workflows`` directory is what the workflow-security contract
    scans for the generated-template scan.
    """
    from quickscale_core.generator import ProjectGenerator

    previous = os.environ.get("QS_SKIP_POETRY_LOCK")
    os.environ["QS_SKIP_POETRY_LOCK"] = "1"
    try:
        project = destination / GENERATED_PROBE_SLUG
        ProjectGenerator(theme="showcase_react").generate(GENERATED_PROBE_SLUG, project)
    except Exception as exc:
        raise GateError(f"could not render the generated CI template: {exc}") from exc
    finally:
        if previous is None:
            os.environ.pop("QS_SKIP_POETRY_LOCK", None)
        else:
            os.environ["QS_SKIP_POETRY_LOCK"] = previous
    workflows = project / ".github" / "workflows"
    if not workflows.is_dir():
        raise GateError("the generated project emitted no workflow directory")
    return workflows


def _parse_cli_arguments(arguments: list[str]) -> tuple[bool, bool, list[str]]:
    """Return ``(preflight_only, scan_generated, remaining)`` for the raw CLI arguments."""
    preflight_only = "--preflight" in arguments
    if preflight_only:
        arguments = [arg for arg in arguments if arg != "--preflight"]
    scan_generated = GENERATED_TEMPLATE_FLAG in arguments
    if scan_generated:
        arguments = [arg for arg in arguments if arg != GENERATED_TEMPLATE_FLAG]
    return preflight_only, scan_generated, arguments


def _require_executable(pinned_version: str) -> str:
    """Return the resolved zizmor path, or fail closed with the exact remediation."""
    executable = _resolve_zizmor()
    if executable is None:
        raise GateError(
            f"{EXECUTABLE} executable not found on PATH. pyproject.toml pins "
            f"{EXECUTABLE} {pinned_version} as a Poetry dev dependency — run: {INSTALL_REMEDIATION}"
        )
    return executable


def _workflow_target(arguments: list[str]) -> Path:
    """Return the workflow file or directory the gate must scan."""
    workflows = Path(arguments[0]) if arguments else DEFAULT_WORKFLOWS
    if not workflows.exists():
        raise GateError(f"workflow target not found: {workflows}")
    return workflows


def _scan_targets(workflows: Path, scan_generated: bool, stack: contextlib.ExitStack) -> list[Path]:
    """Return the scan targets, rendering the generated template when asked."""
    targets = [workflows]
    if scan_generated:
        temporary = stack.enter_context(
            tempfile.TemporaryDirectory(prefix="quickscale-workflow-security-")
        )
        targets.append(_render_generated_workflows(Path(temporary)))
    return targets


def _emit_findings(executable: str, targets: list[Path]) -> int:
    """Scan every target, print each finding, and return the total count."""
    findings_total = 0
    for target in targets:
        returncode, stdout, stderr = _run_zizmor(executable, target)
        findings = _parse_zizmor_report(stdout, stderr)
        for finding in findings:
            ident = finding.get("ident", "<unknown>")
            desc = str(finding.get("desc", "")).strip()
            location = f"{_finding_path(finding)}:{_finding_position(finding)}"
            print(f"{location}: {ident}: {desc}", file=sys.stderr)
        findings_total += len(findings)
        if not findings and returncode != 0:
            raise GateError(f"{EXECUTABLE} exited {returncode} with an empty report")
    return findings_total


def _report_missing_permissions(targets: list[Path]) -> int:
    """Print the workflows missing a top-level permissions block; return their count."""
    missing: list[Path] = []
    for target in targets:
        missing.extend(_missing_top_level_permissions(target))
    if not missing:
        return 0
    for path in missing:
        print(
            f"{path}: missing-top-level-permissions: no workflow-level permissions block",
            file=sys.stderr,
        )
    print(f"workflow security findings: {len(missing)}", file=sys.stderr)
    return EXIT_FINDINGS


def main(argv: list[str] | None = None) -> int:
    """Run the workflow-security gate and return its process exit code."""
    args = sys.argv[1:] if argv is None else argv
    preflight_only, scan_generated, arguments = _parse_cli_arguments(args)
    pinned_version = _pinned_version()
    executable = _require_executable(pinned_version)
    if preflight_only:
        # `make check`'s first step: prove zizmor resolves before running any
        # other (slower) repository gate, so an unsynced worktree fails here
        # instead of after lint/typecheck/the other dozen check-* targets.
        _warn_if_outside_project_environment(executable, pinned_version)
        print(f"zizmor preflight ok: {executable}")
        return 0
    workflows = _workflow_target(arguments)
    _warn_if_outside_project_environment(executable, pinned_version)
    with contextlib.ExitStack() as stack:
        targets = _scan_targets(workflows, scan_generated, stack)
        findings_total = _emit_findings(executable, targets)
        if findings_total:
            print(f"workflow security findings: {findings_total}", file=sys.stderr)
            return EXIT_FINDINGS
        if _report_missing_permissions(targets):
            return EXIT_FINDINGS
        scanned = ", ".join(str(target) for target in targets)
        print(f"workflow security gate clean: {scanned}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GateError as error:
        print(f"workflow security gate infrastructure failure: {error}", file=sys.stderr)
        raise SystemExit(EXIT_INFRASTRUCTURE) from None
