"""Generated distribution pins use the complete release version."""

import subprocess
import sys
import tomllib
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    ("version", "expected"),
    [("0.90.0", ">=0.90.0,<0.91.0"), ("0.90.3", ">=0.90.3,<0.91.0")],
)
def test_generated_lockstep_floor_includes_patch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, version: str, expected: str
) -> None:
    """Both dependencies in the rendered project keep the full release floor."""
    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    project = tmp_path / "patchprobe"
    source = Path(__file__).resolve().parents[1] / "src"
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """\
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from quickscale_core import version

version.__version__ = sys.argv[2]
from quickscale_core.generator import ProjectGenerator

ProjectGenerator(selected_modules=[]).generate("patchprobe", Path(sys.argv[3]))
""",
            str(source),
            version,
            str(project),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr

    with (project / "pyproject.toml").open("rb") as stream:
        dependencies = tomllib.load(stream)["tool"]["poetry"]["dependencies"]
    assert dependencies["quickscale-core"] == expected
    assert dependencies["quickscale-ui"] == expected
