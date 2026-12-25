"""Tests for the repository-source interpreter guard."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from check_repo_source_interpreters import find_violations

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts" / "check_repo_source_interpreters.py"


def test_repository_has_no_bare_repo_source_executors() -> None:
    """All shell and script-test repository-source consumers use project Python."""
    assert find_violations(ROOT) == []


def test_guard_rejects_bare_shell_repo_source(tmp_path: Path) -> None:
    """A shell command invoking python3 on a .py source is rejected."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "bad.sh").write_text("python3 scripts/example.py\n", encoding="utf-8")
    (scripts / "test_empty.py").write_text("", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(GUARD), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "bare Python executes a repository .py file" in result.stdout


def test_guard_rejects_indirect_bare_shell_repo_source(tmp_path: Path) -> None:
    """The former version-tool fallback cannot hide behind shell variables."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "bad.sh").write_text(
        'PYTHON="${PYTHON:-python3}"\nREPO_SOURCE="scripts/example.py"\n"$PYTHON" "$REPO_SOURCE"\n',
        encoding="utf-8",
    )
    (scripts / "test_empty.py").write_text("", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(GUARD), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "bare Python variable executes a repository .py file" in result.stdout


def test_guard_rejects_bare_python_test_executor(tmp_path: Path) -> None:
    """A subprocess test executor using bare python for a source is rejected."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "test_bad.py").write_text(
        "import subprocess\nsubprocess.run(['python', 'scripts/example.py'])\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(GUARD), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "bare python may execute a repository Python source" in result.stdout


def test_guard_rejects_bare_python_test_executor_in_nested_package(tmp_path: Path) -> None:
    """A subprocess executor in a nested test package is rejected too."""
    package = tmp_path / "scripts" / "tests_module_conventions"
    package.mkdir(parents=True)
    (package / "test_bad.py").write_text(
        "import subprocess\nsubprocess.run(['python', 'scripts/example.py'])\n",
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(GUARD), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert "bare python may execute a repository Python source" in result.stdout


def test_guard_allows_stdlib_python_c_commands(tmp_path: Path) -> None:
    """A Python -c helper is not a repository-source execution."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "check.sh").write_text("python3 -c 'print(1)'\n", encoding="utf-8")
    (scripts / "test_empty.py").write_text("", encoding="utf-8")

    result = subprocess.run(
        [sys.executable, str(GUARD), "--root", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0


def test_project_python_relative_override_survives_directory_change() -> None:
    """A root-relative explicit interpreter resolves to a stable absolute path."""
    result = subprocess.run(
        [
            "bash",
            "-c",
            (
                "source scripts/_python_requirement.sh; "
                'CDPATH="$PWD"; export CDPATH; '
                'PYTHON=".venv/bin/python"; '
                'resolved="$(quickscale_project_python "$PWD")"; '
                'printf "%s\\n" "$resolved"; '
                'cd /; "$resolved" -c "print(\'directory-change-ok\')"'
            ),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    output_lines = result.stdout.splitlines()
    assert len(output_lines) == 2
    assert Path(output_lines[0]).is_absolute()
    assert output_lines[1] == "directory-change-ok"


def test_project_python_explicit_venv_path_preserves_environment(tmp_path: Path) -> None:
    """An explicit venv interpreter path keeps that venv's installed packages."""
    venv = tmp_path / "venv"
    subprocess.run(
        [sys.executable, "-m", "venv", "--without-pip", str(venv)],
        check=True,
        capture_output=True,
        text=True,
    )
    venv_python = venv / "bin" / "python"
    purelib = subprocess.run(
        [str(venv_python), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    (Path(purelib) / "qs_venv_marker.py").write_text("VALUE = 'ok'\n", encoding="utf-8")

    result = subprocess.run(
        [
            "bash",
            "-c",
            (
                "source scripts/_python_requirement.sh; "
                'PYTHON="$1"; '
                'resolved="$(quickscale_project_python "$2")"; '
                'printf "%s\\n" "$resolved"; '
                '"$resolved" -c "import qs_venv_marker; print(qs_venv_marker.VALUE)"'
            ),
            "bash",
            str(venv_python),
            str(ROOT),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "ok"


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


def test_lint_frontend_keeps_poetry_environment_for_both_launcher_forms(
    tmp_path: Path,
) -> None:
    """The real frontend script renders with the resolved venv interpreter."""
    fixture = tmp_path / "repo"
    scripts = fixture / "scripts"
    scripts.mkdir(parents=True)
    for name in ("lint_frontend.sh", "_python_requirement.sh", "render_j2_template.py"):
        shutil.copy2(ROOT / "scripts" / name, scripts / name)
    (fixture / "pyproject.toml").write_text(
        '[project]\nname = "fixture"\nrequires-python = ">=3.14,<3.15"\n',
        encoding="utf-8",
    )
    (fixture / ".venv").symlink_to(Path(sys.executable).parents[1], target_is_directory=True)
    (fixture / "quickscale_modules").symlink_to(
        ROOT / "quickscale_modules", target_is_directory=True
    )
    theme = (
        fixture
        / "quickscale_core"
        / "src"
        / "quickscale_core"
        / "generator"
        / "templates"
        / "themes"
        / "showcase_react"
    )
    theme.mkdir(parents=True)
    (theme / "package.json.j2").write_text(
        '{"name": "{{ project_name }}", "private": true}\n', encoding="utf-8"
    )
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _write_executable(bin_dir / "node", "#!/usr/bin/env bash\necho v24.0.0\n")
    _write_executable(
        bin_dir / "pnpm",
        "#!/usr/bin/env bash\n"
        'if [ "${1:-}" = "install" ]; then\n'
        "    mkdir -p node_modules/.bin node_modules/eslint node_modules/typescript\n"
        "    : > node_modules/.bin/eslint\n"
        "    : > node_modules/.bin/tsc\n"
        "    chmod +x node_modules/.bin/eslint node_modules/.bin/tsc\n"
        "    : > node_modules/eslint/package.json\n"
        "    : > node_modules/typescript/package.json\n"
        "fi\n"
        "exit 0\n",
    )
    base_env = {
        key: value for key, value in os.environ.items() if key not in {"PYTHON", "SELECTED_MODULES"}
    }
    base_env["PATH"] = f"{bin_dir}{os.pathsep}{base_env['PATH']}"
    resolved = sys.executable
    for launcher_python in (None, resolved):
        env = dict(base_env)
        if launcher_python is not None:
            env["PYTHON"] = launcher_python
        result = subprocess.run(
            ["bash", str(scripts / "lint_frontend.sh")],
            cwd=fixture,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stdout + result.stderr
        assert (
            fixture / ".quickscale" / "frontend_lint_cache" / "rendered" / "package.json"
        ).is_file()
