"""Tests for the release-candidate manifest."""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import release_candidate as candidate
import workspace_packages
from _release_candidate_sdist import rebuilt_entry_point_violations
from _release_metadata import SDIST_SUFFIX, WHEEL_SUFFIX, InspectionError

VERSION = "1.2.3"
RELEASE = (
    ("quickscale_core", "quickscale-core", 10),
    ("quickscale_cli", "quickscale-cli", 20),
)


def _write_package(repo: Path, distribution: str, dependency: str | None = None) -> None:
    """Write one fixture package with an optional coordinated path dependency."""
    package = distribution.replace("-", "_")
    package_dir = repo / package
    package_dir.mkdir(parents=True)
    lines = [
        "[tool.poetry]",
        f'name = "{distribution}"',
        f'version = "{VERSION}"',
        "",
        "[tool.poetry.dependencies]",
    ]
    if dependency is not None:
        lines.append(f'{dependency} = {{path = "../{dependency.replace("-", "_")}"}}')
    else:
        lines.append('python = ">=3.14"')
    package_dir.joinpath("pyproject.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    source = package_dir / "src" / package
    source.mkdir(parents=True)
    (source / "__init__.py").write_text("", encoding="utf-8")


def _registry(repo: Path) -> None:
    roots = []
    for name, distribution, order in RELEASE:
        roots.append(
            {
                "name": name,
                "distribution": distribution,
                "release_order": order,
                "section": name,
                "source": f"{name}/src",
                "tests": None,
                "version_file": None,
                "version_style": None,
                "excluded_from": {},
            }
        )
    document = {"schema_version": 1, "description": "fixture", "packages": {"roots": roots}}
    registry = repo / "scripts" / "gate_registry.json"
    registry.parent.mkdir(parents=True)
    registry.write_text(json.dumps(document), encoding="utf-8")


def _wheel(repo: Path, distribution: str, requires: tuple[str, ...] = ()) -> Path:
    package = distribution.replace("-", "_")
    path = repo / "dist" / f"{package}-{VERSION}-py3-none-any{WHEEL_SUFFIX}"
    metadata = [
        "Metadata-Version: 2.1",
        f"Name: {distribution}",
        f"Version: {VERSION}",
        *(f"Requires-Dist: {requirement}" for requirement in requires),
        "Description-Content-Type: text/markdown",
        "",
        "# Fixture",
        "",
        "See the [repository](https://github.com/Experto-AI/quickscale).",
    ]
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            f"{package}-{VERSION}.dist-info/METADATA",
            "\n".join(metadata),
        )
    return path


def _sdist(
    repo: Path,
    distribution: str,
    requires: tuple[str, ...] = (),
    *,
    archived_dependency: tuple[str, str] | None = None,
    include_project: bool = True,
    include_readme: bool = True,
    include_source: bool = True,
    build_backend: str | None = "poetry.core.masonry.api",
    build_requires: str = "poetry-core>=2.0.0,<3.0.0",
    archived_version: str = VERSION,
    core_manifests: dict[str, bytes] | None = None,
    entry_point: tuple[str, str] | None = None,
    entry_point_group: str = "tool.poetry.scripts",
    legacy_entry_point: tuple[str, str] | None = None,
    legacy_plugin: tuple[str, str, str] | None = None,
    entry_point_module: bool = False,
) -> Path:
    package = distribution.replace("-", "_")
    path = repo / "dist" / f"{package}-{VERSION}{SDIST_SUFFIX}"
    pkg_info = (
        "\n".join(
            [
                "Metadata-Version: 2.1",
                f"Name: {distribution}",
                f"Version: {VERSION}",
                *(f"Requires-Dist: {requirement}" for requirement in requires),
                "",
            ]
        )
    ).encode()
    project_lines: list[str] = []
    if build_backend is not None:
        project_lines.extend(
            [
                "[build-system]",
                f'requires = ["{build_requires}"]',
                f'build-backend = "{build_backend}"',
                "",
            ]
        )
    project_lines.extend(
        [
            "[tool.poetry]",
            f'name = "{distribution}"',
            f'version = "{archived_version}"',
            'readme = "README.md"',
            "",
            "[tool.poetry.dependencies]",
            'python = ">=3.14"',
        ]
    )
    if archived_dependency is not None:
        name, value = archived_dependency
        project_lines.append(f'{name} = "{value}"')
    if entry_point is not None:
        name, value = entry_point
        project_lines.extend(["", f"[{entry_point_group}]", f'{name} = "{value}"'])
    if legacy_entry_point is not None:
        name, value = legacy_entry_point
        project_lines.extend(["", "[tool.poetry.scripts]", f'{name} = "{value}"'])
    if legacy_plugin is not None:
        group, name, value = legacy_plugin
        project_lines.extend(["", f'[tool.poetry.plugins."{group}"]', f'{name} = "{value}"'])
    project = ("\n".join(project_lines) + "\n").encode()
    members = [("PKG-INFO", pkg_info), ("pyproject.toml", project)]
    if include_readme:
        members.append(("README.md", b"fixture readme\n"))
    if include_source:
        members.append((f"src/{package}/__init__.py", b""))
    if entry_point_module:
        members.append((f"src/{package}/main.py", b"def cli():\n    pass\n"))
    for module, content in (core_manifests or {}).items():
        members.append((f"src/quickscale_core/data/manifests/{module}/module.yml", content))
    with tarfile.open(path, "w:gz") as archive:
        for file_name, payload in members:
            if file_name == "pyproject.toml" and not include_project:
                continue
            info = tarfile.TarInfo(f"{package}-{VERSION}/{file_name}")
            info.size = len(payload)
            archive.addfile(info, io.BytesIO(payload))
    return path


def _fixture(tmp_path: Path, *, cli_requirement: str = "quickscale-core (>=1.2.3,<2.0.0)") -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "VERSION").write_text(VERSION + "\n", encoding="utf-8")
    _registry(repo)
    _write_package(repo, "quickscale-core")
    _write_package(repo, "quickscale-cli", dependency="quickscale-core")
    (repo / "dist").mkdir()
    _wheel(repo, "quickscale-core")
    _wheel(repo, "quickscale-cli", requires=(cli_requirement,))
    _sdist(repo, "quickscale-core")
    _sdist(
        repo,
        "quickscale-cli",
        requires=(cli_requirement,),
        archived_dependency=("quickscale-core", "^1.2.3"),
    )
    return repo


def _manifest(repo: Path) -> Path:
    return repo / "release-candidate.json"


def _write(repo: Path) -> Path:
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert violations == []
    return _manifest(repo)


def test_write_and_verify_accept_a_complete_candidate(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    document = json.loads(manifest.read_text(encoding="utf-8"))
    assert document["version"] == VERSION
    assert [entry["name"] for entry in document["files"]] == [
        f"quickscale_core-{VERSION}-py3-none-any.whl",
        f"quickscale_core-{VERSION}.tar.gz",
        f"quickscale_cli-{VERSION}-py3-none-any.whl",
        f"quickscale_cli-{VERSION}.tar.gz",
    ]
    sums = manifest.with_name(candidate.SUMS_NAME)
    assert sums.is_file()
    assert [line.split("  ", 1)[1] for line in sums.read_text().splitlines()] == [
        entry["name"] for entry in document["files"]
    ]
    assert all(len(entry["sha256"]) == 64 for entry in document["files"])
    assert candidate.verify_manifest(repo, repo / "dist", manifest) == []
    wheels = candidate.manifest_paths(manifest, repo / "dist", candidate.WHEEL_KIND)
    assert len(wheels) == 2
    assert all(wheel.suffix == WHEEL_SUFFIX for wheel in wheels)


def test_extra_file_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    (repo / "dist" / "notes.txt").write_text("extra\n", encoding="utf-8")
    violations = candidate.verify_manifest(repo, repo / "dist", manifest)
    assert any("not listed in the manifest" in violation for violation in violations)


def test_mutated_file_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    wheel = next((repo / "dist").glob("*quickscale_core*whl"))
    with wheel.open("ab") as handle:
        handle.write(b"mutated")
    violations = candidate.verify_manifest(repo, repo / "dist", manifest)
    assert any("SHA-256" in violation for violation in violations)


def test_missing_sdist_is_rejected_without_writing_a_manifest(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    next((repo / "dist").glob("*quickscale_cli*.tar.gz")).unlink()
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("no sdist for release distribution quickscale-cli" in value for value in violations)
    assert not _manifest(repo).exists()


def test_symlink_in_dist_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    target = next((repo / "dist").glob("*quickscale_core*whl"))
    (repo / "dist" / "linked.whl").symlink_to(target)
    with pytest.raises(InspectionError, match="symlink"):
        candidate.verify_manifest(repo, repo / "dist", manifest)


def test_extra_distribution_wheel_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    _wheel(repo, "other-package")
    violations = candidate.verify_manifest(repo, repo / "dist", manifest)
    assert any("not listed in the manifest" in violation for violation in violations)


def test_sdist_range_must_match_the_source_declaration(tmp_path: Path) -> None:
    repo = _fixture(tmp_path, cli_requirement="quickscale-core (>=1.0.0,<2.0.0)")
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("does not match the declared policy" in value for value in violations)
    assert not _manifest(repo).exists()


def test_sdist_direct_reference_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path, cli_requirement="quickscale-core @ file:///tmp/quickscale_core.whl")
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("direct reference" in value for value in violations)


def test_wheel_range_must_match_the_source_declaration(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _wheel(repo, "quickscale-cli", requires=("quickscale-core (>=1.0.0,<2.0.0)",))
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("does not match the declared policy" in value for value in violations)


def test_manifest_order_follows_the_release_roster(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    registry = repo / "scripts" / "gate_registry.json"
    document = json.loads(registry.read_text(encoding="utf-8"))
    document["packages"]["roots"][0]["release_order"] = 20
    document["packages"]["roots"][1]["release_order"] = 10
    registry.write_text(json.dumps(document), encoding="utf-8")
    manifest = _write(repo)
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert [entry["name"] for entry in payload["files"]] == [
        f"quickscale_cli-{VERSION}-py3-none-any.whl",
        f"quickscale_cli-{VERSION}.tar.gz",
        f"quickscale_core-{VERSION}-py3-none-any.whl",
        f"quickscale_core-{VERSION}.tar.gz",
    ]


def test_sdist_without_build_configuration_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        include_project=False,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("missing pyproject.toml" in value for value in violations)
    assert not _manifest(repo).exists()


def test_sdist_without_build_system_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        build_backend=None,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("has no [build-system]" in value for value in violations)


def test_sdist_with_unsupported_build_backend_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        build_backend="missing_build_backend",
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("unsupported build backend" in value for value in violations)


def test_sdist_without_declared_readme_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        include_readme=False,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("declared readme 'README.md' is missing" in value for value in violations)


def test_sdist_without_package_source_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        include_source=False,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("package source src/quickscale_cli/ is missing" in value for value in violations)


def test_core_sdist_must_carry_the_bundled_manifests(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    module = repo / "quickscale_modules" / "alpha"
    module.mkdir(parents=True)
    (module / "module.yml").write_text("name: alpha\n", encoding="utf-8")
    _sdist(repo, "quickscale-core")
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("bundled manifest" in value and "missing" in value for value in violations)


def _declare_source_script(
    repo: Path, name: str = "quickscale", target: str = "quickscale_cli.main:cli"
) -> None:
    project = repo / "quickscale_cli" / "pyproject.toml"
    project.write_text(
        project.read_text(encoding="utf-8") + f'\n[tool.poetry.scripts]\n{name} = "{target}"\n',
        encoding="utf-8",
    )


def test_sdist_must_keep_the_source_entry_point(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(repo, "quickscale-cli")
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("entry-point declaration 'quickscale'" in value for value in violations)


def test_sdist_entry_point_group_must_match_the_source(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("quickscale", "quickscale_cli.main:cli"),
        entry_point_group="project.gui-scripts",
        entry_point_module=True,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("console entry-point declaration 'quickscale'" in value for value in violations)


def test_sdist_project_entry_point_wins_over_the_legacy_table(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("quickscale", "quickscale_cli.main:missing"),
        entry_point_group="project.scripts",
        legacy_entry_point=("quickscale", "quickscale_cli.main:cli"),
        entry_point_module=True,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("console entry-point declaration 'quickscale'" in value for value in violations)


def test_sdist_disjoint_project_and_legacy_scripts_use_project_table(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("other", "quickscale_cli.main:cli"),
        entry_point_group="project.scripts",
        legacy_entry_point=("quickscale", "quickscale_cli.main:cli"),
        entry_point_module=True,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("console entry-point declaration 'quickscale'" in value for value in violations)


def test_sdist_entry_point_module_must_exist(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("quickscale", "quickscale_cli.main:cli"),
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("entry-point module 'quickscale_cli.main'" in value for value in violations)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("quickscale", "quickscale_cli.main:cli"),
        entry_point_module=True,
    )
    _write(repo)


def test_sdist_legacy_plugin_console_group_overrides_the_source_entry_point(
    tmp_path: Path,
) -> None:
    """A legacy plugins console group replaces the script table Poetry emits."""
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        legacy_entry_point=("quickscale", "quickscale_cli.main:cli"),
        legacy_plugin=("console-scripts", "quickscale", "quickscale_cli.main:other"),
        entry_point_module=True,
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("console entry-point declaration 'quickscale'" in value for value in violations)


def test_sdist_build_requires_must_be_unconditional(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        build_requires="poetry-core>=2,<3; python_version < '3.14'",
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("must be unconditional" in value for value in violations)


def test_core_sdist_accepts_matching_bundled_manifests(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    module = repo / "quickscale_modules" / "alpha"
    module.mkdir(parents=True)
    content = b"name: alpha\n"
    (module / "module.yml").write_bytes(content)
    _sdist(repo, "quickscale-core", core_manifests={"alpha": content})
    _write(repo)


def test_sdist_with_an_out_of_root_member_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    path = repo / "dist" / f"quickscale_cli-{VERSION}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        payload = b"extra\n"
        info = tarfile.TarInfo("EXTRA.txt")
        info.size = len(payload)
        archive.addfile(info, io.BytesIO(payload))
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("out-of-root member" in value for value in violations)


def test_sdist_with_an_extra_top_level_directory_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    path = repo / "dist" / f"quickscale_cli-{VERSION}.tar.gz"
    augmented = repo / "dist" / "augmented.tar.gz"
    with tarfile.open(path) as source, tarfile.open(augmented, "w:gz") as target:
        for member in source.getmembers():
            target.addfile(member, source.extractfile(member) if member.isfile() else None)
        extra = tarfile.TarInfo("EXTRA")
        extra.type = tarfile.DIRTYPE
        target.addfile(extra)
    augmented.replace(path)
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("out-of-root member" in value for value in violations)


def test_sdist_archived_version_must_match_the_release(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(repo, "quickscale-cli", archived_version="9.8.7")
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("archived project version 9.8.7" in value for value in violations)


def test_buildability_rejects_a_rebuilt_wheel_with_the_wrong_identity(
    monkeypatch, tmp_path: Path
) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")

    def fake_run(args, **kwargs):
        wheel_dir = Path(args[args.index("--wheel-dir") + 1])
        (wheel_dir / "quickscale_cli-9.8.7-py3-none-any.whl").write_bytes(b"")
        return candidate.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(candidate.subprocess, "run", fake_run)
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert any("rebuilt wheel" in value for value in violations)


def test_buildability_rejects_an_incompatible_poetry_core_requirement(
    monkeypatch, tmp_path: Path
) -> None:
    repo = _fixture(tmp_path)
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    _sdist(repo, "quickscale-cli", build_requires="poetry-core>=999")
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert any("does not satisfy" in value for value in violations)


def _rebuilt_wheel(
    args: list[str],
    *,
    requires: tuple[str, ...] = ("quickscale-core (>=1.2.3,<2.0.0)",),
    entry_points: str | None = None,
) -> None:
    """Write one rebuilt-wheel fixture into the requested wheel directory."""
    wheel_dir = Path(args[args.index("--wheel-dir") + 1])
    wheel = wheel_dir / f"quickscale_cli-{VERSION}-py3-none-any.whl"
    metadata = "\n".join(
        [
            "Metadata-Version: 2.1",
            "Name: quickscale-cli",
            f"Version: {VERSION}",
            *(f"Requires-Dist: {requirement}" for requirement in requires),
            "Description-Content-Type: text/markdown",
            "",
            "# Fixture",
            "",
            "See the [repository](https://github.com/Experto-AI/quickscale).",
        ]
    )
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(f"quickscale_cli-{VERSION}.dist-info/METADATA", metadata)
        if entry_points is not None:
            archive.writestr(f"quickscale_cli-{VERSION}.dist-info/entry_points.txt", entry_points)


def test_buildability_rejects_a_rebuilt_wheel_with_a_changed_entry_point(
    monkeypatch, tmp_path: Path
) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")

    def fake_run(args, **kwargs):
        _rebuilt_wheel(
            args,
            entry_points="[console_scripts]\nquickscale = quickscale_cli.main:other\n",
        )
        return candidate.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(candidate.subprocess, "run", fake_run)
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert any(
        "rebuilt wheel adds console entry point 'quickscale'" in value for value in violations
    )


def test_real_poetry_rebuild_rejects_a_changed_existing_entry_target(tmp_path: Path) -> None:
    """Poetry's own backend rebuilds the changed target, and the check rejects it."""
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.2.3"),
        entry_point=("quickscale", "quickscale_cli.main:other"),
        entry_point_module=True,
    )
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    extracted = tmp_path / "extracted"
    with tarfile.open(sdist) as archive:
        archive.extractall(extracted, filter="data")
    project_root = next(extracted.iterdir())
    build = subprocess.run(  # non-core wheel build
        ["poetry", "build", "--format", "wheel"],
        cwd=project_root,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert build.returncode == 0, build.stderr
    wheel = next((project_root / "dist").glob("*.whl"))
    violations = rebuilt_entry_point_violations(
        sdist, wheel, candidate._source_entry_point_groups(repo, package)
    )
    assert any(
        "console entry point 'quickscale' differs from source" in value for value in violations
    )


def test_buildability_rejects_a_rebuilt_wheel_with_a_changed_existing_target(
    monkeypatch, tmp_path: Path
) -> None:
    """The rebuilt-wheel check rejects a same-name target change without Poetry Core."""
    repo = _fixture(tmp_path)
    _declare_source_script(repo)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")

    def fake_run(args, **kwargs):
        _rebuilt_wheel(
            args,
            entry_points="[console_scripts]\nquickscale = quickscale_cli.main:other\n",
        )
        return candidate.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(candidate.subprocess, "run", fake_run)
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert any(
        "console entry point 'quickscale' differs from source" in value for value in violations
    )


def test_buildability_rejects_a_rebuilt_wheel_with_a_changed_dependency_range(
    monkeypatch, tmp_path: Path
) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")

    def fake_run(args, **kwargs):
        _rebuilt_wheel(args, requires=("quickscale-core (>=1.0.0,<2.0.0)",))
        return candidate.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(candidate.subprocess, "run", fake_run)
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert any("does not match the declared policy" in value for value in violations)


def test_buildability_accepts_matching_rebuilt_metadata(monkeypatch, tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )
    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")

    def fake_run(args, **kwargs):
        _rebuilt_wheel(args)
        return candidate.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(candidate.subprocess, "run", fake_run)
    assert candidate.verify_sdist_buildability(repo, sdist, package, VERSION) == []


def test_build_sdists_proves_archive_buildability(tmp_path: Path) -> None:
    pytest.importorskip("poetry.core")
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    assert candidate.verify_manifest(repo, repo / "dist", manifest, build_sdists=True) == []


def test_build_sdists_does_not_build_after_an_integrity_violation(
    monkeypatch, tmp_path: Path
) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    wheel = next((repo / "dist").glob("*quickscale_core*whl"))
    with wheel.open("ab") as handle:
        handle.write(b"mutated")
    calls: list[Path] = []
    monkeypatch.setattr(
        candidate, "verify_sdist_buildability", lambda *args: calls.append(args[1]) or []
    )
    violations = candidate.verify_manifest(repo, repo / "dist", manifest, build_sdists=True)
    assert any("SHA-256" in violation for violation in violations)
    assert calls == []


def test_buildability_check_reports_a_pip_failure(monkeypatch, tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    package = next(
        package
        for package in workspace_packages.load_packages()
        if package.name == "quickscale_cli"
    )

    class Result:
        returncode = 1
        stderr = "BackendUnavailable: cannot import the backend\n"

    monkeypatch.setattr(candidate.metadata, "version", lambda name: "2.5.0")
    monkeypatch.setattr(candidate.subprocess, "run", lambda *args, **kwargs: Result())
    violations = candidate.verify_sdist_buildability(repo, sdist, package, VERSION)
    assert violations and "cannot build a wheel" in violations[0]


def test_archived_pyproject_range_must_match_the_source(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    _sdist(
        repo,
        "quickscale-cli",
        requires=("quickscale-core (>=1.2.3,<2.0.0)",),
        archived_dependency=("quickscale-core", "^1.0.0"),
    )
    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))
    assert any("archived quickscale-core range" in value for value in violations)


def test_manifest_version_must_match_version_file(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    document = json.loads(manifest.read_text(encoding="utf-8"))
    document["version"] = "9.9.9"
    manifest.write_text(json.dumps(document), encoding="utf-8")
    violations = candidate.verify_manifest(repo, repo / "dist", manifest)
    assert any("manifest version 9.9.9 != released" in value for value in violations)


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        (lambda document: document.update(schema_version=2), "schema_version"),
        (lambda document: document.update(files=[]), "non-empty list"),
        (
            lambda document: document["files"][0].update(sha256="not-a-digest"),
            "lowercase SHA-256",
        ),
        (lambda document: document["files"][0].update(extra=True), "unknown key"),
    ],
)
def test_malformed_manifest_is_refused(
    tmp_path: Path, mutation: Callable[[dict[str, Any]], None], message: str
) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    document = json.loads(manifest.read_text(encoding="utf-8"))
    mutation(document)
    manifest.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(InspectionError, match=message):
        candidate.verify_manifest(repo, repo / "dist", manifest)


def _run_cli(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(workspace_packages.ROOT / "scripts/release_candidate.py"), *arguments],
        capture_output=True,
        text=True,
    )


def test_cli_verify_fails_on_a_mutated_artifact(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    wheel = next((repo / "dist").glob("*quickscale_core*whl"))
    with wheel.open("ab") as handle:
        handle.write(b"mutated")
    result = _run_cli(
        repo,
        "verify",
        "--repo-root",
        str(repo),
        "--dist-dir",
        str(repo / "dist"),
        "--manifest",
        str(manifest),
    )
    assert result.returncode == 1, result.stderr
    assert "SHA-256" in result.stdout


def test_cli_rejects_a_bad_manifest_as_an_inspection_error(tmp_path: Path) -> None:
    manifest = tmp_path / "release-candidate.json"
    manifest.write_text("{not json", encoding="utf-8")
    result = _run_cli(
        tmp_path,
        "verify",
        "--repo-root",
        str(tmp_path),
        "--dist-dir",
        str(tmp_path / "dist"),
        "--manifest",
        str(manifest),
    )
    assert result.returncode == 2, result.stderr
    assert "not valid JSON" in result.stderr


def test_cli_lists_only_the_requested_kind(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    result = _run_cli(
        repo,
        "list",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(repo / "dist"),
        "--kind",
        "sdist",
    )
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == 2
    assert all(line.endswith(SDIST_SUFFIX) for line in lines)


def test_checksum_companion_must_match_the_manifest(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    sums = manifest.with_name(candidate.SUMS_NAME)
    lines = sums.read_text(encoding="utf-8").splitlines()
    lines[0] = "0" * 64 + "  " + lines[0].split("  ", 1)[1]
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")

    violations = candidate.verify_sums_file(manifest)

    assert any("digest" in violation for violation in violations)


def test_checksum_companion_rejects_missing_and_extra_entries(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    sums = manifest.with_name(candidate.SUMS_NAME)
    lines = sums.read_text(encoding="utf-8").splitlines()
    sums.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")

    violations = candidate.verify_sums_file(manifest)

    assert any("missing entry" in violation for violation in violations)

    lines.append("0" * 64 + "  extra.whl")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    violations = candidate.verify_sums_file(manifest)
    assert any("not listed in the manifest" in violation for violation in violations)


def test_stage_distribution_copies_only_its_manifest_files(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    output = tmp_path / "stage"

    staged = candidate.stage_distribution(manifest, repo / "dist", "quickscale-core", output)

    assert [path.name for path in staged] == [
        f"quickscale_core-{VERSION}-py3-none-any.whl",
        f"quickscale_core-{VERSION}.tar.gz",
    ]
    assert all(path.is_file() for path in staged)
    assert all(path.read_bytes() == (repo / "dist" / path.name).read_bytes() for path in staged)


def test_stage_distribution_refuses_a_non_empty_output(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    output = tmp_path / "stage"
    output.mkdir()
    (output / "leftover.whl").write_text("old\n", encoding="utf-8")

    with pytest.raises(InspectionError, match="not empty"):
        candidate.stage_distribution(manifest, repo / "dist", "quickscale-core", output)


def test_stage_distribution_refuses_an_unknown_distribution(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)

    with pytest.raises(InspectionError, match="no wheel or sdist"):
        candidate.stage_distribution(manifest, repo / "dist", "not-released", tmp_path / "stage")


def test_stage_distribution_refuses_a_symlinked_artifact(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    artifact = next((repo / "dist").glob("*quickscale_core*.whl"))
    target = repo / "dist" / "real.whl"
    artifact.rename(target)
    artifact.symlink_to(target)

    with pytest.raises(InspectionError, match="symlink"):
        candidate.stage_distribution(manifest, repo / "dist", "quickscale-core", tmp_path / "stage")


def test_list_can_filter_to_one_distribution(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)

    paths = candidate.manifest_paths(
        manifest, repo / "dist", candidate.WHEEL_KIND, "quickscale-cli"
    )

    assert [path.name for path in paths] == [f"quickscale_cli-{VERSION}-py3-none-any.whl"]


def test_cli_check_sums_and_stage_use_the_shared_reader(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    output = tmp_path / "stage"

    checksums = _run_cli(repo, "check-sums", "--manifest", str(manifest))
    assert checksums.returncode == 0, checksums.stderr

    staged = _run_cli(
        repo,
        "stage",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(repo / "dist"),
        "--distribution",
        "quickscale_cli",
        "--output",
        str(output),
    )
    assert staged.returncode == 0, staged.stderr
    assert sorted(path.name for path in output.iterdir()) == [
        f"quickscale_cli-{VERSION}-py3-none-any.whl",
        f"quickscale_cli-{VERSION}.tar.gz",
    ]

    sums = manifest.with_name(candidate.SUMS_NAME)
    lines = sums.read_text(encoding="utf-8").splitlines()
    sums.write_text("\n".join(lines[1:]) + "\n", encoding="utf-8")
    bad_checksums = _run_cli(repo, "check-sums", "--manifest", str(manifest))
    assert bad_checksums.returncode == 1
    assert "missing entry" in bad_checksums.stdout


def test_stage_distribution_verifies_the_destination_bytes(monkeypatch, tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    manifest = _write(repo)
    original_copy = candidate.shutil.copy2

    def corrupt_copy(source: Path, target: Path) -> None:
        original_copy(source, target)
        Path(target).write_bytes(Path(target).read_bytes() + b"corrupt")

    monkeypatch.setattr(candidate.shutil, "copy2", corrupt_copy)

    with pytest.raises(InspectionError, match="staged SHA-256"):
        candidate.stage_distribution(manifest, repo / "dist", "quickscale-core", tmp_path / "stage")


def test_hyphenated_artifact_filename_is_rejected(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    sdist = next((repo / "dist").glob("*quickscale_cli*.tar.gz"))
    sdist.rename(repo / "dist" / f"quickscale-cli-{VERSION}.tar.gz")

    violations = candidate.write_manifest(repo, repo / "dist", _manifest(repo))

    assert any("Poetry's quickscale_cli-" in value for value in violations)
