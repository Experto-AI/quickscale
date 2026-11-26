"""Focused tests for the installed-wheel stage's shared-preparation boundary."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

SCRIPTS = Path(__file__).resolve().parent
WRAPPER = SCRIPTS / "provision_installed_venv.sh"
VERSION = "0.90.0"
PREPARE_FAILURE = (
    "import sys\n"
    "if len(sys.argv) > 1 and sys.argv[1] == 'resolve':\n"
    "    sys.exit(0)\n"
    "sys.exit(37)\n"
)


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


def _copy_prepare_helper(scripts: Path) -> None:
    """Copy the shared preparation facade and its parsed-TOML sibling."""
    for name in ("prepare_publish.py", "_prepare_publish_toml.py"):
        shutil.copyfile(SCRIPTS / name, scripts / name)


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
    _copy_prepare_helper(repo / "scripts")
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
    _copy_prepare_helper(repo / "scripts")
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


def test_e2e_workflow_step_restores_real_staged_metadata(tmp_path: Path) -> None:
    """The real prepare helper stages metadata and the EXIT trap restores it."""
    workflow = yaml.safe_load(
        (SCRIPTS.parent / ".github" / "workflows" / "e2e.yml").read_text(encoding="utf-8")
    )
    steps = workflow["jobs"]["docker-build-test"]["steps"]
    run = next(step["run"] for step in steps if step.get("name") == "Build local QuickScale wheels")

    root = _write_repo(tmp_path / "root", failing_prepare=False)
    scripts = root / "scripts"
    _copy_prepare_helper(scripts)
    core = root / "quickscale_core"
    original = (
        '[project]\nname = "quickscale-core"\nversion = "0.90.0"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        '[tool.poetry]\nname = "quickscale-core"\nversion = "0.90.0"\n'
        'readme = "../README.md"\n\n'
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
        'quickscale-ui = {path = "../quickscale_ui"}\n'
    )
    (core / "pyproject.toml").write_text(original, encoding="utf-8")
    build = scripts / "build_core_wheel.sh"
    build.write_text(
        "#!/usr/bin/env bash\n"
        'mkdir -p "$4/dist"\n'
        'touch "$4/dist/quickscale_core-0.90.0.whl"\n'
        'cp "$4/pyproject.toml" "$STAGED_PYPROJECT"\n'
        'cp "$4/README.md" "$STAGED_README"\n'
        'printf "built" > "$BUILD_MARKER"\n'
        'if [[ "${FAKE_BUILD_CORRUPT:-0}" == "1" ]]; then\n'
        '  printf "\\n# local edit\\n" >> "$4/pyproject.toml"\n'
        "fi\n"
        'exit "${FAKE_BUILD_STATUS:-0}"\n',
        encoding="utf-8",
    )
    build.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python").symlink_to(sys.executable)
    poetry = bin_dir / "poetry"
    poetry.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "run" ]]; then shift; exec "$@"; fi\n'
        'if [[ "${1:-}" == "build" ]]; then\n'
        "  mkdir -p dist\n"
        '  touch "dist/$(basename "$PWD" | tr _ -)-0.90.0-py3-none-any.whl"\n'
        "fi\n"
        "exit 0\n",
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    base_environment = {**os.environ}
    base_environment["PATH"] = os.pathsep.join((str(bin_dir), base_environment.get("PATH", "")))
    base_environment["GITHUB_WORKSPACE"] = str(root)
    base_environment["STAGED_PYPROJECT"] = str(tmp_path / "staged-pyproject.toml")
    base_environment["STAGED_README"] = str(tmp_path / "staged-readme.md")
    base_environment["BUILD_MARKER"] = str(tmp_path / "build_called")
    base_environment["_QS_E2E_WHEELHOUSE"] = str(tmp_path / "wheelhouse")
    base_environment.pop("_QS_SMOKE_REGRESSION_CORE", None)

    runner = tmp_path / "step.sh"
    runner.write_text(run, encoding="utf-8")

    def execute(**overrides: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(runner)],
            cwd=root,
            env={**base_environment, **overrides},
            capture_output=True,
            text=True,
            timeout=180,
        )

    def prepare_directly() -> None:
        result = subprocess.run(
            [
                sys.executable,
                str(scripts / "prepare_publish.py"),
                "prepare",
                "--all",
                "--repo-root",
                str(root),
                "--version",
                VERSION,
            ],
            capture_output=True,
            text=True,
            timeout=180,
        )
        assert result.returncode == 0, result.stderr

    def assert_restored() -> None:
        assert (core / "pyproject.toml").read_text(encoding="utf-8") == original
        assert not (core / "pyproject.toml.backup").exists()
        assert not (core / "README.md").exists()
        assert not (core / ".prepare_publish_readme_copy").exists()

    build_failure = execute(FAKE_BUILD_STATUS="37")
    assert build_failure.returncode == 37, build_failure.stderr
    assert "could not restore staged pyproject metadata" not in build_failure.stderr
    staged_pyproject = (tmp_path / "staged-pyproject.toml").read_text(encoding="utf-8")
    assert 'quickscale-ui = "^0.90.0"' in staged_pyproject
    assert 'readme = "README.md"' in staged_pyproject
    assert (tmp_path / "staged-readme.md").read_text(encoding="utf-8") == (
        root / "README.md"
    ).read_text(encoding="utf-8")
    assert_restored()

    # A retry consumes the retained preparation state instead of refusing it.
    prepare_directly()
    assert (core / "pyproject.toml.backup").is_file()
    retry = execute()
    assert retry.returncode == 0, retry.stderr
    assert (tmp_path / "wheelhouse" / "quickscale_core-0.90.0.whl").is_file()
    assert_restored()

    # A build that corrupts the staged file keeps its edit and the backup: the
    # restore-only failure is reported instead of overwriting unexpected bytes.
    prepare_directly()
    restore_only = execute(FAKE_BUILD_CORRUPT="1")
    assert restore_only.returncode == 1, restore_only.stderr
    assert "could not restore staged pyproject metadata" in restore_only.stderr
    assert "# local edit" in (core / "pyproject.toml").read_text(encoding="utf-8")
    assert (core / "pyproject.toml.backup").is_file()

    # An unresolved preparation state stops the step before any build.
    (tmp_path / "build_called").unlink(missing_ok=True)
    (core / "pyproject.toml").write_text(original + "# mismatch\n", encoding="utf-8")
    mismatch = execute()
    assert mismatch.returncode == 1, mismatch.stderr
    assert "Refusing to overwrite outstanding backup" in mismatch.stderr
    assert not (tmp_path / "build_called").exists()
    assert (core / "pyproject.toml").read_text(encoding="utf-8") == original + "# mismatch\n"
    assert (core / "pyproject.toml.backup").read_text(encoding="utf-8") == original


def test_staged_symlinked_pyproject_is_made_stage_owned(tmp_path: Path) -> None:
    """Preparation writes a regular staged copy and leaves the link target alone."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    real = package / "pyproject.source.toml"
    content = (
        '[project]\nname = "quickscale-core"\nversion = "0.90.0"\n\n'
        '[tool.poetry]\nname = "quickscale-core"\nversion = "0.90.0"\n'
        'readme = "../README.md"\n\n'
        '[tool.poetry.dependencies]\nquickscale-ui = {path = "../quickscale_ui"}\n'
    )
    real.write_text(content, encoding="utf-8")
    link = package / "pyproject.toml"
    link.unlink()
    link.symlink_to(real)
    sentinel = package / "sentinel.txt"
    sentinel.write_text("original", encoding="utf-8")
    collision = package / ".pyproject.toml.stage"
    collision.symlink_to(sentinel)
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
    assert not (staged / "pyproject.toml").is_symlink()
    assert 'quickscale-ui = "^0.90.0"' in (staged / "pyproject.toml").read_text(encoding="utf-8")
    assert real.read_text(encoding="utf-8") == content
    assert link.is_symlink()
    assert sentinel.read_text(encoding="utf-8") == "original"
    assert collision.is_symlink()


def test_staged_linked_readme_marker_cannot_write_into_the_source(tmp_path: Path) -> None:
    """A linked recovery marker fails staging and leaves its referent untouched."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    sentinel = package / "sentinel.txt"
    sentinel.write_text("original", encoding="utf-8")
    marker = package / ".prepare_publish_readme_copy"
    marker.symlink_to(sentinel)
    environment = _environment(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    runner = tmp_path / "run.sh"
    runner.write_text(
        "set -uo pipefail\n"
        f'source "{SCRIPTS / "_python_requirement.sh"}"\n'
        f'source "{SCRIPTS / "_installed_wheel_venv.sh"}"\n'
        f'_QS_IV_PYTHON_BIN="{sys.executable}"\n'
        f'_QS_IV_STAGE_DIR="{stage}"\n'
        f'if _qs_iv_stage_package quickscale_core 0.90.0 "{repo}"; then\n'
        "  echo STAGE_OK >&2\n"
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

    assert result.returncode == 0, result.stderr
    assert "STAGE_OK" not in result.stderr
    assert "linked README marker" in result.stderr
    assert sentinel.read_text(encoding="utf-8") == "original"
    assert marker.is_symlink()


def test_global_install_restore_failure_keeps_the_previous_install(tmp_path: Path) -> None:
    """A metadata restore failure stops before activation and preserves the link."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    scripts = repo / "scripts"
    for name in (
        "install_global.sh",
        "_python_requirement.sh",
        "prepare_publish.py",
        "_prepare_publish_toml.py",
    ):
        shutil.copyfile(SCRIPTS / name, scripts / name)
    build = scripts / "build_core_wheel.sh"
    build.write_text(
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        'pkg_dir=""\n'
        "while [[ $# -gt 0 ]]; do\n"
        '  case "$1" in\n'
        '    --package-dir) pkg_dir="$2"; shift 2 ;;\n'
        "    --root|--python) shift 2 ;;\n"
        "    *) shift ;;\n"
        "  esac\n"
        "done\n"
        'mkdir -p "$pkg_dir/dist"\n'
        'touch "$pkg_dir/dist/quickscale_core-0.90.0.whl"\n'
        'printf "\\n# local edit\\n" >> "$pkg_dir/pyproject.toml"\n'
        "exit 0\n",
        encoding="utf-8",
    )
    build.chmod(0o755)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "python3.14").symlink_to(sys.executable)
    (bin_dir / "python3").symlink_to(sys.executable)
    fake_venv = tmp_path / "fake-venv"
    fake_venv.mkdir()
    poetry = bin_dir / "poetry"
    poetry.write_text(
        "#!/usr/bin/env bash\n"
        'case "${1:-}" in\n'
        '  env) if [[ "${2:-}" == "info" ]]; then echo "$FAKE_VENV"; fi; exit 0 ;;\n'
        "  build) mkdir -p dist; "
        'touch "dist/$(basename "$PWD" | tr _ -)-0.90.0-py3-none-any.whl"; exit 0 ;;\n'
        "esac\n"
        "exit 0\n",
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    home = tmp_path / "home"
    prior = home / "venvs" / "prior"
    prior.mkdir(parents=True)
    (home / "current").symlink_to(prior)
    bin_install = tmp_path / "bin-install"
    bin_install.mkdir()
    tmp_root = tmp_path / "tmp"
    tmp_root.mkdir()
    environment = os.environ.copy()
    environment["PATH"] = os.pathsep.join((str(bin_dir), environment.get("PATH", "")))
    environment["TMPDIR"] = str(tmp_root)
    environment["_QS_HOME"] = str(home)
    environment["_QS_BIN_DIR"] = str(bin_install)
    environment["FAKE_VENV"] = str(fake_venv)
    environment.pop("_QS_SMOKE_REGRESSION_CORE", None)

    result = subprocess.run(
        ["bash", str(scripts / "install_global.sh")],
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert "could not restore staged pyproject metadata" in result.stderr
    assert "QuickScale installed" not in result.stdout
    assert (home / "current").is_symlink()
    assert (home / "current").resolve() == prior.resolve()


def test_staged_helper_readme_copy_is_refreshed_from_the_root(tmp_path: Path) -> None:
    """A stale helper README copy is replaced by the current root bytes."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    old_bytes = b"old root\n"
    (repo / "README.md").write_bytes(old_bytes)
    (package / "README.md").write_bytes(old_bytes)
    old_inode = (package / "README.md").stat().st_ino
    (package / ".prepare_publish_readme_copy").write_text(
        f"pending:{old_inode}:{hashlib.sha256(old_bytes).hexdigest()}",
        encoding="utf-8",
    )
    (repo / "README.md").write_text("new root\n", encoding="utf-8")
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
    assert (staged / "README.md").read_text(encoding="utf-8") == "new root\n"
    assert (package / "README.md").read_bytes() == old_bytes
    assert (package / ".prepare_publish_readme_copy").is_file()


def test_staged_package_owned_readme_is_preserved(tmp_path: Path) -> None:
    """A package-owned README without a helper marker is not overwritten."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    (package / "README.md").write_text("package owned\n", encoding="utf-8")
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
    assert (staged / "README.md").read_text(encoding="utf-8") == "package owned\n"


def test_staged_byte_identical_replacement_is_not_republished(tmp_path: Path) -> None:
    """A replaced package README on a new inode stays package-owned."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    old_bytes = b"old root\n"
    (repo / "README.md").write_bytes(old_bytes)
    (package / "README.md").write_bytes(old_bytes)
    old_inode = (package / "README.md").stat().st_ino
    (package / ".prepare_publish_readme_copy").write_text(
        f"pending:{old_inode}:{hashlib.sha256(old_bytes).hexdigest()}",
        encoding="utf-8",
    )
    replacement = package / "replacement.md"
    replacement.write_bytes(old_bytes)
    (package / "README.md").unlink()
    replacement.replace(package / "README.md")
    (repo / "README.md").write_text("new root\n", encoding="utf-8")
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
    assert (staged / "README.md").read_bytes() == old_bytes
    assert (package / "README.md").read_bytes() == old_bytes


def test_staged_in_place_readme_edit_is_preserved(tmp_path: Path) -> None:
    """An in-place edit after a pending publication stays package-owned."""
    repo = _write_repo(tmp_path / "repo", failing_prepare=False)
    _copy_prepare_helper(repo / "scripts")
    package = repo / "quickscale_core"
    helper_bytes = b"helper copy\n"
    (repo / "README.md").write_text("new root\n", encoding="utf-8")
    (package / "README.md").write_bytes(helper_bytes)
    inode = (package / "README.md").stat().st_ino
    (package / ".prepare_publish_readme_copy").write_text(
        f"pending:{inode}:{hashlib.sha256(helper_bytes).hexdigest()}",
        encoding="utf-8",
    )
    (package / "README.md").write_text("maintainer edit\n", encoding="utf-8")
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
    assert (staged / "README.md").read_text(encoding="utf-8") == "maintainer edit\n"
    assert (package / "README.md").read_text(encoding="utf-8") == "maintainer edit\n"
