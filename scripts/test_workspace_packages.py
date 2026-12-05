"""Tests for the one workspace-package roster."""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import check_workspace_environments as environment_check
import pytest
import workspace_packages as roster

from scripts._gate_registry_schema import SchemaValidationError, _validate_registry

# Every publish/release station that reads the coordinated-release roster.
RELEASE_STATIONS: tuple[str, ...] = (
    ".github/workflows/publish.yml",
    "scripts/check_release_published.py",
    "scripts/check_release_wheel_metadata.py",
    "scripts/release_candidate.py",
    "scripts/_release_candidate_sdist.py",
    "scripts/_release_metadata.py",
    "scripts/prepare_publish.py",
    "scripts/publish.sh",
    "scripts/_installed_wheel_venv.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/e2e.yml",
    "scripts/install_global.sh",
)
# Stations still to move onto the roster.  The roster migration emptied this tuple.
PENDING_STATIONS: tuple[str, ...] = ()
# The Make full build and static lanes are membership-bearing stations.  The
# build and clean recipes dispatch the release set; the lint, lint-fix,
# typecheck and format recipes iterate the generated per-gate section lists.
# Guard those recipes, not the whole file.
MAKE_STATION = "Makefile"
MAKE_MEMBERSHIP_TARGETS: tuple[str, ...] = (
    "build",
    "clean",
    "lint",
    "lint-fix",
    "typecheck",
    "format",
)
_IDENTIFIER_RE_CACHE: dict[str, re.Pattern[str]] = {}
# The generated E2E trigger-path allowlist in .github/workflows/e2e.yml
# lists file paths, not distributions, and the generation gate owns that one
# region.  Every other marker pair and every other workflow line stays
# scannable.
_E2E_TRIGGER_PATHS_WORKFLOW = (".github", "workflows", "e2e.yml")
_E2E_TRIGGER_PATHS_REGION = re.compile(
    r"(?ms)^[ \t]*# BEGIN GENERATED: e2e-trigger-paths[ \t]*\r?\n"
    r".*?"
    r"^[ \t]*# END GENERATED: e2e-trigger-paths[ \t]*\r?$"
)


def _registry_document() -> dict:
    return json.loads(roster.DEFAULT_REGISTRY.read_text(encoding="utf-8"))


def _package_identifiers() -> dict[str, str]:
    """Map every package directory and distribution name to its package."""
    identifiers: dict[str, str] = {}
    for package in roster.load_packages():
        identifiers[package.name] = package.name
        identifiers[package.distribution] = package.name
    return identifiers


def _packages_in(text: str) -> set[str]:
    """Return the roster packages named as whole tokens in *text*."""
    found: set[str] = set()
    for identifier, package in _package_identifiers().items():
        pattern = _IDENTIFIER_RE_CACHE.setdefault(
            identifier,
            re.compile(rf"(?<![A-Za-z0-9_.-]){re.escape(identifier)}(?![A-Za-z0-9_.-])"),
        )
        if pattern.search(text):
            found.add(package)
    return found


def _python_literal_lists(text: str) -> list[str]:
    """Report Python list/tuple/set literals that name two or more packages."""
    failures: list[str] = []
    for node in ast.walk(ast.parse(text)):
        if not isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            continue
        values = [
            element.value
            for element in node.elts
            if isinstance(element, ast.Constant) and isinstance(element.value, str)
        ]
        packages = _packages_in(" ".join(values))
        if len(packages) >= 2:
            failures.append(f"line {node.lineno}: names {sorted(packages)}")
    return failures


def _shell_literal_lists(text: str, *, repeated: bool = True) -> list[str]:
    """Report shell arrays, loops, and repeated per-package lines."""
    lines = text.splitlines()
    failures: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        array = re.search(r"\b[A-Za-z_][A-Za-z0-9_]*=\(", line)
        if array is not None:
            depth = line.count("(") - line.count(")")
            block = [line]
            cursor = index + 1
            while depth > 0 and cursor < len(lines):
                block.append(lines[cursor])
                depth += lines[cursor].count("(") - lines[cursor].count(")")
                cursor += 1
            packages = _packages_in("\n".join(block))
            if len(packages) >= 2:
                failures.append(f"line {index + 1}: array names {sorted(packages)}")
            index = cursor
            continue
        loop = re.search(r"\bfor\s+\w+\s+in\s+(.+?)(?:;|$)", line)
        if loop is not None:
            packages = _packages_in(loop.group(1))
            if len(packages) >= 2:
                failures.append(f"line {index + 1}: loop names {sorted(packages)}")
        index += 1

    # A reintroduced per-package block names one package per line, so no
    # list construct exists to scan.  Two or more consecutive named lines with
    # two distinct packages is the hand-written-block shape.
    if repeated:
        run: list[str] = []
        run_start = 0
        for index, line in enumerate([*lines, ""], start=1):
            if _packages_in(line):
                if not run:
                    run_start = index
                run.append(line)
                continue
            if len(run) >= 2:
                packages = _packages_in("\n".join(run))
                if len(packages) >= 2:
                    failures.append(f"line {run_start}: repeated names {sorted(packages)}")
            run = []
    return failures


def _yaml_literal_lists(text: str) -> list[str]:
    """Report YAML lists that name two or more packages."""
    lines = text.splitlines()
    failures: list[str] = []
    run: list[str] = []
    run_start = 0
    for index, line in enumerate([*lines, ""], start=1):
        item = re.match(r"^\s*-\s+(.+)$", line)
        if item is not None:
            if not run:
                run_start = index
            run.append(item.group(1))
            continue
        if run:
            packages = _packages_in(" ".join(run))
            if len(packages) >= 2:
                failures.append(f"line {run_start}: block names {sorted(packages)}")
            run = []
        packages = _packages_in(line)
        if len(packages) >= 2 and ("," in line or "[" in line):
            failures.append(f"line {index}: list names {sorted(packages)}")
    return failures


def _literal_distribution_lists(path: Path) -> list[str]:
    """
    Return every literal package list *path* still carries.

    The generated E2E trigger-path allowlist is the one marker-paired region
    skipped here, and only in ``.github/workflows/e2e.yml``: it lists project
    file paths, not distributions, and ``sync_ci_gate_jobs.py --check`` owns
    it.  An unowned marker pair, or the same pair in another station, cannot
    hide a hand-written distribution list.
    """
    text = path.read_text(encoding="utf-8")
    if path.parts[-3:] == _E2E_TRIGGER_PATHS_WORKFLOW:
        text = _E2E_TRIGGER_PATHS_REGION.sub("", text)
    if path.suffix == ".py":
        return _python_literal_lists(text)
    if path.suffix in {".yml", ".yaml"}:
        # Workflow ``run:`` blocks embed shell lists; direct per-package lines
        # in a workflow are legitimate conditional behavior, not a list.
        return _yaml_literal_lists(text) + _shell_literal_lists(text, repeated=False)
    return _shell_literal_lists(text)


def test_release_export_follows_release_order() -> None:
    """Every publish station can read the same ordered release list."""
    assert roster.release_directories() == (
        "quickscale_core",
        "quickscale_ui",
        "quickscale_cli",
        "quickscale",
    )
    assert roster.release_distributions() == (
        "quickscale-core",
        "quickscale-ui",
        "quickscale-cli",
        "quickscale",
    )
    assert roster.render_release_shell("name") == (
        "quickscale_core quickscale_ui quickscale_cli quickscale"
    )
    payload = json.loads(roster.render_release_json())
    assert payload["release"] == list(roster.release_directories())
    assert payload["distributions"] == list(roster.release_distributions())
    assert payload["coverage_files"] == list(roster.coverage_report_paths())


def test_devtools_stays_out_of_the_release_export() -> None:
    """A maintainer-only distribution has no release_order and is not published."""
    assert "quickscale_devtools" not in roster.release_directories()
    assert "quickscale-devtools" not in roster.release_distributions()


def test_dropping_a_release_entry_removes_it_from_the_export() -> None:
    """Removing the kit from the roster changes build and verification lists."""
    packages = tuple(
        package for package in roster.load_packages() if package.name != "quickscale_ui"
    )
    assert "quickscale_ui" not in roster.release_directories(packages)
    assert "quickscale-ui" not in roster.release_distributions(packages)
    assert "./quickscale_ui/coverage.xml" not in roster.coverage_report_paths(packages)
    assert "quickscale_ui" not in roster.render_release_shell("name", packages)


def _make_target_recipe(text: str, target: str) -> str:
    """Return *target*'s recipe lines, stopping at the next top-level line."""
    lines = text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if line.rstrip() == f"{target}:"),
        None,
    )
    assert start is not None, f"Makefile has no {target} target"
    recipe: list[str] = []
    for line in lines[start + 1 :]:
        if line and not line.startswith("\t"):
            break
        recipe.append(line)
    return "\n".join(recipe)


def _make_release_directories(packages: tuple[roster.Package, ...]) -> tuple[str, ...]:
    """Return the release directories the generated include dispatches over."""
    include = roster.render_make_include(packages)
    line = next(
        (line for line in include.splitlines() if line.startswith("WS_RELEASE_DIRS :=")),
        None,
    )
    assert line is not None, "generated include has no release dispatch"
    return tuple(line.split(":=", 1)[1].split())


def _release_export(registry: Path, *arguments: str) -> str:
    """Run the release export the peer build stations consume for *registry*."""
    result = subprocess.run(
        [
            sys.executable,
            str(roster.ROOT / "scripts/workspace_packages.py"),
            "--registry",
            str(registry),
            *arguments,
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


def _disposable_make_workspace(
    tmp_path: Path,
    packages: tuple[roster.Package, ...],
    *,
    failing_rm: bool = False,
) -> tuple[Path, Path, dict[str, str]]:
    """Build a throwaway tree that runs the real Make build against *packages*."""
    workspace = tmp_path / "workspace"
    scripts = workspace / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(roster.ROOT / "Makefile", workspace / "Makefile")
    for entry in (roster.ROOT / "scripts").iterdir():
        (scripts / entry.name).symlink_to(entry)
    (scripts / "build_core_wheel.sh").unlink()
    (scripts / "build_core_wheel.sh").write_text(
        '#!/bin/sh\nprintf "CORE\\n" >> "$BUILD_LOG"\n', encoding="utf-8"
    )
    (scripts / "build_core_wheel.sh").chmod(0o755)
    (scripts / "workspace_packages.mk").unlink()
    (scripts / "workspace_packages.mk").write_text(
        roster.render_make_include(packages), encoding="utf-8"
    )
    for package in packages:
        (workspace / package.name / "dist").mkdir(parents=True)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    poetry = bin_dir / "poetry"
    poetry.write_text(
        '#!/bin/sh\nprintf "POETRY %s\\n" "$(basename "$PWD")" >> "$BUILD_LOG"\n',
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    if failing_rm:
        rm = bin_dir / "rm"
        rm.write_text(
            '#!/bin/sh\nprintf "RM %s\\n" "$*" >> "$BUILD_LOG"\n'
            'case "$*" in *quickscale_core*) exit 1;; *) exit 0;; esac\n',
            encoding="utf-8",
        )
        rm.chmod(0o755)
    log = tmp_path / "build.log"
    return (
        workspace,
        log,
        os.environ
        | {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "PYTHON": sys.executable,
            "BUILD_LOG": str(log),
        },
    )


def _run_make(
    workspace: Path, environment: dict[str, str], *arguments: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["make", *arguments, f"PYTHON={sys.executable}"],
        cwd=workspace,
        env={**environment, "MAKEFLAGS": "", "MFLAGS": "", "GNUMAKEFLAGS": ""},
        capture_output=True,
        text=True,
    )


def _prepare_packages(registry: Path) -> tuple[str, ...]:
    """Return the publish-preparation package list for *registry* in an isolated process."""
    program = (
        "import sys\n"
        "from pathlib import Path\n"
        f"sys.path.insert(0, {str(roster.ROOT / 'scripts')!r})\n"
        "import workspace_packages\n"
        "original = workspace_packages.load_packages\n"
        f"workspace_packages.load_packages = lambda: original(Path({str(registry)!r}))\n"
        "import prepare_publish\n"
        "print(' '.join(prepare_publish.DEFAULT_PACKAGES))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", program],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    return tuple(result.stdout.split())


def _assert_release_dists_cleared(workspace: Path, packages: tuple[roster.Package, ...]) -> None:
    release = set(roster.release_directories(packages))
    for package in packages:
        dist = workspace / package.name / "dist"
        if package.name in release:
            assert not dist.exists(), package.name
        else:
            assert dist.is_dir(), package.name


def _seed_dists(workspace: Path, packages: tuple[roster.Package, ...]) -> None:
    for package in packages:
        (workspace / package.name / "dist").mkdir(parents=True, exist_ok=True)


def test_make_include_release_dispatch_matches_the_roster() -> None:
    """The full build reads the same ordered directories as every release station."""
    assert _make_release_directories(roster.load_packages()) == roster.release_directories()


def test_fixture_distribution_joins_and_leaves_the_full_build_dispatch(
    tmp_path: Path,
) -> None:
    """Adding or removing a roster member changes every full build entry together."""
    document = _registry_document()
    document["packages"]["roots"].append(
        {
            "name": "quickscale_fixture",
            "distribution": "quickscale-fixture",
            "release_order": 15,
            "section": "fixture",
            "source": "quickscale_fixture/src",
            "tests": None,
            "version_file": None,
            "version_style": None,
            "excluded_from": {},
        }
    )
    registry = tmp_path / "gate_registry.json"
    registry.write_text(json.dumps(document), encoding="utf-8")
    packages = roster.load_packages(registry)
    expected = (
        "quickscale_core",
        "quickscale_fixture",
        "quickscale_ui",
        "quickscale_cli",
        "quickscale",
    )
    assert roster.release_directories(packages) == expected
    assert _make_release_directories(packages) == expected
    assert tuple(roster.render_release_shell("name", packages).split()) == expected
    assert tuple(json.loads(roster.render_release_json(packages))["release"]) == expected
    assert tuple(_release_export(registry, "--format=shell").split()) == expected
    assert tuple(json.loads(_release_export(registry, "--format=json"))["release"]) == expected
    assert _prepare_packages(registry) == expected

    workspace, log, environment = _disposable_make_workspace(tmp_path, packages)
    result = _run_make(workspace, environment, "build")
    assert result.returncode == 0, result.stderr
    assert log.read_text(encoding="utf-8").splitlines() == [
        "CORE",
        "POETRY quickscale_fixture",
        "POETRY quickscale_ui",
        "POETRY quickscale_cli",
        "POETRY quickscale",
    ]
    _assert_release_dists_cleared(workspace, packages)
    _seed_dists(workspace, packages)
    cleaned = _run_make(workspace, environment, "clean")
    assert cleaned.returncode == 0, cleaned.stderr
    _assert_release_dists_cleared(workspace, packages)

    removed_document = _registry_document()
    for root in removed_document["packages"]["roots"]:
        if root["name"] == "quickscale_ui":
            root["release_order"] = None
    removed_registry = tmp_path / "gate_registry_without_kit.json"
    removed_registry.write_text(json.dumps(removed_document), encoding="utf-8")
    remaining = roster.load_packages(removed_registry)
    remaining_directories = ("quickscale_core", "quickscale_cli", "quickscale")
    assert roster.release_directories(remaining) == remaining_directories
    assert _make_release_directories(remaining) == remaining_directories
    assert tuple(_release_export(removed_registry, "--format=shell").split()) == (
        remaining_directories
    )
    assert tuple(json.loads(_release_export(removed_registry, "--format=json"))["release"]) == (
        remaining_directories
    )
    assert _prepare_packages(removed_registry) == remaining_directories

    removed_workspace, removed_log, removed_environment = _disposable_make_workspace(
        tmp_path / "removed", remaining
    )
    removed_result = _run_make(removed_workspace, removed_environment, "build")
    assert removed_result.returncode == 0, removed_result.stderr
    assert removed_log.read_text(encoding="utf-8").splitlines() == [
        "CORE",
        "POETRY quickscale_cli",
        "POETRY quickscale",
    ]
    _assert_release_dists_cleared(removed_workspace, remaining)
    _seed_dists(removed_workspace, remaining)
    removed_cleaned = _run_make(removed_workspace, removed_environment, "clean")
    assert removed_cleaned.returncode == 0, removed_cleaned.stderr
    _assert_release_dists_cleared(removed_workspace, remaining)


def _fixture_entry(*, excluded_from: dict[str, str] | None = None) -> dict:
    """Return one eligible fixture package entry."""
    return {
        "name": "quickscale_fixture",
        "distribution": "quickscale-fixture",
        "release_order": None,
        "section": "fixture",
        "source": "quickscale_fixture/src",
        "tests": None,
        "version_file": None,
        "version_style": None,
        "excluded_from": excluded_from or {},
    }


def _packages_with_fixture(
    tmp_path: Path,
    *,
    excluded_from: dict[str, str] | None = None,
) -> tuple[roster.Package, ...]:
    """Return the shipped roster plus one eligible fixture distribution."""
    document = _registry_document()
    document["packages"]["roots"].append(_fixture_entry(excluded_from=excluded_from))
    registry = tmp_path / "gate_registry_fixture.json"
    registry.write_text(json.dumps(document), encoding="utf-8")
    return roster.load_packages(registry)


def _fixture_only_packages(
    tmp_path: Path,
    *,
    excluded_from: dict[str, str] | None = None,
) -> tuple[roster.Package, ...]:
    """Return a controlled roster that contains only the fixture package."""
    registry = tmp_path / "gate_registry_fixture_only.json"
    registry.write_text(
        json.dumps({"packages": {"roots": [_fixture_entry(excluded_from=excluded_from)]}}),
        encoding="utf-8",
    )
    return roster.load_packages(registry)


def _include_sections(include: str, key: str) -> tuple[str, ...]:
    """Return one generated Make section list."""
    prefix = f"{key} :="
    line = next(line for line in include.splitlines() if line.startswith(prefix))
    return tuple(line.split(":=", 1)[1].split())


def test_fixture_package_reaches_static_dispatch_and_named_exclusion_is_honored(
    tmp_path: Path,
) -> None:
    """A new roster member joins lint and typing; an explicit exclusion removes one."""
    packages = _packages_with_fixture(tmp_path)
    include = roster.render_make_include(packages)
    lint_sections = _include_sections(include, "WS_LINT_SECTIONS")
    typecheck_sections = _include_sections(include, "WS_TYPECHECK_SECTIONS")
    assert lint_sections == tuple(
        package.section for package in packages if "lint" not in package.excluded_from
    )
    assert typecheck_sections == tuple(
        package.section for package in packages if "typecheck" not in package.excluded_from
    )
    assert "fixture" in lint_sections
    workspace, _, environment = _disposable_make_workspace(tmp_path, packages)
    lint = _run_make(workspace, environment, "--dry-run", "lint")
    assert lint.returncode == 0, lint.stderr
    assert "quickscale_fixture/src" in lint.stdout
    typecheck = _run_make(workspace, environment, "--dry-run", "typecheck")
    assert typecheck.returncode == 0, typecheck.stderr
    assert "quickscale_fixture/src" in typecheck.stdout

    excluded_path = tmp_path / "excluded"
    excluded_path.mkdir()
    excluded = _packages_with_fixture(
        excluded_path,
        excluded_from={"lint": "the fixture is excluded from lint by test"},
    )
    excluded_include = roster.render_make_include(excluded)
    excluded_lint_sections = _include_sections(excluded_include, "WS_LINT_SECTIONS")
    excluded_typecheck_sections = _include_sections(excluded_include, "WS_TYPECHECK_SECTIONS")
    assert "fixture" not in excluded_lint_sections
    assert "fixture" in excluded_typecheck_sections
    excluded_workspace, _, excluded_environment = _disposable_make_workspace(
        excluded_path, excluded
    )
    excluded_lint = _run_make(excluded_workspace, excluded_environment, "--dry-run", "lint")
    assert excluded_lint.returncode == 0, excluded_lint.stderr
    assert "quickscale_fixture" not in excluded_lint.stdout
    excluded_typecheck = _run_make(
        excluded_workspace, excluded_environment, "--dry-run", "typecheck"
    )
    assert excluded_typecheck.returncode == 0, excluded_typecheck.stderr
    assert "quickscale_fixture/src" in excluded_typecheck.stdout


def test_workspace_and_environment_roots_follow_the_roster() -> None:
    """The roster names every member and the one named environment exception."""
    packages = roster.load_packages()
    assert set(roster.workspace_roots()) == {package.name for package in packages}
    assert set(roster.environment_roots()) == {
        package.name for package in packages if "environment" not in package.excluded_from
    }
    devtools = next(package for package in packages if package.name == "quickscale_devtools")
    assert "owner:" in devtools.excluded_from["environment"]


def test_root_poetry_membership_and_manifest_drive_the_roster(tmp_path: Path) -> None:
    """Root dependency, roster and manifest identity drive every roster-derived gate."""
    manifest_root = tmp_path / "manifest"
    manifest_root.mkdir()
    fixture = manifest_root / "quickscale_fixture"
    (fixture / "src").mkdir(parents=True)
    (fixture / "pyproject.toml").write_text("[project]\nname = 'quickscale-fixture'\n")
    packages = _fixture_only_packages(tmp_path)
    include = tmp_path / "workspace_packages.mk"
    include.write_text(roster.render_make_include(packages), encoding="utf-8")
    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture", develop = true}\n',
        encoding="utf-8",
    )

    assert roster.check_roster(packages, root=manifest_root, make_include=include) == []
    manifest_include = roster.render_make_include(packages)
    assert "fixture" in _include_sections(manifest_include, "WS_LINT_SECTIONS")
    assert "fixture" in _include_sections(manifest_include, "WS_TYPECHECK_SECTIONS")
    assert "quickscale_fixture" in roster.environment_roots(packages)

    dispatch_workspace, _, dispatch_environment = _disposable_make_workspace(tmp_path, packages)
    for target in ("lint", "typecheck"):
        dispatch = _run_make(dispatch_workspace, dispatch_environment, "--dry-run", target)
        assert dispatch.returncode == 0, dispatch.stderr
        assert "quickscale_fixture/src" in dispatch.stdout

    assert environment_check.missing_environment_controls(manifest_root, packages) == (
        fixture / "poetry.toml",
    )
    (fixture / "poetry.toml").write_text("[virtualenvs]\ncreate = false\n")
    assert environment_check.missing_environment_controls(manifest_root, packages) == ()
    (fixture / ".venv").mkdir()
    assert environment_check.nested_environment_paths(manifest_root, packages) == (
        fixture / ".venv",
    )

    excluded_root = tmp_path / "excluded"
    excluded_root.mkdir()
    excluded = _fixture_only_packages(
        excluded_root, excluded_from={"lint": "fixture lint exclusion (owner: test)"}
    )
    excluded_include = roster.render_make_include(excluded)
    assert "fixture" not in _include_sections(excluded_include, "WS_LINT_SECTIONS")
    assert "fixture" in _include_sections(excluded_include, "WS_TYPECHECK_SECTIONS")
    excluded_workspace, _, excluded_environment = _disposable_make_workspace(
        excluded_root, excluded
    )
    excluded_lint = _run_make(excluded_workspace, excluded_environment, "--dry-run", "lint")
    assert "quickscale_fixture" not in excluded_lint.stdout
    excluded_typecheck = _run_make(
        excluded_workspace, excluded_environment, "--dry-run", "typecheck"
    )
    assert "quickscale_fixture/src" in excluded_typecheck.stdout

    mismatched = tuple(
        replace(package, distribution="quickscale-fixture-typo")
        if package.name == "quickscale_fixture"
        else package
        for package in packages
    )
    errors = roster.check_roster(mismatched, root=manifest_root, make_include=include)
    assert any(
        "root Poetry dependency 'quickscale-fixture' does not match roster distribution" in error
        for error in errors
    )

    (fixture / "pyproject.toml").write_text("[project]\nname = 'quickscale-fixture-typo'\n")
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any(
        "pyproject.toml name 'quickscale-fixture-typo' does not match roster distribution" in error
        for error in errors
    )
    (fixture / "pyproject.toml").write_text("[project]\nname = 'quickscale-fixture'\n")

    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture/src", develop = true}\n',
        encoding="utf-8",
    )
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any("does not match member directory" in error for error in errors)

    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture", develop = true}\n'
        "[tool.poetry.group.dev.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture/src", develop = true}\n',
        encoding="utf-8",
    )
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any("declare both" in error for error in errors)

    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture-typo = {path = "./quickscale_fixture", develop = true}\n',
        encoding="utf-8",
    )
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any(
        "root Poetry dependency 'quickscale-fixture-typo' does not match roster distribution"
        in error
        for error in errors
    )

    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture", develop = true}\n'
        'quickscale-extra = {path = "./quickscale_extra", develop = true}\n',
        encoding="utf-8",
    )
    (manifest_root / "quickscale_extra" / "src").mkdir(parents=True)
    (manifest_root / "quickscale_extra" / "pyproject.toml").write_text(
        "[project]\nname = 'quickscale-extra'\n"
    )
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any(
        "quickscale_extra" in error and "no packages.roots entry" in error for error in errors
    )

    (manifest_root / "pyproject.toml").write_text("[tool.poetry.dependencies]\n")
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any(
        "quickscale_fixture" in error and "no root Poetry path dependency" in error
        for error in errors
    )

    (fixture / "pyproject.toml").unlink()
    (manifest_root / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-fixture = {path = "./quickscale_fixture", develop = true}\n',
        encoding="utf-8",
    )
    errors = roster.check_roster(packages, root=manifest_root, make_include=include)
    assert any("missing quickscale_fixture/pyproject.toml" in error for error in errors)


def test_full_static_contexts_use_the_roster_default_sections() -> None:
    """Full local and tag lanes pass no hand-written section list."""
    expected_commands = {
        "scripts/lint.sh": ("make lint-fix", "make typecheck"),
        "scripts/check_ci_locally.sh": (
            "make lint",
            "make typecheck",
            "make lint",
            "make typecheck",
        ),
        ".github/workflows/publish.yml": ("make lint", "make typecheck"),
    }
    for station, expected in expected_commands.items():
        text = (roster.ROOT / station).read_text(encoding="utf-8")
        found = tuple(
            match.strip()
            for match in re.findall(r"^\s*make (?:lint|lint-fix|typecheck)$", text, re.MULTILINE)
        )
        assert found == expected, station
        for command in ("make lint --", "make lint-fix --", "make typecheck --"):
            assert command not in text, (station, command)


def test_make_test_harness_isolates_parent_make_overrides(tmp_path: Path) -> None:
    """Inherited Make control variables cannot break the disposable build probe."""
    overrides = (
        {"MAKEFLAGS": " -- PYTHON=poetry\\ run\\ python"},
        {"GNUMAKEFLAGS": "--just-print"},
    )
    expected = ["CORE", "POETRY quickscale_ui", "POETRY quickscale_cli", "POETRY quickscale"]
    for index, override in enumerate(overrides):
        workspace, log, environment = _disposable_make_workspace(
            tmp_path / str(index), roster.load_packages()
        )
        environment.update(override)
        result = _run_make(workspace, environment, "build")
        assert result.returncode == 0, (override, result.stderr)
        assert log.read_text(encoding="utf-8").splitlines() == expected, override


def test_make_dry_run_build_executes_nothing(tmp_path: Path) -> None:
    """A dry run prints the plan without running cleanup or any build command."""
    workspace, log, environment = _disposable_make_workspace(tmp_path, roster.load_packages())
    rm = tmp_path / "bin" / "rm"
    rm.write_text('#!/bin/sh\nprintf "RM %s\\n" "$*" >> "$BUILD_LOG"\n', encoding="utf-8")
    rm.chmod(0o755)
    result = _run_make(workspace, environment, "--dry-run", "build")
    assert result.returncode == 0, result.stderr
    assert not log.exists(), "make --dry-run build executed a command"


def test_failed_release_cleanup_aborts_build_and_clean(tmp_path: Path) -> None:
    """A failed removal for a non-final release member stops both targets."""
    workspace, log, environment = _disposable_make_workspace(
        tmp_path, roster.load_packages(), failing_rm=True
    )
    for target in ("build", "clean"):
        log.unlink(missing_ok=True)
        result = _run_make(workspace, environment, target)
        assert result.returncode != 0, target
        assert log.read_text(encoding="utf-8").splitlines() == ["RM -rf quickscale_core/dist/"], (
            target
        )

    (tmp_path / "bin" / "rm").unlink()
    log.unlink(missing_ok=True)
    cleaned = _run_make(workspace, environment, "clean")
    assert cleaned.returncode == 0, cleaned.stderr
    _assert_release_dists_cleared(workspace, roster.load_packages())


def test_make_full_build_dispatches_from_the_roster_and_core_step() -> None:
    """The membership recipe names no package set and routes core through its step."""
    recipe = _make_target_recipe((roster.ROOT / MAKE_STATION).read_text(encoding="utf-8"), "build")
    assert "$(WS_RELEASE_DIRS)" in recipe
    assert "$(MAKEFILE_ROOT)scripts/build_core_wheel.sh" in recipe
    assert "# non-core wheel build" in recipe
    assert _packages_in(recipe) == {"quickscale_core"}


def test_make_membership_recipes_hold_no_literal_distribution_lists() -> None:
    """A reintroduced hand-written package list fails at the Make station."""
    text = (roster.ROOT / MAKE_STATION).read_text(encoding="utf-8")
    for target in MAKE_MEMBERSHIP_TARGETS:
        assert _shell_literal_lists(_make_target_recipe(text, target)) == [], target


def test_migrated_release_stations_hold_no_literal_distribution_lists() -> None:
    """The guard rejects a reintroduced literal list at every migrated station."""
    failures = {
        station: _literal_distribution_lists(roster.ROOT / station) for station in RELEASE_STATIONS
    }
    assert {station: found for station, found in failures.items() if found} == {}


def test_migrated_release_stations_read_the_roster() -> None:
    """Every migrated station names the one roster export it consumes."""
    for station in RELEASE_STATIONS:
        text = (roster.ROOT / station).read_text(encoding="utf-8")
        assert "workspace_packages" in text, station


def test_developer_wheel_stations_use_the_shared_preparation() -> None:
    """The E2E and developer wheel stations stage metadata through one owner."""
    stations = (
        ".github/workflows/e2e.yml",
        "scripts/install_global.sh",
        "scripts/_installed_wheel_venv.sh",
    )
    for station in stations:
        text = (roster.ROOT / station).read_text(encoding="utf-8")
        assert "prepare_publish.py" in text, station
        for marker in ('{path = "../', "replace_path_dependencies", "fix_readme_path"):
            assert marker not in text, (station, marker)
    for station in (".github/workflows/e2e.yml", "scripts/install_global.sh"):
        text = (roster.ROOT / station).read_text(encoding="utf-8")
        assert "restore --all --if-safe" in text, station


def test_no_release_station_is_left_pending() -> None:
    """The roster migration emptied the pending list; every known station is guarded."""
    assert PENDING_STATIONS == ()
    for station in RELEASE_STATIONS:
        assert (roster.ROOT / station).is_file(), station


def test_ci_coverage_upload_reads_the_roster() -> None:
    """The hosted coverage list derives from the roster plus the module glob."""
    workflow = (roster.ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "workspace_packages.py --format=shell --field=coverage_file" in workflow
    assert "files: ${{ env.COVERAGE_FILES }}" in workflow
    assert "./quickscale_modules/*/coverage.xml" in workflow


def test_ci_full_lanes_use_the_roster_default_sections() -> None:
    """Full CI lanes pass no section list; the generated Make include supplies it."""
    workflow = (roster.ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for command in ("make lint", "make typecheck", "make test-unit"):
        assert re.search(rf"^\s*{re.escape(command)}$", workflow, re.MULTILINE), command
    include = (roster.ROOT / "scripts/workspace_packages.mk").read_text(encoding="utf-8")
    sections = include.split("WS_SECTIONS :=", 1)[1].splitlines()[0].split()
    assert "devtools" in sections
    assert "ui" in sections


def _workflow_under(root: Path, name: str = "e2e.yml") -> Path:
    """Return a workflow path with the station suffix the guard recognises."""
    path = root / ".github" / "workflows" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def test_guard_ignores_marker_paired_generated_regions(tmp_path: Path) -> None:
    """A generated path block is the generation gate's; a list outside it still fails."""
    generated = _workflow_under(tmp_path / "generated")
    generated.write_text(
        "      # BEGIN GENERATED: e2e-trigger-paths\n"
        "      - 'quickscale_core/src/**'\n"
        "      - 'quickscale_ui/src/**'\n"
        "      # END GENERATED: e2e-trigger-paths\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(generated) == []

    mixed = _workflow_under(tmp_path / "mixed")
    mixed.write_text(
        "      # BEGIN GENERATED: e2e-trigger-paths\n"
        "      - 'quickscale_core/src/**'\n"
        "      - 'quickscale_ui/src/**'\n"
        "      # END GENERATED: e2e-trigger-paths\n"
        "      - ./quickscale_cli/coverage.xml\n"
        "      - ./quickscale_core/coverage.xml\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(mixed)


def test_guard_exempts_the_e2e_region_only_in_the_e2e_workflow(tmp_path: Path) -> None:
    """The same marker pair in another station does not hide a literal list."""
    generated_region = (
        "      # BEGIN GENERATED: e2e-trigger-paths\n"
        "      - 'quickscale_core/src/**'\n"
        "      - 'quickscale_ui/src/**'\n"
        "      # END GENERATED: e2e-trigger-paths\n"
    )
    e2e = _workflow_under(tmp_path / "e2e")
    e2e.write_text(generated_region, encoding="utf-8")
    assert _literal_distribution_lists(e2e) == []

    # Only the marker-paired region is present, so this assertion fails if a
    # marker-name-only exemption ever returns.
    ci = _workflow_under(tmp_path / "ci", "ci.yml")
    ci.write_text(generated_region, encoding="utf-8")
    assert _literal_distribution_lists(ci)


def test_guard_does_not_hide_an_unowned_generated_marker(tmp_path: Path) -> None:
    """Only the generator-owned E2E path region is exempt from the guard."""
    station = _workflow_under(tmp_path / "unowned")
    station.write_text(
        "      # BEGIN GENERATED: unowned-release-list\n"
        "      - ./quickscale_core/coverage.xml\n"
        "      - ./quickscale_ui/coverage.xml\n"
        "      # END GENERATED: unowned-release-list\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(station)


def test_guard_does_not_hide_an_unpaired_generated_marker(tmp_path: Path) -> None:
    """Only a matching BEGIN/END pair hides a generated list."""
    unpaired = _workflow_under(tmp_path / "unpaired")
    unpaired.write_text(
        "      # BEGIN GENERATED: e2e-trigger-paths\n"
        "      - 'quickscale_core/src/**'\n"
        "      - 'quickscale_ui/src/**'\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(unpaired)

    mismatched = _workflow_under(tmp_path / "mismatched")
    mismatched.write_text(
        "      # BEGIN GENERATED: e2e-trigger-paths\n"
        "      - 'quickscale_core/src/**'\n"
        "      - 'quickscale_ui/src/**'\n"
        "      # END GENERATED: hosted-gate-jobs\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(mismatched)


def test_guard_rejects_each_reintroduced_literal_shape(tmp_path: Path) -> None:
    """The guard catches Python, shell, and YAML literal lists."""
    python_station = tmp_path / "station.py"
    python_station.write_text('PACKAGES = ("quickscale_core", "quickscale_ui")\n', encoding="utf-8")
    shell_station = tmp_path / "station.sh"
    shell_station.write_text(
        'PACKAGES=(\n  "quickscale_core"\n  "quickscale_ui"\n)\n', encoding="utf-8"
    )
    repeated_station = tmp_path / "repeated.sh"
    repeated_station.write_text(
        'build "quickscale_core"\nbuild "quickscale_ui"\n', encoding="utf-8"
    )
    yaml_station = tmp_path / "station.yml"
    yaml_station.write_text(
        "files: ./quickscale_core/coverage.xml,./quickscale_ui/coverage.xml\n",
        encoding="utf-8",
    )
    block_station = tmp_path / "block.yml"
    block_station.write_text(
        "files:\n  - ./quickscale_core/coverage.xml\n  - ./quickscale_ui/coverage.xml\n",
        encoding="utf-8",
    )
    for station in (python_station, shell_station, repeated_station, yaml_station, block_station):
        assert _literal_distribution_lists(station), station.name


def test_guard_rejects_the_original_publish_build_list(tmp_path: Path) -> None:
    """Restoring the former workflow array is rejected by the station guard."""
    workflow_path = roster.ROOT / ".github/workflows/publish.yml"
    workflow = workflow_path.read_text(encoding="utf-8")
    current = (
        '          read -r -a PACKAGES <<< "$(python3 '
        '"$ROOT/scripts/workspace_packages.py" --format=shell)"'
    )
    original = (
        '          PACKAGES=("quickscale_core" "quickscale_ui" "quickscale_cli" "quickscale")'
    )
    assert current in workflow
    mutated = workflow.replace(current, original, 1)
    assert mutated != workflow
    station = tmp_path / "publish.yml"
    station.write_text(mutated, encoding="utf-8")
    assert _literal_distribution_lists(station)


def test_guard_accepts_the_roster_export_shape(tmp_path: Path) -> None:
    """A station that reads the export carries no literal list."""
    station = tmp_path / "station.sh"
    station.write_text(
        "PACKAGES=($(python scripts/workspace_packages.py --format=shell))\n",
        encoding="utf-8",
    )
    assert _literal_distribution_lists(station) == []


def test_registry_rejects_duplicate_release_order() -> None:
    """Two packages cannot claim the same publish slot."""
    document = _registry_document()
    document["packages"]["roots"][1]["release_order"] = 40
    with pytest.raises(SchemaValidationError, match="duplicate release_order"):
        _validate_registry(document)


def test_registry_rejects_a_non_positive_release_order() -> None:
    """A release slot is a positive integer or null."""
    document = _registry_document()
    document["packages"]["roots"][1]["release_order"] = 0
    with pytest.raises(SchemaValidationError, match="must be null"):
        _validate_registry(document)


def test_roster_and_generated_include_are_current() -> None:
    """Every workspace package is registered and the Make include is current."""
    assert roster.check_roster() == []


def test_release_name_must_match_its_source_directory() -> None:
    """The build directory and the roster name cannot drift apart."""
    packages = tuple(
        replace(package, name="quickscale_iu") if package.name == "quickscale_ui" else package
        for package in roster.load_packages()
    )
    errors = roster.check_roster(
        packages, root=roster.ROOT, make_include=roster.DEFAULT_MAKE_INCLUDE
    )
    assert any(
        "quickscale_iu: name does not match the source package directory quickscale_ui" in error
        for error in errors
    )


def test_every_gate_covers_the_kit_unless_excluded() -> None:
    """The kit is covered by every gate unless the roster names an exclusion."""
    ui = next(package for package in roster.load_packages() if package.name == "quickscale_ui")
    for gate in roster.GATES:
        if gate in ui.excluded_from:
            assert "quickscale_ui/src" not in roster.gate_roots(gate), gate
        elif gate == "version":
            assert "quickscale_ui" in {package.name for package in roster.version_packages()}
        else:
            assert "quickscale_ui/src" in roster.gate_roots(gate), gate


def test_owned_kit_exclusion_removes_only_its_gate() -> None:
    """Each owned kit exclusion removes only its declared gate."""
    starting = tuple(
        replace(
            package,
            excluded_from={
                key: reason
                for key, reason in package.excluded_from.items()
                if key not in ("lint", "typecheck", "environment")
            },
        )
        if package.name == "quickscale_ui"
        else package
        for package in roster.load_packages()
    )
    for gate in ("lint", "typecheck", "environment"):
        assert "quickscale_ui/src" in roster.gate_roots(gate, starting), gate
        excluded = tuple(
            replace(
                package,
                excluded_from={**package.excluded_from, gate: f"owned kit {gate} exclusion"},
            )
            if package.name == "quickscale_ui"
            else package
            for package in starting
        )
        assert "quickscale_ui/src" not in roster.gate_roots(gate, excluded), gate
        for other in roster.GATES:
            if other == gate:
                continue
            assert ("quickscale_ui/src" in roster.gate_roots(other, excluded)) == (
                "quickscale_ui/src" in roster.gate_roots(other, starting)
            ), (gate, other)
        if gate in ("lint", "typecheck"):
            include = roster.render_make_include(excluded)
            lint_sections = _include_sections(include, "WS_LINT_SECTIONS")
            typecheck_sections = _include_sections(include, "WS_TYPECHECK_SECTIONS")
            assert ("ui" in lint_sections) == (gate != "lint")
            assert ("ui" in typecheck_sections) == (gate != "typecheck")
        if gate == "environment":
            assert "quickscale_ui" not in roster.environment_roots(excluded)
            assert "quickscale_ui" in roster.workspace_roots(excluded)


def test_named_exclusions_remove_only_the_named_gate() -> None:
    """A package excluded from unit stays covered by lint and Bandit."""
    assert "quickscale/src" not in roster.gate_roots("unit")
    assert "quickscale/src" in roster.gate_roots("lint")
    assert "quickscale/src" in roster.gate_roots("bandit")


def test_missing_roster_entry_for_a_workspace_package_fails() -> None:
    """Removing a root without a named exclusion fails the roster check."""
    packages = tuple(p for p in roster.load_packages() if p.name != "quickscale_ui")
    errors = roster.check_roster(
        packages,
        root=roster.ROOT,
        make_include=roster.DEFAULT_MAKE_INCLUDE,
    )
    assert any("quickscale_ui" in error and "no packages.roots entry" in error for error in errors)


def test_unknown_exclusion_gate_fails() -> None:
    """An exclusion may only name a gate a consumer actually reads."""
    document = _registry_document()
    document["packages"]["roots"][0]["excluded_from"]["made-up-gate"] = "reason"
    with pytest.raises(roster.RosterError, match="unknown gate"):
        roster._load_entry(document["packages"]["roots"][0], 0)


def test_versions_are_lockstep_with_the_release() -> None:
    """The repository's package __version__ surfaces match VERSION."""
    version = (roster.ROOT / "VERSION").read_text(encoding="utf-8").strip()
    assert roster.check_versions(version) == []


def test_version_check_reports_every_runtime_surface() -> None:
    """Core, CLI and the UI kit all participate in the lockstep assertion."""
    errors = roster.check_versions("0.0.0")
    assert any(error.startswith("quickscale_core:") for error in errors)
    assert any(error.startswith("quickscale_cli:") for error in errors)
    assert any(error.startswith("quickscale_ui:") for error in errors)


def test_version_update_writes_embedded_and_dunder_surfaces(tmp_path: Path) -> None:
    """The update mode owns both version-file shapes."""
    packages = roster.load_packages()
    core = next(package for package in packages if package.name == "quickscale_core")
    ui = next(package for package in packages if package.name == "quickscale_ui")
    core_file = tmp_path / core.version_file
    core_file.parent.mkdir(parents=True)
    core_file.write_text('__version__ = "1.0.0"\n', encoding="utf-8")
    ui_file = tmp_path / ui.version_file
    ui_file.parent.mkdir(parents=True)
    ui_file.write_text('"""UI kit."""\n__version__ = "1.0.0"\n', encoding="utf-8")

    roster.update_versions("2.0.0", (core, ui), root=tmp_path)

    assert '__version__ = "2.0.0"' in core_file.read_text(encoding="utf-8")
    assert "scripts/version_tool.sh" in core_file.read_text(encoding="utf-8")
    assert '__version__ = "2.0.0"' in ui_file.read_text(encoding="utf-8")
    assert '"""UI kit."""' in ui_file.read_text(encoding="utf-8")


def test_schema_accepts_the_registry_roster() -> None:
    """The shipped registry passes the optional packages schema."""
    document = _registry_document()
    assert _validate_registry(document)


def test_schema_rejects_duplicate_section() -> None:
    """Two packages cannot own one Make section."""
    document = _registry_document()
    document["packages"]["roots"][1]["section"] = document["packages"]["roots"][0]["section"]
    with pytest.raises(SchemaValidationError, match="duplicate section"):
        _validate_registry(document)


def test_schema_rejects_a_version_file_without_a_style() -> None:
    """A version surface must name how it is written."""
    document = _registry_document()
    document["packages"]["roots"][1]["version_style"] = None
    with pytest.raises(SchemaValidationError, match="must be one of"):
        _validate_registry(document)
