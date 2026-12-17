"""a built quickscale-core wheel and sdist carry the bundled manifests.

The bundled manifests under ``quickscale_core/data/manifests/`` are not
tracked sources; the wheel build materializes them from
``quickscale_modules/*/module.yml``.  This test builds a real wheel from the
repository tree and inspects its members, so a build that stops materializing
them (or ships a stale set) fails here instead of at a generated project's
startup retired-setting refusal.  The same artifacts must carry the
project-contract declaration index and its ``contract_steps/*.yml`` release
files byte for byte, or the installed loader cannot read the shipped steps.
The sdist is asserted directly: a wheel rebuilt from it is only as complete
as the sdist it was rebuilt from.

The build deliberately runs inside the repository's Git work tree: Poetry
applies the repository's VCS ignore rules to wheel contents, so a source copy
outside Git would not exercise the same filtering a maintainer's build sees.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PACKAGE_DIR = _REPO_ROOT / "quickscale_core"
_MODULES_DIR = _REPO_ROOT / "quickscale_modules"
_MATERIALIZER = _REPO_ROOT / "scripts" / "sync_module_manifests.py"

#: Wheel member prefix for the bundled package data.
_MEMBER_PREFIX = "quickscale_core/data/manifests/"

#: Wheel members of the project-contract declaration index and release files.
_CONTRACT_INDEX_MEMBER = "quickscale_core/data/project_contract.yml"
_CONTRACT_STEPS_PREFIX = "quickscale_core/data/contract_steps/"
_CONTRACT_STEPS_DIR = (
    _REPO_ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "data"
    / "contract_steps"
)


def _materialize_bundled_manifests() -> None:
    result = subprocess.run(
        [sys.executable, str(_MATERIALIZER), str(_REPO_ROOT)],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        "manifest materialization failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )


def _build_core_wheel(output_dir: Path) -> Path:
    """Build one real wheel of the repository package as it stands."""
    output_dir.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        ["poetry", "build", "--format", "wheel", "--output", str(output_dir)],
        cwd=_PACKAGE_DIR,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )
    assert result.returncode == 0, (
        "quickscale-core wheel build failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    wheels = sorted(output_dir.glob("quickscale_core-*.whl"))
    assert len(wheels) == 1, (
        "expected exactly one quickscale-core wheel, got "
        f"{[wheel.name for wheel in wheels]}"
    )
    return wheels[0]


def _build_core_sdist(output_dir: Path) -> Path:
    """Build one real sdist of the repository package as it stands."""
    output_dir.mkdir(parents=True, exist_ok=True)
    environment = dict(os.environ)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        ["poetry", "build", "--format", "sdist", "--output", str(output_dir)],
        cwd=_PACKAGE_DIR,
        capture_output=True,
        text=True,
        timeout=180,
        env=environment,
    )
    assert result.returncode == 0, (
        "quickscale-core sdist build failed:\n"
        f"stdout: {result.stdout}\nstderr: {result.stderr}"
    )
    sdists = sorted(output_dir.glob("quickscale_core-*.tar.gz"))
    assert len(sdists) == 1, (
        "expected exactly one quickscale-core sdist, got "
        f"{[sdist.name for sdist in sdists]}"
    )
    return sdists[0]


def _source_contract_bytes() -> dict[str, bytes]:
    """Return the declaration index and release files with their member names."""
    return {
        _CONTRACT_INDEX_MEMBER: (
            _CONTRACT_STEPS_DIR.parent / "project_contract.yml"
        ).read_bytes(),
        **{
            f"{_CONTRACT_STEPS_PREFIX}{entry.name}": entry.read_bytes()
            for entry in sorted(_CONTRACT_STEPS_DIR.glob("*.yml"))
        },
    }


#: Exact sdist members of the declaration, under the archive root's ``src/``.
_SDIST_CONTRACT_RE = re.compile(
    r"^[^/]+/src/quickscale_core/data/(project_contract\.yml|contract_steps/[^/]+\.yml)$"
)


def _sdist_contract_member(name: str) -> str | None:
    """Return the canonical member name for an exact sdist contract path."""
    match = _SDIST_CONTRACT_RE.match(name)
    return f"quickscale_core/data/{match.group(1)}" if match else None


def _assert_contract_bytes(members: dict[str, bytes], source: dict[str, bytes]) -> None:
    """Fail unless the artifact carries the declaration byte for byte."""
    assert len(source) > 1, "no contract_steps release files discovered"
    assert members == source, (
        f"missing: {sorted(set(source) - set(members))}; "
        f"unexpected: {sorted(set(members) - set(source))}; "
        f"differing: {sorted(k for k in source.keys() & members.keys() if members[k] != source[k])}"
    )


def test_built_wheel_carries_the_materialized_manifests(tmp_path: Path) -> None:
    """The wheel's bundled manifests equal the module manifests at build time."""
    _materialize_bundled_manifests()
    wheel = _build_core_wheel(tmp_path / "wheelhouse")

    with zipfile.ZipFile(wheel) as archive:
        members = {
            name[len(_MEMBER_PREFIX) :]: archive.read(name)
            for name in archive.namelist()
            if name.startswith(_MEMBER_PREFIX) and name.endswith("/module.yml")
        }
        contract_members = {
            name: archive.read(name)
            for name in archive.namelist()
            if name == _CONTRACT_INDEX_MEMBER or name.startswith(_CONTRACT_STEPS_PREFIX)
        }

    source_manifests = {
        f"{entry.name}/module.yml": (entry / "module.yml").read_bytes()
        for entry in sorted(_MODULES_DIR.iterdir())
        if entry.is_dir() and (entry / "module.yml").is_file()
    }
    assert source_manifests, "no module manifests discovered in the repository"
    assert members == source_manifests

    _assert_contract_bytes(contract_members, _source_contract_bytes())


def test_built_sdist_carries_the_contract_declaration(tmp_path: Path) -> None:
    """The sdist carries the declaration index and release files byte for byte."""
    _materialize_bundled_manifests()
    sdist = _build_core_sdist(tmp_path / "sdisthouse")

    members: dict[str, bytes] = {}
    with tarfile.open(sdist, "r:gz") as archive:
        for name in archive.getnames():
            member = _sdist_contract_member(name)
            if member is None:
                continue
            extracted = archive.extractfile(name)
            assert extracted is not None, f"sdist member {name} is not a file"
            members[member] = extracted.read()

    _assert_contract_bytes(members, _source_contract_bytes())


def test_sdist_member_match_rejects_misplaced_contract_files() -> None:
    """Only exact ``src/`` package members count as declaration bytes."""
    canonical = (
        "quickscale_core-0.91.0/src/quickscale_core/data/contract_steps/0.91.0.yml"
    )
    assert (
        _sdist_contract_member(canonical)
        == "quickscale_core/data/contract_steps/0.91.0.yml"
    )
    misplaced = (
        "quickscale_core-0.91.0/docs/quickscale_core/data/contract_steps/0.91.0.yml"
    )
    assert _sdist_contract_member(misplaced) is None
    nested = (
        "quickscale_core-0.91.0/src/quickscale_core/data/contract_steps/sub/0.91.0.yml"
    )
    assert _sdist_contract_member(nested) is None


def test_contract_assembly_rejects_a_missing_release_file() -> None:
    """The member comparison fails when a release YAML is absent."""
    source = _source_contract_bytes()
    members = dict(source)
    del members[sorted(source)[1]]

    with pytest.raises(AssertionError, match="missing:"):
        _assert_contract_bytes(members, source)
