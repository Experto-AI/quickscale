"""CLI controls for patch-level lockstep and existing lockfile ownership."""

import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from quickscale_cli.commands._deploy_steps import _check_poetry_lock_step
from quickscale_cli.utils import _dependency_write, _railway_project
from quickscale_cli.utils._dependency_sync_ops import lockstep_wheels_available
from quickscale_core.utils.poetry_env import build_isolated_poetry_env


@pytest.mark.parametrize("distribution", ["quickscale-core", "quickscale-ui"])
def test_lockstep_admits_release_but_not_earlier_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, distribution: str
) -> None:
    """Apply's wheelhouse admission enforces the CLI's release floor."""
    monkeypatch.setattr(_dependency_write, "CORE_VERSION", "0.90.3")
    pin = _dependency_write._published_path_dependency_spec(distribution)
    assert pin == ">=0.90.3,<0.91.0"
    wheel_prefix = distribution.replace("-", "_")
    earlier = tmp_path / f"{wheel_prefix}-0.90.2-py3-none-any.whl"
    earlier.touch()
    assert not lockstep_wheels_available(tmp_path, {distribution: pin})

    earlier.rename(tmp_path / f"{wheel_prefix}-0.90.3-py3-none-any.whl")
    assert lockstep_wheels_available(tmp_path, {distribution: pin})


def test_accepted_poetry_lock_is_not_rewritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A successful Poetry check leaves the admitted project's lock alone."""
    if shutil.which("poetry") is None:
        pytest.skip("Poetry is required to verify a real lock")
    # No dependencies: resolve a real lock without consulting any index.
    pyproject = b'[tool.poetry]\nname = "lock-probe"\npackage-mode = false\n'
    lock_path = tmp_path / "poetry.lock"
    (tmp_path / "pyproject.toml").write_bytes(pyproject)
    result = subprocess.run(
        ["poetry", "lock", "--no-interaction"],
        cwd=tmp_path,
        env=build_isolated_poetry_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    lock = lock_path.read_bytes() + b"\n# retain project-owned lock formatting\n"
    lock_path.write_bytes(lock)
    monkeypatch.chdir(tmp_path)
    consistent, message = _railway_project.check_poetry_lock_consistency(
        pyproject, lock, admitted=True
    )
    assert consistent, message
    repair = Mock(side_effect=AssertionError("An accepted lock must not be repaired"))
    monkeypatch.setattr(_railway_project, "fix_poetry_lock", repair)

    repaired = _check_poetry_lock_step(
        pyproject_bytes=pyproject, lock_bytes=lock, admitted=True
    )
    assert repaired is None
    repair.assert_not_called()
    assert lock_path.read_bytes() == lock
