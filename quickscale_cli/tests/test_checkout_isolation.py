"""Controls for the CLI suite's checkout isolation."""

import subprocess
from pathlib import Path

import pytest

from _checkout_git_guard import protect_checkout

_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def _scratch_checkout(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a disposable source repository before the test guard starts."""
    path = tmp_path_factory.mktemp("protected-checkout")
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    return path


@pytest.fixture
def _checkout_git_paths(
    _checkout_git_paths: tuple[Path, ...], _scratch_checkout: Path
) -> tuple[Path, ...]:
    """Treat the scratch repository as one additional protected root."""
    return (*_checkout_git_paths, _scratch_checkout)


def test_cli_tests_start_in_temporary_directory() -> None:
    """The checkout is never the default project."""
    assert not Path.cwd().is_relative_to(_REPO_ROOT)
    assert not list(Path.cwd().iterdir())


@pytest.mark.checkout_cwd
def test_explicit_checkout_cwd_allows_git_reads() -> None:
    """A test can ask to run checkout queries from the source directory."""
    assert Path.cwd() == _REPO_ROOT
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True
    )
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()) == _REPO_ROOT


@pytest.mark.parametrize("target", ["cwd", "git-C", "git-dir"])
def test_git_write_is_refused_before_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    """A best-effort write never reaches Git, even when it asks not to check errors."""
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    protect_checkout(monkeypatch, (checkout,), "test_write_attempt")
    argv = ["git"]
    kwargs = {}
    if target == "cwd":
        kwargs["cwd"] = checkout
    elif target == "git-C":
        argv.extend(("-C", str(checkout)))
    else:
        argv.append(f"--git-dir={checkout / '.git'}")

    with pytest.raises(
        pytest.fail.Exception, match="test_write_attempt.*checkout Git write"
    ):
        subprocess.run(
            [*argv, "config", "example.guard", "unprotected"], check=False, **kwargs
        )
    result = subprocess.run(
        ["git", "-C", str(checkout), "config", "--get", "example.guard"],
        capture_output=True,
    )
    assert result.returncode == 1


def test_monkeypatch_undo_does_not_remove_cli_isolation(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, _scratch_checkout: Path
) -> None:
    """Tests can reset their own patches while the cwd and Git guard stay active."""
    isolated_cwd = Path.cwd()
    monkeypatch.chdir(tmp_path)
    monkeypatch.undo()

    assert Path.cwd() == isolated_cwd
    with pytest.raises(
        pytest.fail.Exception, match="test_monkeypatch_undo.*checkout Git write"
    ):
        subprocess.run(
            [
                "git",
                "-C",
                str(_scratch_checkout),
                "config",
                "example.guard",
                "unprotected",
            ],
            check=False,
        )
