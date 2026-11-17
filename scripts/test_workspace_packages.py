"""Tests for the one workspace-package roster (SA425, SA429)."""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

import pytest
import workspace_packages as roster

from scripts._gate_registry_schema import SchemaValidationError, _validate_registry

# Every publish/release station that reads the coordinated-release roster.
RELEASE_STATIONS: tuple[str, ...] = (
    ".github/workflows/publish.yml",
    "scripts/check_release_published.py",
    "scripts/prepare_publish.py",
    "scripts/publish.sh",
    "scripts/_installed_wheel_venv.sh",
    ".github/workflows/ci.yml",
    ".github/workflows/e2e.yml",
    "scripts/install_global.sh",
)
# Stations still to move onto the roster.  SA430 emptied this tuple.
PENDING_STATIONS: tuple[str, ...] = ()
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


def test_no_release_station_is_left_pending() -> None:
    """SA430 emptied the pending list; every known station is guarded."""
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


def test_every_gate_covers_the_kit() -> None:
    """The kit root is not silently omitted from a gate."""
    for gate in roster.GATES:
        if gate == "version":
            assert "quickscale_ui" in {package.name for package in roster.version_packages()}
            continue
        assert "quickscale_ui/src" in roster.gate_roots(gate), gate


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
    assert any(
        "quickscale_ui has a pyproject.toml but no packages.roots entry" in error
        for error in errors
    )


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
