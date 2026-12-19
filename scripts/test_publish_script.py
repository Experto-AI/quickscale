"""Tests for the manual release-candidate publication path."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import sys
import textwrap
import zipfile
from pathlib import Path

import release_candidate
from test_release_candidate import VERSION, _fixture

SCRIPTS_DIR = Path(__file__).resolve().parent


def _fake_poetry(bin_dir: Path) -> None:
    """Write a recording Poetry shim; real builds publish from fixtures."""
    bin_dir.mkdir()
    script = textwrap.dedent(
        """\
        #!/usr/bin/env python3
        import hashlib
        import os
        import shutil
        import sys
        from pathlib import Path

        args = sys.argv[1:]
        log = Path(os.environ["FAKE_POETRY_LOG"])

        def record(line: str) -> None:
            with log.open("a", encoding="utf-8") as handle:
                handle.write(line + "\\n")

        if args == ["--version"]:
            print("Poetry (version 2.4.1)")
            sys.exit(0)
        if args[:1] == ["config"]:
            if args[1:2] and args[1].startswith("repositories."):
                print("https://test.pypi.org/legacy/")
            sys.exit(0)
        if args[:2] == ["env", "info"]:
            selected = (
                os.environ.get("VIRTUAL_ENV")
                or os.environ.get("CONDA_PREFIX")
                or os.environ["FAKE_VENV"]
            )
            print(selected)
            sys.exit(0)
        if args[:2] == ["run", "python"]:
            os.execv(sys.executable, [sys.executable, *args[2:]])
        if args[:2] == ["run", "pytest"]:
            record("pytest " + " ".join(args[2:]))
            sys.exit(0)
        if args[:1] == ["build"]:
            package = Path.cwd().name
            seed = Path(os.environ["FAKE_SEED"])
            dist = Path.cwd() / "dist"
            dist.mkdir(exist_ok=True)
            for item in seed.iterdir():
                if item.name.startswith(package + "-"):
                    shutil.copy(item, dist / item.name)
            with Path(os.environ["FAKE_BUILD_LOG"]).open("a", encoding="utf-8") as handle:
                handle.write("build " + package + "\\n")
            sys.exit(0)
        if args[:1] == ["publish"]:
            dist_dir = ""
            for index, value in enumerate(args):
                if value == "--dist-dir":
                    dist_dir = args[index + 1]
            staged = sorted(Path(dist_dir).iterdir()) if dist_dir else []
            digests = ",".join(
                path.name + ":" + hashlib.sha256(path.read_bytes()).hexdigest()
                for path in staged
            )
            record(
                "publish "
                + " ".join(args)
                + " cwd="
                + Path.cwd().name
                + " files="
                + ",".join(path.name for path in staged)
                + " digests="
                + digests
            )
            marker = (
                Path(os.environ["FAKE_MUTATE_MARKER"])
                if os.environ.get("FAKE_MUTATE_MARKER")
                else None
            )
            if marker is not None and not marker.exists():
                repo = Path(os.environ["FAKE_REPO"])
                if os.environ.get("FAKE_MUTATE_SOURCE") == "1":
                    marker.write_text("mutated\\n", encoding="utf-8")
                    wheel = next((repo / "dist").glob("*quickscale_core*.whl"))
                    with wheel.open("ab") as handle:
                        handle.write(b"replacement")
                elif os.environ.get("FAKE_REPLACEMENT_DIR"):
                    marker.write_text("replaced\\n", encoding="utf-8")
                    replacement = Path(os.environ["FAKE_REPLACEMENT_DIR"])
                    shutil.rmtree(repo / "dist")
                    shutil.copytree(replacement / "dist", repo / "dist")
                    for name in ("release-candidate.json", "release-candidate.sha256"):
                        shutil.copy(replacement / name, repo / name)
            if os.environ.get("FAKE_PUBLISH_EXISTING") == "1":
                print("File already exists")
                sys.exit(1)
            if os.environ.get("FAKE_PUBLISH_SKIP_ZERO") == "1":
                print("Skipping file because it already exists")
                sys.exit(0)
            sys.exit(0)
        print("fake poetry: unsupported " + " ".join(args), file=sys.stderr)
        sys.exit(1)
        """
    )
    poetry = bin_dir / "poetry"
    poetry.write_text(script, encoding="utf-8")
    poetry.chmod(0o755)


def _fake_script(path: Path, body: str) -> None:
    path.write_text("#!/usr/bin/env bash\nset -euo pipefail\n" + body, encoding="utf-8")
    path.chmod(0o755)


def _publish_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Build a fixture repository with real helpers and fake publishers."""
    repo = _fixture(tmp_path)
    seed = tmp_path / "seed"
    seed.mkdir()
    for artifact in (repo / "dist").iterdir():
        shutil.copy(artifact, seed / artifact.name)
    shutil.rmtree(repo / "dist")

    scripts = repo / "scripts"
    for name in (
        "publish.sh",
        "prepare_publish.py",
        "_prepare_publish_toml.py",
        "release_candidate.py",
        "_release_metadata.py",
        "_release_candidate_sdist.py",
        "check_release_wheel_metadata.py",
        "workspace_packages.py",
    ):
        shutil.copy(SCRIPTS_DIR / name, scripts / name)

    _fake_script(
        scripts / "build_core_wheel.sh",
        textwrap.dedent(
            """\
            package_dir=""
            python_bin=""
            while [[ $# -gt 0 ]]; do
                case "$1" in
                    --package-dir) package_dir="$2"; shift 2 ;;
                    --python) python_bin="$2"; shift 2 ;;
                    --root|--materialize-only) shift ;;
                    *) shift ;;
                esac
            done
            if [[ -z "$python_bin" || ! -x "$python_bin" ]]; then
                echo "core builder requires --python" >&2
                exit 2
            fi
            mkdir -p "$package_dir/dist"
            cp "$FAKE_SEED"/quickscale_core-* "$package_dir/dist/"
            echo "build quickscale_core $python_bin" >> "$FAKE_BUILD_LOG"
            """
        ),
    )
    _fake_script(scripts / "version_tool.sh", "exit 0\n")
    _fake_script(
        scripts / "smoke_install.sh",
        textwrap.dedent(
            """\
            printf 'dist=%s manifest=%s python=%s\\n' \
                "${_QS_CANDIDATE_DIST_DIR:-}" "${_QS_CANDIDATE_MANIFEST:-}" "${PYTHON:-}" \
                >> "$FAKE_SMOKE_LOG"
            for artifact in "${_QS_CANDIDATE_DIST_DIR:-}"/*; do
                printf 'digest %s %s\\n' "$(sha256sum "$artifact" | awk '{print $1}')" \
                    "$(basename "$artifact")" >> "$FAKE_SMOKE_LOG"
            done
            exit "${FAKE_SMOKE_EXIT:-0}"
            """
        ),
    )
    (scripts / "check_release_published.py").write_text(
        textwrap.dedent(
            """\
            import json
            import os
            import sys
            from pathlib import Path

            log = os.environ.get('FAKE_PUBLISHED_CHECK_LOG')
            if log:
                with open(log, 'a', encoding='utf-8') as handle:
                    handle.write(' '.join(sys.argv[1:]) + '\\n')
            index_path = os.environ.get('FAKE_RELEASE_INDEX')
            manifest_at = sys.argv.index('--manifest') if '--manifest' in sys.argv else -1
            if index_path and manifest_at >= 0:
                index = json.loads(Path(index_path).read_text(encoding='utf-8'))
                manifest = json.loads(
                    Path(sys.argv[manifest_at + 1]).read_text(encoding='utf-8')
                )
                failed = False
                for entry in manifest['files']:
                    digest = index.get(entry['name'])
                    if digest is None:
                        print(f"MISSING {entry['name']} is not indexed")
                        failed = True
                    elif digest != entry['sha256']:
                        print(
                            f"MISMATCH {entry['name']}: index SHA-256 {digest} "
                            f"!= candidate {entry['sha256']}"
                        )
                        failed = True
                sys.exit(1 if failed else 0)
            sys.exit(int(os.environ.get('FAKE_PUBLISHED_CHECK_EXIT', '0')))
            """
        ),
        encoding="utf-8",
    )

    fake_bin = tmp_path / "fake-bin"
    _fake_poetry(fake_bin)
    home = tmp_path / "home"
    (home / ".config" / "pypoetry").mkdir(parents=True)
    (home / ".config" / "pypoetry" / "auth.toml").write_text(
        'pypi = "fake-pypi-token"\ntestpypi = "fake-testpypi-token"\n',
        encoding="utf-8",
    )
    fake_venv = tmp_path / "fake-venv"
    (fake_venv / "bin").mkdir(parents=True)
    (fake_venv / "bin" / "python").symlink_to(sys.executable)

    for name in (
        "FAKE_POETRY_LOG",
        "FAKE_BUILD_LOG",
        "FAKE_SMOKE_LOG",
        "FAKE_PUBLISHED_CHECK_LOG",
    ):
        path = tmp_path / f"{name.lower()}.log"
        path.write_text("", encoding="utf-8")
    env = dict(os.environ)
    env.update(
        {
            "PATH": f"{fake_bin}{os.pathsep}{env['PATH']}",
            "HOME": str(home),
            "TMPDIR": str(tmp_path),
            "PYTHON": sys.executable,
            "FAKE_POETRY_LOG": str(tmp_path / "fake_poetry_log.log"),
            "FAKE_BUILD_LOG": str(tmp_path / "fake_build_log.log"),
            "FAKE_SMOKE_LOG": str(tmp_path / "fake_smoke_log.log"),
            "FAKE_PUBLISHED_CHECK_LOG": str(tmp_path / "fake_published_check_log.log"),
            "FAKE_SEED": str(seed),
            "FAKE_VENV": str(fake_venv),
        }
    )
    env.pop("VIRTUAL_ENV", None)
    env.pop("CONDA_PREFIX", None)
    env.pop("CONDA_DEFAULT_ENV", None)
    return repo, env


def _run(
    repo: Path,
    env: dict[str, str],
    *arguments: str,
    stdin: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(repo / "scripts" / "publish.sh"), *arguments],
        cwd=repo,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _lines(path: Path) -> list[str]:
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line]


def _published(tmp_path: Path) -> list[str]:
    return [
        line for line in _lines(tmp_path / "fake_poetry_log.log") if line.startswith("publish ")
    ]


def _smoke_lines(tmp_path: Path) -> list[str]:
    return [line for line in _lines(tmp_path / "fake_smoke_log.log") if line.startswith("dist=")]


def _publish_digests(line: str) -> str:
    return line.split(" digests=", 1)[1]


def _smoke_digests(tmp_path: Path) -> set[tuple[str, str]]:
    return {
        tuple(line.split(" ", 2)[1:])
        for line in _lines(tmp_path / "fake_smoke_log.log")
        if line.startswith("digest ")
    }


def _published_checks(tmp_path: Path) -> list[str]:
    return _lines(tmp_path / "fake_published_check_log.log")


def _manifest(repo: Path) -> Path:
    return repo / "release-candidate.json"


def _supply(repo: Path, tmp_path: Path) -> tuple[Path, Path]:
    """Return a written candidate manifest and its dist directory."""
    supplied = tmp_path / "supplied"
    dist = supplied / "dist"
    dist.mkdir(parents=True)
    for artifact in (tmp_path / "seed").iterdir():
        shutil.copy(artifact, dist / artifact.name)
    manifest = supplied / "release-candidate.json"
    violations = release_candidate.write_manifest(repo, dist, manifest)
    assert violations == []
    return manifest, dist


def _alternate_candidate(repo: Path, tmp_path: Path) -> Path:
    """Write a second valid same-version candidate with different wheel bytes."""
    alternate = tmp_path / "alternate"
    dist = alternate / "dist"
    dist.mkdir(parents=True)
    for artifact in (tmp_path / "seed").iterdir():
        shutil.copy(artifact, dist / artifact.name)
    wheel = next(dist.glob("*quickscale_core*.whl"))
    with zipfile.ZipFile(wheel, "a") as archive:
        archive.writestr("alternate.txt", b"alternate\n")
    manifest = alternate / "release-candidate.json"
    violations = release_candidate.write_manifest(repo, dist, manifest)
    assert violations == []
    return alternate


def _release_index(
    tmp_path: Path,
    manifest: Path,
    *,
    drop: str | None = None,
    change: str | None = None,
) -> Path:
    """Write a fake index state (filename -> SHA-256) seeded from a manifest."""
    index = {
        entry["name"]: entry["sha256"]
        for entry in json.loads(manifest.read_text(encoding="utf-8"))["files"]
    }
    if drop is not None:
        index.pop(drop)
    if change is not None:
        index[change] = "0" * 64
    path = tmp_path / "fake-release-index.json"
    path.write_text(json.dumps(index), encoding="utf-8")
    return path


def test_build_writes_one_fresh_verified_candidate(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)

    result = _run(repo, env, "build")

    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(path.name for path in (repo / "dist").iterdir()) == [
        f"quickscale_cli-{VERSION}-py3-none-any.whl",
        f"quickscale_cli-{VERSION}.tar.gz",
        f"quickscale_core-{VERSION}-py3-none-any.whl",
        f"quickscale_core-{VERSION}.tar.gz",
    ]
    manifest = json.loads(_manifest(repo).read_text(encoding="utf-8"))
    assert manifest["version"] == VERSION
    assert _manifest(repo).with_name(release_candidate.SUMS_NAME).is_file()
    assert _published(tmp_path) == []
    assert _lines(tmp_path / "fake_smoke_log.log") == []


def test_prod_rebuilds_instead_of_reusing_stale_package_dists(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    for package in ("quickscale_core", "quickscale_cli"):
        stale = repo / package / "dist"
        stale.mkdir(exist_ok=True)
        (stale / "stale-0.0.1.tar.gz").write_text("old\n", encoding="utf-8")

    result = _run(repo, env, "prod", stdin="yes\n")

    assert result.returncode == 0, result.stdout + result.stderr
    builds = _lines(tmp_path / "fake_build_log.log")
    assert len(builds) == 2
    assert builds[0].startswith("build quickscale_core ")
    assert builds[1] == "build quickscale_cli"
    published = _published(tmp_path)
    assert len(published) == 2
    assert all("--dist-dir" in line and "--skip-existing" in line for line in published)
    assert all("stale" not in line and f"{VERSION}" in line for line in published)
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    assert f"dist={tmp_path}/quickscale-candidate-" in smoke[0]
    assert f"manifest={tmp_path}/quickscale-candidate-" in smoke[0]


def test_prod_with_a_supplied_manifest_skips_the_build(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lines(tmp_path / "fake_build_log.log") == []
    assert _published(tmp_path)
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    assert f"dist={tmp_path}/quickscale-candidate-" in smoke[0]
    expected = {
        (entry["sha256"], entry["name"])
        for entry in json.loads(manifest.read_text(encoding="utf-8"))["files"]
    }
    assert _smoke_digests(tmp_path) == expected


def test_verify_command_reports_version_presence_only(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)

    result = _run(repo, env, "verify")

    assert result.returncode == 0, result.stdout + result.stderr
    assert "All pinned QuickScale distributions are published" in result.stdout
    assert "candidate files" not in result.stdout
    checks = _published_checks(tmp_path)
    assert len(checks) == 1
    tokens = shlex.split(checks[0])
    assert "--manifest" not in tokens
    assert "--retries" in tokens


def test_smoke_failure_blocks_publication(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env["FAKE_SMOKE_EXIT"] = "1"

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 1
    assert "refusing to publish" in result.stdout.lower()
    assert _published(tmp_path) == []


def test_a_supplied_candidate_mutated_before_publication_is_refused(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    wheel = next(dist.glob("*quickscale_core*.whl"))
    with wheel.open("ab") as handle:
        handle.write(b"mutated")

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 1
    assert "SHA-256" in result.stdout
    assert _lines(tmp_path / "fake_smoke_log.log") == []
    assert _published(tmp_path) == []


def test_test_publishes_only_to_testpypi(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)

    result = _run(repo, env, "test")

    assert result.returncode == 0, result.stdout + result.stderr
    published = _published(tmp_path)
    assert len(published) == 2
    assert all("--repository testpypi" in line for line in published)
    assert "Candidate files are present on TestPyPI with matching SHA-256 digests" in result.stdout
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    checks = _published_checks(tmp_path)
    assert len(checks) == 1
    tokens = shlex.split(checks[0])
    assert tokens[tokens.index("--index-url") + 1] == "https://test.pypi.org/pypi"
    assert (
        tokens[tokens.index("--manifest") + 1]
        == (smoke[0].split("manifest=", 1)[1].split(" ", 1)[0])
    )
    assert tokens[tokens.index("--retries") + 1] == "5"
    assert tokens[tokens.index("--retry-delay") + 1] == "30"


def test_full_uses_one_candidate_for_both_indexes(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)

    result = _run(repo, env, "full", stdin="\nyes\n")

    assert result.returncode == 0, result.stdout + result.stderr
    builds = _lines(tmp_path / "fake_build_log.log")
    assert len(builds) == 2
    assert builds[0].startswith("build quickscale_core ")
    assert builds[1] == "build quickscale_cli"
    assert len(_smoke_lines(tmp_path)) == 1
    published = _published(tmp_path)
    assert len(published) == 4
    assert all("--repository testpypi" in line for line in published[:2])
    assert all("--repository" not in line for line in published[2:])
    assert (
        "files="
        + ",".join(
            sorted(
                [
                    f"quickscale_core-{VERSION}-py3-none-any.whl",
                    f"quickscale_core-{VERSION}.tar.gz",
                ]
            )
        )
        in published[0]
    )
    assert (
        "files="
        + ",".join(
            sorted(
                [
                    f"quickscale_cli-{VERSION}-py3-none-any.whl",
                    f"quickscale_cli-{VERSION}.tar.gz",
                ]
            )
        )
        in published[1]
    )

    core_digests = {
        tuple(item.split(":", 1)[::-1]) for item in _publish_digests(published[0]).split(",")
    }
    cli_digests = {
        tuple(item.split(":", 1)[::-1]) for item in _publish_digests(published[1]).split(",")
    }
    assert _publish_digests(published[0]) == _publish_digests(published[2])
    assert _publish_digests(published[1]) == _publish_digests(published[3])
    assert core_digests | cli_digests == _smoke_digests(tmp_path)
    checks = _published_checks(tmp_path)
    assert len(checks) == 2
    testpypi_tokens = shlex.split(checks[0])
    pypi_tokens = shlex.split(checks[1])
    assert testpypi_tokens[testpypi_tokens.index("--index-url") + 1] == (
        "https://test.pypi.org/pypi"
    )
    assert "--index-url" not in pypi_tokens
    pinned = _smoke_lines(tmp_path)[0].split("manifest=", 1)[1].split(" ", 1)[0]
    assert testpypi_tokens[testpypi_tokens.index("--manifest") + 1] == pinned
    assert pypi_tokens[pypi_tokens.index("--manifest") + 1] == pinned


def test_prod_verification_reconciles_the_published_candidate(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    pinned_manifest = smoke[0].split("manifest=", 1)[1].split(" ", 1)[0]
    checks = _published_checks(tmp_path)
    assert len(checks) == 1
    tokens = shlex.split(checks[0])
    assert "--manifest" in tokens
    assert tokens[tokens.index("--manifest") + 1] == pinned_manifest
    assert "--retries" in tokens
    assert tokens[tokens.index("--retries") + 1] == "5"


def test_failed_published_verification_fails_the_manual_run(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env["FAKE_PUBLISHED_CHECK_EXIT"] = "1"

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 1
    assert "Published-release verification failed" in result.stdout
    assert "Candidate files are present on PyPI" not in result.stdout
    assert _published(tmp_path)


def test_test_rejects_changed_same_name_testpypi_bytes(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    changed = json.loads(manifest.read_text(encoding="utf-8"))["files"][0]["name"]
    env["FAKE_RELEASE_INDEX"] = str(_release_index(tmp_path, manifest, change=changed))

    result = _run(
        repo,
        env,
        "test",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"MISMATCH {changed}" in result.stdout
    assert "Published-release verification failed against TestPyPI" in result.stdout
    assert "Candidate files are present on TestPyPI with matching" not in result.stdout
    published = _published(tmp_path)
    assert len(published) == 2
    assert all("--repository testpypi" in line for line in published)
    assert len(_published_checks(tmp_path)) == 1


def test_test_rejects_a_candidate_file_absent_from_the_testpypi_index(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    missing = json.loads(manifest.read_text(encoding="utf-8"))["files"][0]["name"]
    env["FAKE_RELEASE_INDEX"] = str(_release_index(tmp_path, manifest, drop=missing))

    result = _run(
        repo,
        env,
        "test",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert f"MISSING {missing} is not indexed" in result.stdout
    assert "Candidate files are present on TestPyPI with matching" not in result.stdout
    assert len(_published(tmp_path)) == 2
    assert len(_published_checks(tmp_path)) == 1


def test_test_accepts_an_identical_skipped_retry_when_index_digests_match(
    tmp_path: Path,
) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env["FAKE_RELEASE_INDEX"] = str(_release_index(tmp_path, manifest))
    env["FAKE_PUBLISH_SKIP_ZERO"] = "1"

    result = _run(
        repo,
        env,
        "test",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "already-present files" in result.stdout
    assert "Candidate files are present on TestPyPI with matching SHA-256 digests" in result.stdout
    assert len(_published_checks(tmp_path)) == 1


def test_full_stops_before_the_production_prompt_when_testpypi_bytes_differ(
    tmp_path: Path,
) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    changed = json.loads(manifest.read_text(encoding="utf-8"))["files"][0]["name"]
    env["FAKE_RELEASE_INDEX"] = str(_release_index(tmp_path, manifest, change=changed))

    result = _run(
        repo,
        env,
        "full",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="\nyes\n",
    )

    assert result.returncode == 1, result.stdout + result.stderr
    assert "You are about to publish to production PyPI" not in result.stdout
    published = _published(tmp_path)
    assert len(published) == 2
    assert all("--repository testpypi" in line for line in published)
    checks = _published_checks(tmp_path)
    assert len(checks) == 1
    assert "--index-url" in shlex.split(checks[0])


def test_full_keeps_the_smoked_snapshot_when_the_source_changes(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    env.update(
        {
            "FAKE_MUTATE_SOURCE": "1",
            "FAKE_REPO": str(repo),
            "FAKE_MUTATE_MARKER": str(tmp_path / "source-mutated"),
        }
    )

    result = _run(repo, env, "full", stdin="\nyes\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "source-mutated").is_file()
    core_wheel = next((repo / "dist").glob("*quickscale_core*.whl"))
    assert b"replacement" in core_wheel.read_bytes()
    published = _published(tmp_path)
    assert len(published) == 4
    assert _publish_digests(published[0]) == _publish_digests(published[2])
    assert _publish_digests(published[1]) == _publish_digests(published[3])


def test_full_keeps_the_snapshot_when_a_valid_workspace_candidate_replaces_it(
    tmp_path: Path,
) -> None:
    repo, env = _publish_repo(tmp_path)
    alternate = _alternate_candidate(repo, tmp_path)
    env.update(
        {
            "FAKE_REPLACEMENT_DIR": str(alternate),
            "FAKE_REPO": str(repo),
            "FAKE_MUTATE_MARKER": str(tmp_path / "candidate-replaced"),
        }
    )

    result = _run(repo, env, "full", stdin="\nyes\n")

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / "candidate-replaced").is_file()
    assert (repo / "release-candidate.json").read_bytes() == (
        alternate / "release-candidate.json"
    ).read_bytes()
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    checks = _published_checks(tmp_path)
    assert len(checks) == 2
    pinned = smoke[0].split("manifest=", 1)[1].split(" ", 1)[0]
    testpypi_tokens = shlex.split(checks[0])
    pypi_tokens = shlex.split(checks[1])
    assert testpypi_tokens[testpypi_tokens.index("--index-url") + 1] == (
        "https://test.pypi.org/pypi"
    )
    assert "--index-url" not in pypi_tokens
    assert testpypi_tokens[testpypi_tokens.index("--manifest") + 1] == pinned
    assert pypi_tokens[pypi_tokens.index("--manifest") + 1] == pinned
    published = _published(tmp_path)
    assert len(published) == 4
    assert _publish_digests(published[0]) == _publish_digests(published[2])
    assert _publish_digests(published[1]) == _publish_digests(published[3])
    alternate_digests = {
        (entry["sha256"], entry["name"])
        for entry in json.loads((alternate / "release-candidate.json").read_text(encoding="utf-8"))[
            "files"
        ]
        if "quickscale_core" in entry["name"]
    }
    published_digests = {
        tuple(item.split(":", 1)[::-1]) for item in _publish_digests(published[0]).split(",")
    }
    assert published_digests != alternate_digests


def test_supplied_candidate_requires_its_checksum_companion(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    manifest.with_name(release_candidate.SUMS_NAME).unlink()

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 1
    assert "checksum companion" in result.stdout
    assert _published(tmp_path) == []


def test_candidate_arguments_must_be_absolute_and_complete(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)

    missing_dist = _run(repo, env, "prod", "--manifest", str(_manifest(repo)))
    assert missing_dist.returncode == 2
    assert "Pass both" in missing_dist.stdout

    relative = _run(
        repo,
        env,
        "prod",
        "--manifest",
        "release-candidate.json",
        "--dist-dir",
        "dist",
    )
    assert relative.returncode == 2
    assert "absolute" in relative.stdout
    assert _published(tmp_path) == []


def test_failed_stage_stops_before_upload_and_later_distributions(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        PACKAGES=(quickscale_core quickscale_cli)
        DISTRIBUTIONS=(quickscale-core quickscale-cli)
        CANDIDATE_DIST_DIR="/nonexistent/dist"
        CANDIDATE_MANIFEST="/nonexistent/release-candidate.json"
        ensure_release_roster() {{ :; }}
        verify_candidate_manifest() {{ :; }}
        run_release_candidate() {{ return 1; }}
        publish_package() {{ echo "PUBLISHED $1"; return 0; }}
        trap 'echo STATUS=$?' EXIT
        publish_candidate pypi
        echo SHOULD_NOT_REACH
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert "PUBLISHED" not in result.stdout
    assert "SHOULD_NOT_REACH" not in result.stdout
    assert "STATUS=1" in result.stdout


def test_candidate_python_fails_closed_without_smoke_dependencies(tmp_path: Path) -> None:
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    poetry = fake_bin / "poetry"
    poetry.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "env" ]]; then echo "$FAKE_VENV"; exit 0; fi\n'
        "exit 1\n",
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    for name in ("python3", "python3.14", "python3.15"):
        python = fake_bin / name
        python.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        python.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env["FAKE_VENV"] = str(tmp_path / "missing-venv")
    env.pop("PYTHON", None)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{tmp_path}"
        if candidate_python; then echo OK; else echo FAIL; fi
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert "FAIL" in result.stdout
    assert "importing packaging, poetry-core, markdown-it-py and mdit-py-plugins" in result.stderr
    assert (
        "Set PYTHON=<executable>, or install packaging, poetry-core, markdown-it-py, "
        "mdit-py-plugins and readme-renderer[md]"
    ) in result.stderr


def test_poetry_python_reads_the_launcher_interpreter(tmp_path: Path) -> None:
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    poetry = fake_bin / "poetry"
    poetry.write_text(f"#!{sys.executable}\nprint('launcher')\n", encoding="utf-8")
    poetry.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        poetry_python
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == sys.executable


def test_candidate_python_selects_a_project_interpreter_that_meets_the_spec(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "scripts").mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=3.14,<3.15"\n', encoding="utf-8"
    )
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    (fake_bin / "poetry").write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "env" ]]; then echo "$FAKE_VENV"; exit 0; fi\n'
        "exit 1\n",
        encoding="utf-8",
    )
    (fake_bin / "poetry").chmod(0o755)
    python = repo / "venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    python.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env["FAKE_VENV"] = str(repo / "venv")
    env.pop("PYTHON", None)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        candidate_python
        printf '%s\\n' "$CANDIDATE_PYTHON"
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(python)


def test_interpreter_meets_requires_python_checks_the_project_range(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "scripts").mkdir()
    pyproject = repo / "pyproject.toml"
    major, minor = sys.version_info[:2]
    env = dict(os.environ)
    env["PYTHON_BIN"] = sys.executable
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        if interpreter_meets_requires_python "$PYTHON_BIN"; then echo ACCEPTED; fi
        printf '%s\\n' '[project]' \
            'requires-python = ">={major}.{minor + 1},<{major}.{minor + 2}"' \
            > "{pyproject}"
        if interpreter_meets_requires_python "$PYTHON_BIN"; then echo REJECTED; fi
        """
    )
    pyproject.write_text(
        f'[project]\nrequires-python = ">={major}.{minor},<{major}.{minor + 1}"\n',
        encoding="utf-8",
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["ACCEPTED"]


def test_build_prints_shell_quoted_candidate_paths(tmp_path: Path) -> None:
    manifest = "/tmp/QuickScale Release/release-candidate.json"
    dist = "/tmp/QuickScale Release/dist"
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        CANDIDATE_MANIFEST="{manifest}"
        CANDIDATE_DIST_DIR="{dist}"
        print_candidate_publish_commands
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    tokens = shlex.split(result.stdout.splitlines()[0])
    assert tokens == [
        "./scripts/publish.sh",
        "test",
        "--manifest",
        manifest,
        "--dist-dir",
        dist,
    ]


def test_read_only_supplied_dist_is_cleaned_up_after_publish(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    dist.chmod(0o555)
    try:
        result = _run(
            repo,
            env,
            "prod",
            "--manifest",
            str(manifest),
            "--dist-dir",
            str(dist),
            stdin="yes\n",
        )
    finally:
        dist.chmod(0o755)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not list(tmp_path.glob("quickscale-candidate-*"))


def test_candidate_python_provisions_a_temporary_smoke_interpreter(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "scripts").mkdir()
    (repo / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=3.14,<3.15"\n', encoding="utf-8"
    )
    project_python = tmp_path / "Release Work" / "off-path" / "bin" / "python"
    project_python.parent.mkdir(parents=True)
    marker = tmp_path / "installed"
    project_python.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-" ]]; then exit 0; fi\n'
        'if [[ "${1:-}" == "-m" && "${2:-}" == "venv" ]]; then\n'
        '    mkdir -p "$3/bin"\n'
        "    cat > \"$3/bin/python\" <<'EOS'\n"
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-m" && "${2:-}" == "pip" ]]; then\n'
        '    touch "$FAKE_INSTALL_MARKER"; exit 0\n'
        "fi\n"
        'if [[ -f "$FAKE_INSTALL_MARKER" ]]; then exit 0; fi\n'
        "exit 1\n"
        "EOS\n"
        '    chmod +x "$3/bin/python"\n'
        "    exit 0\n"
        "fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    project_python.chmod(0o755)
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    (fake_bin / "poetry").write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "env" ]]; then echo "$FAKE_VENV"; exit 0; fi\n'
        "exit 1\n",
        encoding="utf-8",
    )
    (fake_bin / "poetry").chmod(0o755)
    for name in ("python3", "python3.14", "python3.15"):
        (fake_bin / name).write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
        (fake_bin / name).chmod(0o755)
    workdir = tmp_path / "Release Work"
    workdir.mkdir(exist_ok=True)
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env["FAKE_VENV"] = str(tmp_path / "Release Work" / "off-path")
    env["FAKE_INSTALL_MARKER"] = str(marker)
    env["TMPDIR"] = str(workdir)
    env.pop("PYTHON", None)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        if candidate_python; then
            printf 'PY=%s\\n' "$CANDIDATE_PYTHON"
            printf 'VENV=%s\\n' "$SMOKE_PYTHON_VENV"
        else
            echo FAILED
        fi
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    output = dict(line.split("=", 1) for line in result.stdout.splitlines())
    assert marker.is_file()
    assert output["PY"] == f"{output['VENV']}/bin/python"
    assert " " not in output["VENV"]
    assert not Path(output["VENV"]).exists()


def test_release_roster_does_not_require_python3_on_path(tmp_path: Path) -> None:
    repo = _fixture(tmp_path)
    scripts = repo / "scripts"
    shutil.copy(SCRIPTS_DIR / "workspace_packages.py", scripts / "workspace_packages.py")
    fake_bin = tmp_path / "fake-bin"
    fake_bin.mkdir()
    poetry = fake_bin / "poetry"
    poetry.write_text(
        f"#!{sys.executable}\n"
        "import os\n"
        "import sys\n"
        "args = sys.argv[1:]\n"
        'if args[:2] == ["run", "python"]:\n'
        "    os.execv(sys.executable, [sys.executable, *args[2:]])\n"
        'if args == ["--version"]:\n'
        '    print("Poetry (version 2.4.1)")\n'
        "    sys.exit(0)\n"
        "sys.exit(1)\n",
        encoding="utf-8",
    )
    poetry.chmod(0o755)
    python3 = fake_bin / "python3"
    python3.write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    python3.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    env.pop("PYTHON", None)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        load_release_roster
        printf 'PACKAGES=%s\\n' "${{PACKAGES[*]}}"
        printf 'DISTRIBUTIONS=%s\\n' "${{DISTRIBUTIONS[*]}}"
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "quickscale_core quickscale_cli" in result.stdout
    assert "quickscale-core quickscale-cli" in result.stdout


def test_provisioning_does_not_call_venv_when_allocation_fails(tmp_path: Path) -> None:
    marker = tmp_path / "base-invoked"
    base = tmp_path / "base-python"
    base.write_text(f"#!/usr/bin/env bash\\ntouch '{marker}'\\nexit 0\\n", encoding="utf-8")
    base.chmod(0o755)
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{tmp_path}"
        mktemp() {{ return 1; }}
        interpreter_meets_requires_python() {{ return 0; }}
        interpreter_has_smoke_deps() {{ return 0; }}
        if provision_smoke_python "{base}"; then echo OK; else echo FAILED; fi
        """
    )

    result = subprocess.run(
        ["bash", "-c", shell_code],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert result.returncode == 0, result.stderr
    assert "FAILED" in result.stdout
    assert not marker.exists()


def test_already_present_files_are_distinguished_from_uploads(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env["FAKE_PUBLISH_EXISTING"] = "1"

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "version already exists" in result.stdout
    assert "Candidate files are present on PyPI with matching SHA-256" in result.stdout


def test_default_publication_route_provisions_without_python3_on_path(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env.pop("PYTHON", None)
    env["FAKE_REAL_PYTHON"] = sys.executable
    env["FAKE_INSTALL_MARKER"] = str(tmp_path / "smoke-installed")
    fake_bin = tmp_path / "fake-bin"
    fake_poetry = textwrap.dedent(
        """\
        #!/usr/bin/env bash
        set -euo pipefail
        if [[ "${1:-}" == "--version" ]]; then
            echo "Poetry (version 2.4.1)"; exit 0
        fi
        if [[ "${1:-}" == "env" ]]; then
            echo "$FAKE_VENV"; exit 0
        fi
        if [[ "${1:-}" == "config" ]]; then
            echo "https://test.pypi.org/legacy/"; exit 0
        fi
        if [[ "${1:-}" == "run" && "${2:-}" == "python" ]]; then
            shift 2; exec "$FAKE_REAL_PYTHON" "$@"
        fi
        if [[ "${1:-}" == "run" && "${2:-}" == "pytest" ]]; then
            exit 0
        fi
        if [[ "${1:-}" == "build" ]]; then
            package="$(basename "$PWD")"
            mkdir -p "$PWD/dist"
            cp "$FAKE_SEED"/"$package"-* "$PWD/dist"/
            exit 0
        fi
        if [[ "${1:-}" == "publish" ]]; then
            printf 'publish %s\\n' "$*" >> "$FAKE_POETRY_LOG"; exit 0
        fi
        exit 1
        """
    )
    (fake_bin / "poetry").write_text(fake_poetry, encoding="utf-8")
    (fake_bin / "poetry").chmod(0o755)
    (fake_bin / "python3").write_text("#!/usr/bin/env bash\nexit 1\n", encoding="utf-8")
    (fake_bin / "python3").chmod(0o755)
    project_python = tmp_path / "fake-venv" / "bin" / "python"
    project_python.unlink()
    project_python.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-" ]]; then exit 0; fi\n'
        'if [[ "${1:-}" == "-m" && "${2:-}" == "venv" ]]; then\n'
        '    mkdir -p "$3/bin"\n'
        "    cat > \"$3/bin/python\" <<'EOS'\n"
        "#!/usr/bin/env bash\n"
        'if [[ "${1:-}" == "-m" && "${2:-}" == "pip" ]]; then\n'
        '    touch "$FAKE_INSTALL_MARKER"; exit 0\n'
        "fi\n"
        'if [[ -f "$FAKE_INSTALL_MARKER" ]]; then exit 0; fi\n'
        "exit 1\n"
        "EOS\n"
        '    chmod +x "$3/bin/python"\n'
        "    exit 0\n"
        "fi\n"
        "exit 1\n",
        encoding="utf-8",
    )
    project_python.chmod(0o755)

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    smoke = _smoke_lines(tmp_path)
    assert len(smoke) == 1
    assert f"{tmp_path}/quickscale-smoke-python-" in smoke[0]
    assert (tmp_path / "smoke-installed").is_file()
    assert not list(tmp_path.glob("quickscale-smoke-python-*"))
    assert _published(tmp_path)

    (tmp_path / "smoke-installed").unlink()
    fresh = _run(repo, env, "prod", stdin="yes\n")

    assert fresh.returncode == 0, fresh.stdout + fresh.stderr
    assert "Building one fresh release candidate" in fresh.stdout
    assert any(
        line.startswith("build quickscale_core ") and line.endswith(str(project_python))
        for line in _lines(tmp_path / "fake_build_log.log")
    )
    assert "quickscale-smoke-python-" in _smoke_lines(tmp_path)[-1]
    assert (tmp_path / "smoke-installed").is_file()
    assert not list(tmp_path.glob("quickscale-smoke-python-*"))


def test_zero_exit_skip_is_reported_as_already_present(tmp_path: Path) -> None:
    repo, env = _publish_repo(tmp_path)
    manifest, dist = _supply(repo, tmp_path)
    env["FAKE_PUBLISH_SKIP_ZERO"] = "1"

    result = _run(
        repo,
        env,
        "prod",
        "--manifest",
        str(manifest),
        "--dist-dir",
        str(dist),
        stdin="yes\n",
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "already-present files" in result.stdout
    assert "Published quickscale_core to pypi" not in result.stdout


def _member_test_repo(tmp_path: Path) -> tuple[Path, dict[str, str], Path]:
    """Extend the publish fixture so run_tests traces Core, UI and CLI suites."""
    repo, env = _publish_repo(tmp_path)
    roots = []
    for name, distribution, order, section in (
        ("quickscale_core", "quickscale-core", 10, "core"),
        ("quickscale_ui", "quickscale-ui", 20, "ui"),
        ("quickscale_cli", "quickscale-cli", 30, "cli"),
    ):
        roots.append(
            {
                "name": name,
                "distribution": distribution,
                "release_order": order,
                "section": section,
                "source": f"{name}/src",
                "tests": f"{name}/tests",
                "version_file": None,
                "version_style": None,
                "excluded_from": {},
            }
        )
        (repo / name / "tests").mkdir(parents=True, exist_ok=True)
        source = repo / name / "src" / name
        source.mkdir(parents=True, exist_ok=True)
        (source / "__init__.py").write_text("", encoding="utf-8")
    document = {"schema_version": 1, "description": "fixture", "packages": {"roots": roots}}
    (repo / "scripts" / "gate_registry.json").write_text(json.dumps(document), encoding="utf-8")

    py_log = tmp_path / "fake_python_log.log"
    py_log.write_text("", encoding="utf-8")
    venv_python = Path(env["FAKE_VENV"]) / "bin" / "python"
    venv_python.unlink()
    venv_python.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env bash
            printf 'interpreter=%s cwd=%s args=%s pythonpath=%s\\n' "$0" "$PWD" \\
                "$*" "${PYTHONPATH:-}" >> "$FAKE_PY_LOG"
            if [[ "${1:-}" == "-m" && "${2:-}" == "pytest" ]]; then
                exit 0
            fi
            exit 1
            """
        ),
        encoding="utf-8",
    )
    venv_python.chmod(0o755)
    env["FAKE_PY_LOG"] = str(py_log)
    env.pop("PYTHON", None)
    env.pop("PYTHONPATH", None)
    return repo, env, py_log


def _run_member_tests(repo: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    shell_code = textwrap.dedent(
        f"""\
        set -euo pipefail
        source "{SCRIPTS_DIR / "publish.sh"}"
        ROOT="{repo}"
        run_tests
        """
    )
    return subprocess.run(
        ["bash", "-c", shell_code],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def _ambient_pytest_lines(tmp_path: Path) -> list[str]:
    return [line for line in _lines(tmp_path / "fake_poetry_log.log") if line.startswith("pytest ")]


def _expected_trace_lines(repo: Path, env: dict[str, str]) -> list[str]:
    venv_python = Path(env["FAKE_VENV"]) / "bin" / "python"
    return [
        (
            f"interpreter={venv_python} cwd={repo}/quickscale_core "
            f"args=-m pytest pythonpath={repo}/quickscale/src:"
            f"{repo}/quickscale_core/src:{repo}/quickscale_cli/src"
        ),
        (f"interpreter={venv_python} cwd={repo} args=-m pytest quickscale_ui/tests -q pythonpath="),
        (f"interpreter={venv_python} cwd={repo}/quickscale_cli args=-m pytest pythonpath="),
    ]


def test_run_tests_traces_the_root_interpreter_for_core_ui_and_cli(tmp_path: Path) -> None:
    repo, env, py_log = _member_test_repo(tmp_path)

    result = _run_member_tests(repo, env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lines(py_log) == _expected_trace_lines(repo, env)
    assert _ambient_pytest_lines(tmp_path) == []


def test_run_tests_ignores_a_separate_python_override_for_member_suites(tmp_path: Path) -> None:
    repo, env, py_log = _member_test_repo(tmp_path)
    separate = tmp_path / "separate-python"
    separate_log = tmp_path / "separate-python.log"
    separate.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf 'separate invoked: %s\\n' "$*" >> "{separate_log}"
            exit 1
            """
        ),
        encoding="utf-8",
    )
    separate.chmod(0o755)
    env["PYTHON"] = str(separate)

    result = _run_member_tests(repo, env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lines(py_log) == _expected_trace_lines(repo, env)
    assert not separate_log.exists()
    assert _ambient_pytest_lines(tmp_path) == []


def test_run_tests_ignores_an_unrelated_active_virtualenv(tmp_path: Path) -> None:
    repo, env, py_log = _member_test_repo(tmp_path)
    foreign_python = tmp_path / "foreign-venv" / "bin" / "python"
    foreign_python.parent.mkdir(parents=True)
    foreign_log = tmp_path / "foreign-python.log"
    foreign_python.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            printf 'foreign invoked: %s\\n' "$*" >> "{foreign_log}"
            exit 1
            """
        ),
        encoding="utf-8",
    )
    foreign_python.chmod(0o755)
    env["VIRTUAL_ENV"] = str(tmp_path / "foreign-venv")
    env["CONDA_PREFIX"] = str(tmp_path / "foreign-venv")
    env["CONDA_DEFAULT_ENV"] = "foreign"

    result = _run_member_tests(repo, env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _lines(py_log) == _expected_trace_lines(repo, env)
    assert not foreign_log.exists()
    assert _ambient_pytest_lines(tmp_path) == []


def test_run_tests_resolves_a_relative_poetry_environment_at_the_root(tmp_path: Path) -> None:
    repo, env, py_log = _member_test_repo(tmp_path)
    relative_python = repo / ".venv" / "bin" / "python"
    relative_python.parent.mkdir(parents=True)
    shutil.copy(Path(env["FAKE_VENV"]) / "bin" / "python", relative_python)
    env["FAKE_VENV"] = ".venv"

    result = _run_member_tests(repo, env)

    assert result.returncode == 0, result.stdout + result.stderr
    expected_env = dict(env)
    expected_env["FAKE_VENV"] = str(repo / ".venv")
    assert _lines(py_log) == _expected_trace_lines(repo, expected_env)
    assert _ambient_pytest_lines(tmp_path) == []


def test_run_tests_refuses_an_unresolvable_root_interpreter(tmp_path: Path) -> None:
    repo, env, py_log = _member_test_repo(tmp_path)
    env["FAKE_VENV"] = str(tmp_path / "missing-venv")

    result = _run_member_tests(repo, env)

    assert result.returncode == 1
    assert "Cannot resolve the root Poetry interpreter" in result.stderr
    assert _lines(py_log) == []
    assert _ambient_pytest_lines(tmp_path) == []
