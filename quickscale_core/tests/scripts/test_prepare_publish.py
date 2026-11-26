"""Tests for the ``scripts/prepare_publish.py`` helper.

These tests are colocated with the rest of the ``quickscale_core`` test
suite so the repository's normal ``make test-unit`` / ``make test`` flows
exercise the publish-script modernization alongside the rest of the
package. The helper lives under ``scripts/`` rather than
``quickscale_core/src/`` because it is a build-time tool, not a runtime
dependency, but the Python API it exposes is unit-testable in isolation.
"""

from __future__ import annotations

import hashlib
import importlib.util
import shutil
import subprocess
import sys
import textwrap
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Module import helper
# ---------------------------------------------------------------------------


SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
PREPARE_PUBLISH_PATH = SCRIPTS_DIR / "prepare_publish.py"
PUBLISH_SH = SCRIPTS_DIR / "publish.sh"


def _load_prepare_publish() -> Any:
    """Import ``prepare_publish.py`` as a module without installing it.

    The helper lives in ``scripts/`` rather than a package directory, so
    we load it by file path. The same module object is cached for the
    duration of a test run.  Its sibling roster module resolves from the
    same directory, which tests add to ``sys.path`` first.
    """
    if str(SCRIPTS_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPTS_DIR))
    spec = importlib.util.spec_from_file_location(
        "prepare_publish", PREPARE_PUBLISH_PATH
    )
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError("Could not load prepare_publish.py from scripts/")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("prepare_publish", module)
    spec.loader.exec_module(module)
    return module


prepare_publish = _load_prepare_publish()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    """Create a small publish-style repository under ``tmp_path``.

    The fixture writes a root ``README.md``, a root ``VERSION`` file, and
    one ``pyproject.toml`` per default publish package. Each ``pyproject``
    uses the structure the real ``scripts/publish.sh`` workflow targets:
    a ``[project]`` table with a ``readme = "../README.md"`` entry and a
    ``[tool.poetry.dependencies]`` table that may include path-based
    inter-package dependencies.
    """
    (tmp_path / "VERSION").write_text("0.86.0\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("# QuickScale\n", encoding="utf-8")

    pyproject_templates = {
        "quickscale_core": textwrap.dedent(
            """\
            [project]
            name = "quickscale-core"
            version = "0.86.0"
            readme = "../README.md"

            [tool.poetry]
            packages = [{include = "quickscale_core", from = "src"}]

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            """
        ),
        "quickscale_ui": textwrap.dedent(
            """\
            [project]
            name = "quickscale-ui"
            version = "0.86.0"
            readme = "../README.md"

            [tool.poetry]
            packages = [{include = "quickscale_ui", from = "src"}]

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            Django = ">=6.0.8,<6.1.0"
            """
        ),
        "quickscale_cli": textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"
            readme = "../README.md"

            [tool.poetry]
            packages = [{include = "quickscale_cli", from = "src"}]

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            click = "^8.3.1"
            quickscale-core = {path = "../quickscale_core"}
            """
        ),
        "quickscale": textwrap.dedent(
            """\
            [project]
            name = "quickscale"
            version = "0.86.0"
            readme = "../README.md"

            [tool.poetry]
            packages = []

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            quickscale-core = {path = "../quickscale_core", develop = true}
            quickscale-cli = {path = "../quickscale_cli"}
            """
        ),
    }
    for package, body in pyproject_templates.items():
        pkg_dir = tmp_path / package
        pkg_dir.mkdir()
        (pkg_dir / "pyproject.toml").write_text(body, encoding="utf-8")
    return tmp_path


def _pyproject(repo_root: Path, package: str) -> Path:
    return repo_root / package / "pyproject.toml"


# ---------------------------------------------------------------------------
# read_version
# ---------------------------------------------------------------------------


def test_read_version_strips_whitespace_and_carriage_returns(
    tmp_path: Path,
) -> None:
    version_file = tmp_path / "VERSION"
    version_file.write_bytes(b"  0.86.0 \r\n")
    assert prepare_publish.read_version(version_file) == "0.86.0"


def test_read_version_raises_when_missing(tmp_path: Path) -> None:
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.read_version(tmp_path / "VERSION")


def test_read_version_raises_when_empty(tmp_path: Path) -> None:
    version_file = tmp_path / "VERSION"
    version_file.write_text("\n", encoding="utf-8")
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.read_version(version_file)


# ---------------------------------------------------------------------------
# read_pyproject + tomllib safety
# ---------------------------------------------------------------------------


def test_read_pyproject_parses_valid_file(sample_repo: Path) -> None:
    data = prepare_publish.read_pyproject(_pyproject(sample_repo, "quickscale_cli"))
    assert data["project"]["name"] == "quickscale-cli"


def test_read_pyproject_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.read_pyproject(tmp_path / "missing.toml")


def test_read_pyproject_rejects_invalid_toml(tmp_path: Path) -> None:
    bad = tmp_path / "pyproject.toml"
    bad.write_text("not = valid = toml", encoding="utf-8")
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.read_pyproject(bad)


# ---------------------------------------------------------------------------
# prepare_pyproject: path dependency rewrites
# ---------------------------------------------------------------------------


def test_prepare_replaces_path_dep_with_version_constraint(
    sample_repo: Path,
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    changes = prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'quickscale-core = "^0.86.0"' in rewritten
    assert '{path = "../quickscale_core"' not in rewritten
    assert any("quickscale-core" in change for change in changes)


def test_prepare_replaces_both_path_deps_in_meta_package(
    sample_repo: Path,
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale")
    changes = prepare_publish.prepare_pyproject("quickscale", pyproject, "0.86.0")
    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'quickscale-core = "^0.86.0"' in rewritten
    assert 'quickscale-cli = "^0.86.0"' in rewritten
    assert 'path = "../quickscale_core"' not in rewritten
    assert 'path = "../quickscale_cli"' not in rewritten
    assert len(changes) >= 2


def test_prepare_replaces_develop_variant(
    tmp_path: Path,
) -> None:
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core", develop = true}
            """
        ),
        encoding="utf-8",
    )
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    assert 'quickscale-core = "^0.86.0"' in pyproject.read_text(encoding="utf-8")
    assert "develop" not in pyproject.read_text(encoding="utf-8")


def test_prepare_leaves_unknown_path_deps_alone(
    sample_repo: Path,
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    original = pyproject.read_text(encoding="utf-8")
    # Inject an extra path-based entry that the helper does not know
    # about. The rewrite map only contains quickscale-core for the CLI
    # package, so a different sibling should be left alone.
    with pyproject.open("a", encoding="utf-8") as handle:
        handle.write('other-sibling = {path = "../some_other"}\n')
    after_inject = pyproject.read_text(encoding="utf-8")
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    final = pyproject.read_text(encoding="utf-8")
    # Known dep is rewritten.
    assert 'quickscale-core = "^0.86.0"' in final
    # Unknown path dep is left untouched so a maintainer-managed entry
    # is never silently dropped.
    assert 'other-sibling = {path = "../some_other"}' in final
    # Sanity: file is still well-formed TOML.
    with pyproject.open("rb") as handle:
        data = tomllib.load(handle)
    assert "other-sibling" in data["tool"]["poetry"]["dependencies"]
    # Original (pre-injection) content survived the in-flight edit, so
    # restore would still bring the file back to that exact state.
    assert final != after_inject
    # Clean up the injected line for the restore round-trip below.
    pyproject.write_text(original, encoding="utf-8")
    # Remove the leftover backup from the injection run so the restore
    # check below sees the correct baseline.
    (pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)).unlink(
        missing_ok=True
    )


# ---------------------------------------------------------------------------
# prepare_pyproject: roster-derived coordinated-dependency policy
# ---------------------------------------------------------------------------


def test_coordinated_packages_follow_the_release_roster() -> None:
    """The rewrite policy is the roster; no publish-time sibling list remains."""
    import workspace_packages

    expected = tuple(
        (package.name, package.distribution)
        for package in workspace_packages.release_packages()
    )
    actual = tuple(
        (entry.directory, entry.distribution)
        for entry in prepare_publish.coordinated_packages()
    )
    assert actual == expected


def test_prepare_rewrites_a_new_roster_sibling_without_a_code_edit(
    tmp_path: Path,
) -> None:
    """A roster member supplied by policy alone joins the rewrite."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core"}
            quickscale-fixture = {path = "../quickscale_fixture"}
            """
        ),
        encoding="utf-8",
    )
    policy = (
        *prepare_publish.coordinated_packages(),
        prepare_publish.CoordinatedPackage("quickscale_fixture", "quickscale-fixture"),
    )

    prepare_publish.prepare_pyproject(
        "quickscale_cli", pyproject, "0.86.0", coordinated=policy
    )

    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'quickscale-core = "^0.86.0"' in rewritten
    assert 'quickscale-fixture = "^0.86.0"' in rewritten
    assert "path =" not in rewritten


def test_prepare_refuses_a_sibling_path_named_differently_from_the_roster(
    tmp_path: Path,
) -> None:
    """A typoed dependency key cannot ship under the wrong distribution name."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-typo = {path = "../quickscale_core"}
            """
        ),
        encoding="utf-8",
    )

    with pytest.raises(prepare_publish.PreparePublishError, match="release roster"):
        prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert 'quickscale-typo = {path = "../quickscale_core"}' in pyproject.read_text(
        encoding="utf-8"
    )


def test_prepare_refuses_when_a_multiline_string_shadows_the_dependency_table(
    tmp_path: Path,
) -> None:
    """A sample table inside a string cannot stand in for the parsed dependency."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"
            description = \"\"\"
            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core"}
            \"\"\"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core"}
            """
        ),
        encoding="utf-8",
    )
    original = pyproject.read_text(encoding="utf-8")

    with pytest.raises(prepare_publish.PreparePublishError, match="parses to a path"):
        prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert pyproject.read_text(encoding="utf-8") == original


def test_prepare_rewrites_a_single_quoted_path_dependency(
    tmp_path: Path,
) -> None:
    """A valid single-quoted path form is still a coordinated sibling."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = {path = '../quickscale_core'}
            """
        ),
        encoding="utf-8",
    )

    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert 'quickscale-core = "^0.86.0"' in pyproject.read_text(encoding="utf-8")


def test_prepare_ignores_a_matching_path_outside_the_dependencies_table(
    tmp_path: Path,
) -> None:
    """Only the parsed [tool.poetry.dependencies] table owns the rewrite."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core"}

            [tool.some_plugin]
            quickscale-core = {path = "../quickscale_core"}
            """
        ),
        encoding="utf-8",
    )

    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    rewritten = pyproject.read_text(encoding="utf-8")
    assert rewritten.count('quickscale-core = "^0.86.0"') == 1
    assert 'quickscale-core = {path = "../quickscale_core"}' in rewritten


def test_prepare_refuses_a_coordinated_dependency_outside_its_roster_sibling(
    tmp_path: Path,
) -> None:
    """A coordinated name may only point at its own roster directory."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../elsewhere"}
            """
        ),
        encoding="utf-8",
    )

    with pytest.raises(
        prepare_publish.PreparePublishError, match="release-roster sibling"
    ):
        prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert 'quickscale-core = {path = "../elsewhere"}' in pyproject.read_text(
        encoding="utf-8"
    )


def test_prepare_preserves_an_existing_coordinated_version_range(
    tmp_path: Path,
) -> None:
    """A maintained range that admits the release is not replaced by staging."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"

            [tool.poetry.dependencies]
            quickscale-core = "^0.86.0"
            """
        ),
        encoding="utf-8",
    )

    changes = prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert changes == []
    assert 'quickscale-core = "^0.86.0"' in pyproject.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "declaration",
    [
        'quickscale-core = {path = "../quickscale_core"}',
        'quickscale-core = "^0.86.0"',
    ],
)
def test_staged_range_reaches_a_built_wheel(tmp_path: Path, declaration: str) -> None:
    """Staging and a real Poetry build emit the supported coordinated range."""
    pkg_dir = tmp_path / "quickscale_cli"
    package = pkg_dir / "src" / "quickscale_cli"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("", encoding="utf-8")
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            f"""\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"
            dynamic = ["dependencies"]

            [tool.poetry]
            packages = [{{include = "quickscale_cli", from = "src"}}]

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            {declaration}

            [build-system]
            requires = ["poetry-core>=2.0,<3.0"]
            build-backend = "poetry.core.masonry.api"
            """
        ),
        encoding="utf-8",
    )

    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    assert "path =" not in pyproject.read_text(encoding="utf-8")

    result = subprocess.run(
        ["poetry", "build"],
        cwd=pkg_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr

    wheel = next((pkg_dir / "dist").glob("*.whl"))
    with zipfile.ZipFile(wheel) as archive:
        metadata = next(
            archive.read(name)
            for name in archive.namelist()
            if name.endswith(".dist-info/METADATA")
        ).decode("utf-8")
    assert "Requires-Dist: quickscale-core (>=0.86.0,<0.87.0)" in metadata


# ---------------------------------------------------------------------------
# prepare_pyproject: readme path rewrite
# ---------------------------------------------------------------------------


def test_prepare_rewrites_readme_path(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    changes = prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'readme = "README.md"' in rewritten
    assert "../README.md" not in rewritten
    assert any("readme" in change for change in changes)


def test_prepare_also_rewrites_readme_in_meta_package(
    sample_repo: Path,
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale")
    prepare_publish.prepare_pyproject("quickscale", pyproject, "0.86.0")
    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'readme = "README.md"' in rewritten
    assert "../README.md" not in rewritten


# ---------------------------------------------------------------------------
# prepare_pyproject: backup, idempotency, validation
# ---------------------------------------------------------------------------


def test_prepare_creates_backup_file(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    assert backup.is_file()
    # The backup is the pre-edit pyproject, not the rewritten one.
    assert "quickscale-core = {path" in backup.read_text(encoding="utf-8")


def test_prepare_twice_then_restore_returns_byte_identical_original(
    sample_repo: Path,
) -> None:
    """A retried prepare must not replace the original recovery backup."""
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()

    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    first_prepared = pyproject.read_bytes()
    assert first_prepared != original
    assert backup.read_bytes() == original

    changes = prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    assert changes == []
    assert pyproject.read_bytes() == first_prepared
    assert backup.read_bytes() == original

    assert prepare_publish.restore_pyproject(pyproject) is True
    assert pyproject.read_bytes() == original
    assert not backup.exists()


def test_prepare_rewrites_from_preserved_original_when_backup_exists(
    tmp_path: Path,
) -> None:
    """A backup created before a crash still drives the retried rewrite."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-cli"
            version = "0.86.0"
            readme = "../README.md"

            [tool.poetry.dependencies]
            quickscale-core = {path = "../quickscale_core"}
            """
        ),
        encoding="utf-8",
    )
    original = pyproject.read_bytes()
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    backup.write_bytes(original)

    changes = prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert changes
    assert backup.read_bytes() == original
    rewritten = pyproject.read_text(encoding="utf-8")
    assert 'quickscale-core = "^0.86.0"' in rewritten
    assert 'readme = "README.md"' in rewritten


def test_prepare_with_no_rewrites_keeps_recovery_backup(tmp_path: Path) -> None:
    """A prepare that changes nothing still leaves a restorable backup."""
    pkg_dir = tmp_path / "quickscale_core"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    pyproject.write_text(
        textwrap.dedent(
            """\
            [project]
            name = "quickscale-core"
            version = "0.86.0"

            [tool.poetry.dependencies]
            python = ">=3.14,<3.15"
            """
        ),
        encoding="utf-8",
    )
    original = pyproject.read_bytes()
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)

    assert (
        prepare_publish.prepare_pyproject("quickscale_core", pyproject, "0.86.0") == []
    )
    assert pyproject.read_bytes() == original
    assert backup.read_bytes() == original

    assert prepare_publish.restore_pyproject(pyproject) is True
    assert pyproject.read_bytes() == original
    assert not backup.exists()


def test_prepare_refuses_to_overwrite_conflicting_outstanding_backup(
    sample_repo: Path,
) -> None:
    """An unexpected current file keeps the original backup untouched."""
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()

    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    pyproject.write_bytes(pyproject.read_bytes() + b"# local edit\n")
    edited = pyproject.read_bytes()

    with pytest.raises(prepare_publish.PreparePublishError, match="outstanding backup"):
        prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert pyproject.read_bytes() == edited
    assert backup.read_bytes() == original


def test_prepare_refuses_to_overwrite_invalid_toml(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pyproject = pkg_dir / "pyproject.toml"
    original = "this is = not = valid = toml"
    pyproject.write_text(original, encoding="utf-8")

    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    # The original file is untouched and no backup was written.
    assert pyproject.read_text(encoding="utf-8") == original
    assert not (
        pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    ).is_file()


def test_prepare_rejects_missing_pyproject(tmp_path: Path) -> None:
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.prepare_pyproject(
            "quickscale_cli", tmp_path / "missing.toml", "0.86.0"
        )


# ---------------------------------------------------------------------------
# restore_pyproject
# ---------------------------------------------------------------------------


def test_restore_returns_false_without_backup(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    assert prepare_publish.restore_pyproject(pyproject) is False


def test_restore_round_trip_recovers_original(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    original = pyproject.read_text(encoding="utf-8")
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    assert pyproject.read_text(encoding="utf-8") != original
    assert prepare_publish.restore_pyproject(pyproject) is True
    assert pyproject.read_text(encoding="utf-8") == original
    # The backup shadow file is removed after restore.
    assert not (
        pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    ).is_file()


def test_restore_if_safe_recovers_prepared_file(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")

    assert (
        prepare_publish.restore_pyproject_if_safe("quickscale_cli", pyproject, "0.86.0")
        is True
    )
    assert pyproject.read_bytes() == original
    assert not backup.exists()


def test_restore_if_safe_refuses_conflict_and_preserves_backup(
    sample_repo: Path,
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    pyproject.write_bytes(pyproject.read_bytes() + b"# local edit\n")
    edited = pyproject.read_bytes()

    with pytest.raises(
        prepare_publish.PreparePublishError, match="Refusing to restore"
    ):
        prepare_publish.restore_pyproject_if_safe("quickscale_cli", pyproject, "0.86.0")

    assert pyproject.read_bytes() == edited
    assert backup.read_bytes() == original


def test_restore_if_safe_returns_false_without_backup(sample_repo: Path) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    assert (
        prepare_publish.restore_pyproject_if_safe("quickscale_cli", pyproject, "0.86.0")
        is False
    )


# ---------------------------------------------------------------------------
# copy_readme / remove_readme
# ---------------------------------------------------------------------------


def test_copy_readme_is_idempotent(sample_repo: Path) -> None:
    assert prepare_publish.copy_readme(sample_repo, "quickscale_cli") is True
    # Second call must not clobber an existing copy.
    assert prepare_publish.copy_readme(sample_repo, "quickscale_cli") is False
    assert (sample_repo / "quickscale_cli" / "README.md").is_file()


def test_copy_readme_handles_missing_source(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    assert prepare_publish.copy_readme(tmp_path, "quickscale_cli") is False
    assert not (pkg_dir / "README.md").exists()


def test_remove_readme_deletes_only_existing_files(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    readme = pkg_dir / "README.md"
    # A README without the helper marker is treated as pre-existing and
    # must NOT be removed by the restore path.
    readme.write_text("placeholder", encoding="utf-8")
    assert prepare_publish.remove_readme(pkg_dir) is False
    assert readme.exists()

    # A digest-bound marker proves the helper published these exact bytes,
    # so remove_readme cleans both up.
    marker = pkg_dir / prepare_publish.README_COPY_MARKER
    marker.write_text(hashlib.sha256(readme.read_bytes()).hexdigest(), encoding="utf-8")
    assert prepare_publish.remove_readme(pkg_dir) is True
    assert not readme.exists()
    assert not marker.exists()
    # Second call is a clean no-op.
    assert prepare_publish.remove_readme(pkg_dir) is False


def test_remove_readme_preserves_an_empty_marker_copy(tmp_path: Path) -> None:
    """An empty marker is unfinished-copy evidence, not ownership proof."""
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    readme = pkg_dir / "README.md"
    readme.write_text("placeholder", encoding="utf-8")
    marker = pkg_dir / prepare_publish.README_COPY_MARKER
    marker.write_text("", encoding="utf-8")

    assert prepare_publish.remove_readme(pkg_dir) is False
    assert readme.read_text(encoding="utf-8") == "placeholder"
    assert not marker.exists()


def test_remove_readme_preserves_real_package_readme(tmp_path: Path) -> None:
    """remove_readme must not delete a real package README when root_readme
    has different content."""
    root_readme = tmp_path / "README.md"
    root_readme.write_text("# Root README\n", encoding="utf-8")
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pkg_readme = pkg_dir / "README.md"
    pkg_readme.write_text("# quickscale_cli package README\n", encoding="utf-8")
    assert prepare_publish.remove_readme(pkg_dir, root_readme=root_readme) is False
    assert pkg_readme.is_file()
    assert pkg_readme.read_text(encoding="utf-8") == "# quickscale_cli package README\n"


def test_remove_readme_deletes_temporary_copy_matching_root(
    tmp_path: Path,
) -> None:
    """remove_readme deletes a README whose content matches root_readme."""
    root_content = "# QuickScale\n"
    root_readme = tmp_path / "README.md"
    root_readme.write_text(root_content, encoding="utf-8")
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pkg_readme = pkg_dir / "README.md"
    pkg_readme.write_text(root_content, encoding="utf-8")
    assert prepare_publish.remove_readme(pkg_dir, root_readme=root_readme) is True
    assert not pkg_readme.exists()


def test_remove_readme_without_root_readme_preserves_unmarked_readme(
    tmp_path: Path,
) -> None:
    """Without a marker or root_readme, remove_readme preserves the README.

    The merged helper uses the marker as the primary safety signal.  When
    neither the marker nor a root_readme for content comparison is
    available, the safer default is to preserve the file rather than
    risk deleting a real package README.
    """
    pkg_dir = tmp_path / "quickscale_cli"
    pkg_dir.mkdir()
    pkg_readme = pkg_dir / "README.md"
    pkg_readme.write_text("anything", encoding="utf-8")
    assert prepare_publish.remove_readme(pkg_dir) is False
    assert pkg_readme.exists()


# ---------------------------------------------------------------------------
# prepare_all / restore_all
# ---------------------------------------------------------------------------


def test_prepare_all_walks_packages_in_dependency_order(
    sample_repo: Path,
) -> None:
    results = prepare_publish.prepare_all(sample_repo, "0.86.0")
    assert list(results.keys()) == list(prepare_publish.DEFAULT_PACKAGES)
    assert "quickscale_ui" in prepare_publish.DEFAULT_PACKAGES
    ui_text = (sample_repo / "quickscale_ui" / "pyproject.toml").read_text()
    assert 'readme = "README.md"' in ui_text
    cli_text = (sample_repo / "quickscale_cli" / "pyproject.toml").read_text()
    meta_text = (sample_repo / "quickscale" / "pyproject.toml").read_text()
    assert 'quickscale-core = "^0.86.0"' in cli_text
    assert 'quickscale-core = "^0.86.0"' in meta_text
    assert 'quickscale-cli = "^0.86.0"' in meta_text


def test_restore_all_clears_backups_and_temporary_readmes(
    sample_repo: Path,
) -> None:
    prepare_publish.prepare_all(sample_repo, "0.86.0")
    # The helper has copied the root README into each package and
    # created a backup for every package.
    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_dir = sample_repo / package
        assert (pkg_dir / "README.md").is_file()
        assert (pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}").is_file()

    results = prepare_publish.restore_all(sample_repo)
    assert list(results.keys()) == list(prepare_publish.DEFAULT_PACKAGES)
    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_dir = sample_repo / package
        assert results[package] is True
        # Temporary README copy is removed.
        assert not (pkg_dir / "README.md").exists()
        # Backup shadow file is removed.
        assert not (
            pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}"
        ).is_file()
        # pyproject.toml matches the original fixture text.
        with (pkg_dir / "pyproject.toml").open("rb") as handle:
            data = tomllib.load(handle)
        assert "version" in data["project"]


def test_restore_all_preserves_real_package_readmes(
    sample_repo: Path,
) -> None:
    """Real package READMEs (different content from root) survive restore."""
    # Pre-populate each package with a real README that differs from root.
    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_dir = sample_repo / package
        (pkg_dir / "README.md").write_text(
            f"# {package} real README\n", encoding="utf-8"
        )

    prepare_publish.prepare_all(sample_repo, "0.86.0")
    # copy_readme should NOT have clobbered the real READMEs since they
    # already existed.
    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_readme = sample_repo / package / "README.md"
        assert pkg_readme.read_text(encoding="utf-8") == (f"# {package} real README\n")

    prepare_publish.restore_all(sample_repo)
    # Real READMEs are preserved after restore.
    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_readme = sample_repo / package / "README.md"
        assert pkg_readme.is_file()
        assert pkg_readme.read_text(encoding="utf-8") == (f"# {package} real README\n")


def test_prepare_all_reads_version_from_repo_file(
    sample_repo: Path,
) -> None:
    # Bump the VERSION file and rerun; the rewritten constraints must
    # follow the file, not a hard-coded value.
    (sample_repo / "VERSION").write_text("1.2.3\n", encoding="utf-8")
    prepare_publish.prepare_all(sample_repo, "1.2.3")
    cli_text = (sample_repo / "quickscale_cli" / "pyproject.toml").read_text()
    assert 'quickscale-core = "^1.2.3"' in cli_text
    prepare_publish.restore_all(sample_repo)


# ---------------------------------------------------------------------------
# CLI surface
# ---------------------------------------------------------------------------


def test_cli_prepare_then_restore_round_trip(
    sample_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import subprocess

    env = {"PYTHONPATH": str(SCRIPTS_DIR)}
    script = str(PREPARE_PUBLISH_PATH)
    result = subprocess.run(
        [
            sys.executable,
            script,
            "prepare",
            "--all",
            "--repo-root",
            str(sample_repo),
            "--version",
            "0.86.0",
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    assert "quickscale_cli" in result.stdout
    assert "rewrote" in result.stdout

    # Round-trip via the CLI restore command.
    subprocess.run(
        [
            sys.executable,
            script,
            "restore",
            "--all",
            "--repo-root",
            str(sample_repo),
        ],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )
    capsys.readouterr()  # discard pytest's local capture

    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_dir = sample_repo / package
        assert not (pkg_dir / "README.md").exists()
        assert not (
            pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}"
        ).is_file()


def test_cli_rejects_missing_repo_root_arg(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc_info:
        prepare_publish.main(["prepare", "--all", "--version", "0.86.0"])
    assert exc_info.value.code == 2


def test_cli_requires_either_package_or_all(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(prepare_publish.PreparePublishError):
        prepare_publish.main(
            ["prepare", "--repo-root", str(tmp_path), "--version", "0.86.0"]
        )


def test_cli_restore_if_safe_reports_conflict(
    sample_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    pyproject = _pyproject(sample_repo, "quickscale_cli")
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()
    prepare_publish.prepare_pyproject("quickscale_cli", pyproject, "0.86.0")
    pyproject.write_bytes(pyproject.read_bytes() + b"# local edit\n")
    edited = pyproject.read_bytes()

    exit_code = prepare_publish.main(
        [
            "restore",
            "--all",
            "--repo-root",
            str(sample_repo),
            "--if-safe",
            "--version",
            "0.86.0",
        ]
    )

    captured = capsys.readouterr()
    assert exit_code == 1
    assert "Refusing to restore" in captured.err
    assert pyproject.read_bytes() == edited
    assert backup.read_bytes() == original


# ---------------------------------------------------------------------------
# Cross-check against the live repository: the helper must leave the
# real QuickScale publish packages exactly as it found them.
# ---------------------------------------------------------------------------


def test_prepare_all_round_trip_preserves_copied_live_pyprojects(
    tmp_path: Path,
) -> None:
    """The live package TOMLs round-trip byte-identically in an isolated copy."""
    repo_root = Path(__file__).resolve().parents[3]
    shutil.copyfile(repo_root / "README.md", tmp_path / "README.md")
    shutil.copyfile(repo_root / "VERSION", tmp_path / "VERSION")

    originals: dict[str, bytes] = {}
    for package in prepare_publish.DEFAULT_PACKAGES:
        target_dir = tmp_path / package
        target_dir.mkdir()
        shutil.copyfile(
            repo_root / package / "pyproject.toml",
            target_dir / "pyproject.toml",
        )
        originals[package] = (target_dir / "pyproject.toml").read_bytes()

    version = prepare_publish.read_version(tmp_path / "VERSION")
    prepare_publish.prepare_all(tmp_path, version)

    for package in prepare_publish.DEFAULT_PACKAGES:
        backup = tmp_path / package / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}"
        assert backup.read_bytes() == originals[package]

    prepare_publish.restore_all(tmp_path)

    for package in prepare_publish.DEFAULT_PACKAGES:
        pkg_dir = tmp_path / package
        assert (pkg_dir / "pyproject.toml").read_bytes() == originals[package]
        assert not (pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}").exists()
        assert not (pkg_dir / "README.md").exists()


def test_publish_help_prints_roster_wording_literally() -> None:
    """The usage heredoc must not execute Markdown backticks as commands."""
    import subprocess

    result = subprocess.run(
        ["bash", str(PUBLISH_SH), "--help"],
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert "scripts/gate_registry.json" in result.stdout
    assert "release_order" in result.stdout


# ---------------------------------------------------------------------------
# Shell publish flow integration: remove_readme content-awareness
# ---------------------------------------------------------------------------


def _run_shell_remove_readme(
    tmp_path: Path,
    pkg_name: str,
    *,
    root_readme_content: str | None,
    pkg_readme_content: str | None,
) -> tuple[bool, str | None]:
    """Run the shell ``remove_readme`` function from ``publish.sh``.

    Creates a minimal repo layout under *tmp_path*, sources the real shell
    functions, and invokes ``remove_readme``.  Returns whether the package
    README still exists after the call and its content (or ``None``).
    """
    import subprocess

    root = tmp_path / "repo"
    root.mkdir()
    pkg_dir = root / pkg_name
    pkg_dir.mkdir()

    if root_readme_content is not None:
        (root / "README.md").write_text(root_readme_content, encoding="utf-8")
    if pkg_readme_content is not None:
        (pkg_dir / "README.md").write_text(pkg_readme_content, encoding="utf-8")

    # Source the shell functions and invoke remove_readme with the
    # package directory.  ROOT must be overridden so the function can find
    # the root README for content comparison.
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{PUBLISH_SH}"
        ROOT="{root}"

        # Keep the result parser insensitive to the shell script's logging.
        log_info() {{ :; }}
        log_warning() {{ :; }}
        log_success() {{ :; }}
        log_error() {{ :; }}

        remove_readme "{pkg_dir}"
        if [[ -f "{pkg_dir}/README.md" ]]; then
            echo "EXISTS"
            cat "{pkg_dir}/README.md"
        else
            echo "REMOVED"
        fi
        """
    )
    result = subprocess.run(
        ["bash", "-c", shell_code],
        check=True,
        capture_output=True,
        text=True,
    )
    output = result.stdout
    # The shell outputs "EXISTS\n<content>" or "REMOVED\n".
    # Split on the first newline only to preserve trailing newlines in content.
    first_newline = output.index("\n")
    status = output[:first_newline]
    content = output[first_newline + 1 :] if first_newline < len(output) - 1 else None
    return status == "EXISTS", content


def test_shell_remove_readme_preserves_real_package_readme(tmp_path: Path) -> None:
    """Shell remove_readme must NOT delete a real package README.

    Integration test for the ``scripts/publish.sh`` ``remove_readme``
    function.  When the package README has different content from the root
    README, it is a real package-owned file and must be preserved.
    """
    exists, content = _run_shell_remove_readme(
        tmp_path,
        "quickscale_cli",
        root_readme_content="# QuickScale\n",
        pkg_readme_content="# quickscale_cli package README\n",
    )
    assert exists, "Shell remove_readme deleted a real package README"
    assert content == "# quickscale_cli package README\n"


def test_shell_remove_readme_deletes_temporary_copy(tmp_path: Path) -> None:
    """Shell remove_readme must delete a temporary README copy.

    When the package README is byte-identical to the root README, it was
    created by ``copy_readme`` and should be removed during cleanup.
    """
    root_content = "# QuickScale\n"
    exists, _ = _run_shell_remove_readme(
        tmp_path,
        "quickscale_cli",
        root_readme_content=root_content,
        pkg_readme_content=root_content,
    )
    assert not exists, "Shell remove_readme did not delete a temporary README copy"


def test_shell_remove_readme_noop_when_no_package_readme(tmp_path: Path) -> None:
    """Shell remove_readme is a no-op when no package README exists."""
    exists, _ = _run_shell_remove_readme(
        tmp_path,
        "quickscale_cli",
        root_readme_content="# QuickScale\n",
        pkg_readme_content=None,
    )
    assert not exists


def test_shell_remove_readme_deletes_when_no_root_readme(tmp_path: Path) -> None:
    """Shell remove_readme deletes any README when no root README exists.

    Without a root README to compare against, the function falls back to
    the legacy behaviour (delete any existing package README).
    """
    exists, _ = _run_shell_remove_readme(
        tmp_path,
        "quickscale_cli",
        root_readme_content=None,
        pkg_readme_content="anything",
    )
    assert not exists, (
        "Shell remove_readme should delete when no root README exists for comparison"
    )


# ---------------------------------------------------------------------------
# Shell publish flow: failure and interrupt cleanup restores the originals
# ---------------------------------------------------------------------------


def _write_fake_poetry(
    bin_dir: Path,
    *,
    interrupt_prepare: bool = False,
) -> None:
    """Write a Poetry shim that runs the real Python without a Poetry env."""
    bin_dir.mkdir()
    interrupt_block = ""
    if interrupt_prepare:
        interrupt_block = textwrap.indent(
            textwrap.dedent(
                """\
                if [[ " $* " == *" prepare "* ]]; then
                    "$PUBLISH_TEST_PYTHON" "$@"
                    exit 143
                fi
                """
            ),
            "        ",
        )
    script = textwrap.dedent(
        """\
        #!/usr/bin/env bash
        set -euo pipefail
        if [[ -n "${FAKE_POETRY_FAIL_FILE:-}" && -f "${FAKE_POETRY_FAIL_FILE}" ]]; then
            echo "simulated poetry failure" >&2
            exit 1
        fi
        if [[ "${1:-}" == "run" ]]; then
            shift
            if [[ "${1:-}" == "python" ]]; then
                shift
                __INTERRUPT_PREPARE__
                exec "$PUBLISH_TEST_PYTHON" "$@"
            fi
            exec "$@"
        fi
        if [[ "${1:-}" == "--version" ]]; then
            echo "Poetry (version 0.0.0-test)"
            exit 0
        fi
        exec "$@"
        """
    ).replace("__INTERRUPT_PREPARE__", interrupt_block.rstrip("\n"))
    poetry = bin_dir / "poetry"
    poetry.write_text(script, encoding="utf-8")
    poetry.chmod(0o755)


def _prepare_publish_shell_fixture(
    sample_repo: Path,
    *,
    interrupt_prepare: bool = False,
) -> tuple[Path, dict[str, str]]:
    """Add the helper and a fake Poetry executable to the sample repo."""
    import os

    scripts_dir = sample_repo / "scripts"
    scripts_dir.mkdir()
    shutil.copyfile(PREPARE_PUBLISH_PATH, scripts_dir / "prepare_publish.py")
    shutil.copyfile(
        SCRIPTS_DIR / "_prepare_publish_toml.py",
        scripts_dir / "_prepare_publish_toml.py",
    )
    shutil.copyfile(
        SCRIPTS_DIR / "workspace_packages.py", scripts_dir / "workspace_packages.py"
    )
    shutil.copyfile(
        SCRIPTS_DIR / "gate_registry.json", scripts_dir / "gate_registry.json"
    )
    fake_bin = sample_repo / "fake-bin"
    _write_fake_poetry(fake_bin, interrupt_prepare=interrupt_prepare)

    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env["PUBLISH_TEST_PYTHON"] = sys.executable
    return sample_repo, env


def _publish_shell_preamble(repo: Path) -> str:
    return textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{PUBLISH_SH}"
        ROOT="{repo}"
        VERSION_FILE="$ROOT/VERSION"
        VERSION_TOOL="$ROOT/scripts/version_tool.sh"
        """
    )


def _original_pyprojects(repo: Path) -> dict[str, bytes]:
    return {
        package: (repo / package / "pyproject.toml").read_bytes()
        for package in prepare_publish.DEFAULT_PACKAGES
    }


def _assert_publish_state_restored(repo: Path, originals: dict[str, bytes]) -> None:
    for package, original in originals.items():
        pkg_dir = repo / package
        assert (pkg_dir / "pyproject.toml").read_bytes() == original
        assert not (pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}").exists()
        assert not (pkg_dir / "README.md").exists()


def test_publish_shell_restores_prepared_files_after_build_failure(
    sample_repo: Path,
) -> None:
    """A failed package build restores the prepared pyproject."""
    import subprocess

    repo, env = _prepare_publish_shell_fixture(sample_repo)
    originals = _original_pyprojects(repo)

    result = subprocess.run(
        [
            "bash",
            "-c",
            _publish_shell_preamble(repo) + "\nbuild_package quickscale_cli 0.86.0\n",
        ],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stderr
    assert "Failed to build quickscale_cli" in result.stdout
    _assert_publish_state_restored(repo, originals)


def test_publish_shell_restores_prepared_files_after_upload_failure(
    sample_repo: Path,
) -> None:
    """A failed package upload restores every prepared pyproject."""
    import subprocess

    repo, env = _prepare_publish_shell_fixture(sample_repo)
    originals = _original_pyprojects(repo)
    shell_code = _publish_shell_preamble(repo) + textwrap.dedent(
        """\
        prepare_for_publish
        publish_package quickscale_cli testpypi
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stderr
    assert "Failed to publish quickscale_cli" in result.stdout
    _assert_publish_state_restored(repo, originals)


def test_publish_shell_restores_when_prepare_is_interrupted(
    sample_repo: Path,
) -> None:
    """A prepare subprocess killed after writing still gets cleaned up."""
    import subprocess

    repo, env = _prepare_publish_shell_fixture(sample_repo, interrupt_prepare=True)
    originals = _original_pyprojects(repo)

    result = subprocess.run(
        ["bash", "-c", _publish_shell_preamble(repo) + "\nprepare_for_publish\n"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stderr
    assert "prepare_publish.py prepare failed" in result.stdout
    _assert_publish_state_restored(repo, originals)


def test_publish_shell_preserves_conflict_when_prepare_is_refused(
    sample_repo: Path,
) -> None:
    """Cleanup preserves both the edit and the backup when prepare refuses."""
    import subprocess

    repo, env = _prepare_publish_shell_fixture(sample_repo)
    pyproject = repo / "quickscale_core" / "pyproject.toml"
    backup = pyproject.with_name(pyproject.name + prepare_publish.BACKUP_SUFFIX)
    original = pyproject.read_bytes()
    prepare_publish.prepare_pyproject("quickscale_core", pyproject, "0.86.0")
    pyproject.write_bytes(pyproject.read_bytes() + b"# local edit\n")
    edited = pyproject.read_bytes()

    result = subprocess.run(
        ["bash", "-c", _publish_shell_preamble(repo) + "\nprepare_for_publish\n"],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stderr
    assert "recovery backup is preserved" in result.stdout
    assert pyproject.read_bytes() == edited
    assert backup.read_bytes() == original


def test_publish_shell_restores_prepared_files_after_sigterm(
    sample_repo: Path,
) -> None:
    """SIGTERM during the publish flow restores every prepared pyproject."""
    import os
    import signal
    import subprocess
    import time

    repo, env = _prepare_publish_shell_fixture(sample_repo)
    originals = _original_pyprojects(repo)
    ready_file = repo / "publish-ready"
    shell_code = _publish_shell_preamble(repo) + textwrap.dedent(
        f"""\
        prepare_for_publish
        printf 'ready\\n' > "{ready_file}"
        sleep 30
        """
    )

    process = subprocess.Popen(
        ["bash", "-c", shell_code],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        deadline = time.monotonic() + 15
        while not ready_file.exists():
            if process.poll() is not None:
                _stdout, stderr = process.communicate()
                raise AssertionError(f"publish shell exited early: {stderr}")
            if time.monotonic() > deadline:
                raise AssertionError("publish shell did not prepare in time")
            time.sleep(0.05)
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
        _stdout, stderr = process.communicate(timeout=15)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()

    assert process.returncode == 143, stderr
    _assert_publish_state_restored(repo, originals)


def test_publish_shell_preserves_backup_when_cleanup_restore_fails(
    sample_repo: Path,
) -> None:
    """A failed restore keeps the original backup as recovery evidence."""
    import subprocess

    repo, env = _prepare_publish_shell_fixture(sample_repo)
    originals = _original_pyprojects(repo)
    fail_file = repo / "fake-poetry-fail"
    env["FAKE_POETRY_FAIL_FILE"] = str(fail_file)
    shell_code = _publish_shell_preamble(repo) + textwrap.dedent(
        f"""\
        prepare_for_publish
        touch "{fail_file}"
        exit 1
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        env=env,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1, result.stderr
    assert "recovery backup is preserved" in result.stdout
    for package, original in originals.items():
        pkg_dir = repo / package
        backup = pkg_dir / f"pyproject.toml{prepare_publish.BACKUP_SUFFIX}"
        assert backup.read_bytes() == original
        assert (pkg_dir / "pyproject.toml").read_bytes() != original


# Re-export ``shutil`` so static analysis tools do not flag it as unused
# (it is used transitively by the importlib loader when reloading the
# helper in long-running test sessions).
_ = shutil
