"""Focused tests for the installed-wheel stage's shared-preparation boundary."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent
WRAPPER = SCRIPTS / "provision_installed_venv.sh"
VERSION = "0.90.0"
PREPARE_FAILURE = "import sys\nsys.exit(37)\n"


def _write_repo(root: Path, *, failing_prepare: bool = True) -> Path:
    """Create a minimal repository the provisioner accepts as REPO_ROOT."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "VERSION").write_text(f"{VERSION}\n", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "fake-monorepo"\nversion = "0.0.0"\nrequires-python = ">=3.14,<3.15"\n',
        encoding="utf-8",
    )
    (root / "README.md").write_text("# fake repo\n", encoding="utf-8")
    scripts = root / "scripts"
    scripts.mkdir()
    shutil.copyfile(SCRIPTS / "workspace_packages.py", scripts / "workspace_packages.py")
    shutil.copyfile(SCRIPTS / "gate_registry.json", scripts / "gate_registry.json")
    for package in ("quickscale_core", "quickscale_ui", "quickscale_cli", "quickscale"):
        package_dir = root / package
        package_dir.mkdir()
        (package_dir / "pyproject.toml").write_text(
            f'[project]\nname = "{package.replace("_", "-")}"\n'
            f'version = "{VERSION}"\nrequires-python = ">=3.14,<3.15"\n',
            encoding="utf-8",
        )
    if failing_prepare:
        (scripts / "prepare_publish.py").write_text(PREPARE_FAILURE, encoding="utf-8")
    return root


def _environment(tmp_path: Path) -> dict[str, str]:
    """Return a PATH/TMPDIR environment with the fake Poetry on it."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3.14").symlink_to(sys.executable)
    poetry = bin_dir / "poetry"
    poetry.write_text(
        "#!/usr/bin/env bash\n"
        'echo "$@" >> "$FAKE_POETRY_LOG"\n'
        'if [[ "${1:-}" == "--version" ]]; then\n'
        '  echo "Poetry (version 2.4.1)"\n'
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    tmp_root = tmp_path / "tmp"
    tmp_root.mkdir()
    env = os.environ.copy()
    env["PATH"] = os.pathsep.join((str(bin_dir), env.get("PATH", "")))
    env["TMPDIR"] = str(tmp_root)
    env["FAKE_POETRY_LOG"] = str(tmp_path / "poetry.log")
    env.pop("_QS_SMOKE_REGRESSION_CORE", None)
    return env


def test_provisioner_propagates_prepare_failure_direct(tmp_path: Path) -> None:
    """The public provisioner exits with the preparation status and cleans up."""
    repo = _write_repo(tmp_path / "repo")
    environment = _environment(tmp_path)
    output = tmp_path / "output"

    result = subprocess.run(
        [str(WRAPPER), str(repo), str(output)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 37, result.stderr
    assert result.stdout == ""
    assert not output.exists()
    assert "shared release preparation failed for quickscale_core" in result.stderr
    assert list((tmp_path / "tmp").iterdir()) == []
    poetry_log = Path(environment["FAKE_POETRY_LOG"]).read_text(encoding="utf-8")
    assert "build" not in poetry_log.split()


def test_provisioner_propagates_prepare_failure_in_command_substitution(
    tmp_path: Path,
) -> None:
    """The sourced smoke substitution keeps the failure status and cleans up."""
    repo = _write_repo(tmp_path / "repo")
    environment = _environment(tmp_path)
    output = tmp_path / "output"
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -uo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'output="$(quickscale_provision_installed_venv "{repo}" "{output}")"\n'
        "status=$?\n"
        "printf 'STATUS=%s\\n' \"$status\"\n"
        "printf 'CAPTURED=%s\\n' \"$output\"\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", str(runner)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 0, result.stderr
    assert "STATUS=37" in result.stdout
    assert "CAPTURED=\n" in result.stdout
    assert not output.exists()
    assert "shared release preparation failed for quickscale_core" in result.stderr
    assert list((tmp_path / "tmp").iterdir()) == []
    poetry_log = Path(environment["FAKE_POETRY_LOG"]).read_text(encoding="utf-8")
    assert "build" not in poetry_log.split()


def test_stage_package_reports_a_partial_copy(tmp_path: Path) -> None:
    """A failed package copy stops staging even in a command substitution."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    environment = _environment(tmp_path)
    fake_bin = Path(environment["PATH"].split(os.pathsep)[0])
    failing_cp = fake_bin / "cp"
    failing_cp.write_text("#!/usr/bin/env bash\nexit 23\n", encoding="utf-8")
    failing_cp.chmod(0o755)
    stage = tmp_path / "stage"
    stage.mkdir()
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -euo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'_QS_IV_PYTHON_BIN="{sys.executable}"\n'
        f'_QS_IV_STAGE_DIR="{stage}"\n'
        'if output="$(_qs_iv_stage_package quickscale_core 0.90.0 '
        f'"{repo}")"; then\n'
        "  printf 'OUTPUT=%s\\n' \"$output\"\n"
        "else\n"
        "  echo STAGE_FAILED >&2\n"
        "  exit 4\n"
        "fi\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", str(runner)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 4, result.stderr
    assert "could not copy quickscale_core into the staging area" in result.stderr
    assert "STAGE_FAILED" in result.stderr
    assert "OUTPUT=" not in result.stdout


def test_root_readme_copy_failure_preserves_status_and_cleanup(tmp_path: Path) -> None:
    """A failed root README copy stops provisioning and cleans every allocation."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    prepare_marker = tmp_path / "prepare_called"
    (repo / "scripts" / "prepare_publish.py").write_text(
        "import os, pathlib\npathlib.Path(os.environ['PREPARE_MARKER']).write_text('called')\n",
        encoding="utf-8",
    )
    environment = _environment(tmp_path)
    environment["PREPARE_MARKER"] = str(prepare_marker)
    fake_bin = Path(environment["PATH"].split(os.pathsep)[0])
    failing_cp = fake_bin / "cp"
    failing_cp.write_text(
        '#!/usr/bin/env bash\nif [[ "${1:-}" == "-a" ]]; then exec /bin/cp "$@"; fi\n'
        'printf "partial" > "${2:-/dev/null}"\nexit 23\n',
        encoding="utf-8",
    )
    failing_cp.chmod(0o755)
    output = tmp_path / "output"
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -uo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'output="$(quickscale_provision_installed_venv "{repo}" "{output}")"\n'
        "status=$?\n"
        "printf 'STATUS=%s\\n' \"$status\"\n"
        "printf 'CAPTURED=%s\\n' \"$output\"\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", str(runner)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 0, result.stderr
    assert "STATUS=23" in result.stdout
    assert "CAPTURED=\n" in result.stdout
    assert "could not stage the root README for quickscale_core" in result.stderr
    assert not output.exists()
    assert list((tmp_path / "tmp").iterdir()) == []
    assert not prepare_marker.exists()
    poetry_log = Path(environment["FAKE_POETRY_LOG"]).read_text(encoding="utf-8")
    assert "build" not in poetry_log.split()


def test_staged_mismatch_backup_is_refused_before_a_build(tmp_path: Path) -> None:
    """An unresolved source mismatch stays evidence and never reaches Poetry."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    shutil.copyfile(SCRIPTS / "prepare_publish.py", repo / "scripts" / "prepare_publish.py")
    package = repo / "quickscale_core"
    original = '[project]\nname = "quickscale-core"\nversion = "0.90.0"\n'
    (package / "pyproject.toml.backup").write_text(original, encoding="utf-8")
    (package / "pyproject.toml").write_text(original + "# mismatch\n", encoding="utf-8")
    source_before = (
        (package / "pyproject.toml").read_bytes(),
        (package / "pyproject.toml.backup").read_bytes(),
    )
    environment = _environment(tmp_path)
    output = tmp_path / "output"
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -uo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'output="$(quickscale_provision_installed_venv "{repo}" "{output}")"\n'
        "status=$?\n"
        "printf 'STATUS=%s\\n' \"$status\"\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", str(runner)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    status = int(result.stdout.split("STATUS=")[1].splitlines()[0])
    assert status != 0, result.stderr
    assert "Refusing to overwrite outstanding backup" in result.stderr
    assert not output.exists()
    assert source_before == (
        (package / "pyproject.toml").read_bytes(),
        (package / "pyproject.toml.backup").read_bytes(),
    )
    poetry_log = Path(environment["FAKE_POETRY_LOG"]).read_text(encoding="utf-8")
    assert "build" not in poetry_log.split()


def test_staging_recovers_an_interrupted_readme_copy(tmp_path: Path) -> None:
    """A source copy interrupted mid-README recovers in the disposable stage."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    shutil.copyfile(SCRIPTS / "prepare_publish.py", repo / "scripts" / "prepare_publish.py")
    package = repo / "quickscale_core"
    marker = package / ".prepare_publish_readme_copy"
    marker.write_text("", encoding="utf-8")
    temporary = package / ".README.md.tmp"
    temporary.write_text("partial", encoding="utf-8")
    (package / "pyproject.toml").write_text(
        '[project]\nname = "quickscale-core"\nversion = "0.90.0"\n', encoding="utf-8"
    )
    source_before = (marker.read_bytes(), temporary.read_bytes())
    environment = _environment(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -euo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'_QS_IV_PYTHON_BIN="{sys.executable}"\n'
        f'_QS_IV_STAGE_DIR="{stage}"\n'
        f'_qs_iv_stage_package quickscale_core 0.90.0 "{repo}"\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", str(runner)],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 0, result.stderr
    staged = Path(result.stdout.strip())
    assert (staged / "README.md").is_file()
    assert source_before == (marker.read_bytes(), temporary.read_bytes())


def test_e2e_workflow_step_preserves_build_status_and_fails_restore_only(
    tmp_path: Path,
) -> None:
    """The real workflow run block keeps a build failure and fails a restore-only error."""
    workflow = yaml.safe_load(
        (SCRIPTS.parent / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["docker-build-test"]["steps"]
    run = next(step["run"] for step in steps if step.get("name") == "Build local QuickScale wheels")

    root = tmp_path / "root"
    package = root / "quickscale_core"
    package.mkdir(parents=True)
    (root / "VERSION").write_text(f"{VERSION}\n", encoding="utf-8")
    scripts = root / "scripts"
    scripts.mkdir()
    (scripts / "workspace_packages.py").write_text("print('quickscale_core')\n", encoding="utf-8")
    (scripts / "prepare_publish.py").write_text(
        "import os, pathlib, sys\n"
        "pathlib.Path(os.environ['PREPARE_MARKER']).write_text(sys.argv[1])\n"
        "if sys.argv[1] == 'restore':\n"
        "    sys.exit(int(os.environ.get('FAKE_RESTORE_STATUS', '1')))\n"
        "sys.exit(int(os.environ.get('FAKE_PREPARE_STATUS', '0')))\n",
        encoding="utf-8",
    )
    build = scripts / "build_core_wheel.sh"
    build.write_text(
        "#!/usr/bin/env bash\n"
        'mkdir -p "$4/dist"\n'
        'touch "$4/dist/quickscale_core-0.90.0.whl"\n'
        "printf 'built' > \"$BUILD_MARKER\"\n"
        'exit "${FAKE_BUILD_STATUS:-0}"\n',
        encoding="utf-8",
    )
    build.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    poetry = bin_dir / "poetry"
    poetry.write_text(
        '#!/usr/bin/env bash\nif [[ "${1:-}" == "run" ]]; then shift; exec "$@"; fi\nexit 0\n',
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    base_environment = os.environ.copy()
    base_environment["PATH"] = os.pathsep.join((str(bin_dir), base_environment.get("PATH", "")))
    base_environment["GITHUB_WORKSPACE"] = str(root)
    base_environment["PREPARE_MARKER"] = str(tmp_path / "prepare_called")
    base_environment["BUILD_MARKER"] = str(tmp_path / "build_called")
    base_environment["QS_E2E_WHEELHOUSE"] = str(tmp_path / "wheelhouse")

    runner = tmp_path / "step.sh"
    runner.write_text(run, encoding="utf-8")

    def execute(**overrides: str) -> subprocess.CompletedProcess[str]:
        environment = {**base_environment, **overrides}
        return subprocess.run(
            ["bash", str(runner)],
            cwd=root,
            env=environment,
            capture_output=True,
            text=True,
            timeout=180,
        )

    build_failure = execute(FAKE_BUILD_STATUS="37", FAKE_RESTORE_STATUS="1")
    assert build_failure.returncode == 37, build_failure.stderr
    assert "could not restore staged pyproject metadata" in build_failure.stderr
    assert (tmp_path / "prepare_called").read_text(encoding="utf-8") == "restore"

    (tmp_path / "build_called").unlink(missing_ok=True)
    prepare_failure = execute(
        FAKE_PREPARE_STATUS="41", FAKE_RESTORE_STATUS="0", FAKE_BUILD_STATUS="0"
    )
    assert prepare_failure.returncode == 41, prepare_failure.stderr
    assert (tmp_path / "prepare_called").read_text(encoding="utf-8") == "restore"
    assert not (tmp_path / "build_called").exists()

    restore_only = execute(FAKE_BUILD_STATUS="0", FAKE_RESTORE_STATUS="1")
    assert restore_only.returncode == 1, restore_only.stderr
    assert "could not restore staged pyproject metadata" in restore_only.stderr

    clean = execute(FAKE_BUILD_STATUS="0", FAKE_RESTORE_STATUS="0")
    assert clean.returncode == 0, clean.stderr
    assert (tmp_path / "wheelhouse" / "quickscale_core-0.90.0.whl").is_file()
