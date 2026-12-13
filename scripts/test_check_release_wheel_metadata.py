"""
Focused tests for ``scripts/check_release_wheel_metadata.py``.

The checker inspects the coordinated-release wheels a publish station built.
These tests write synthetic wheels in the real METADATA layout and prove the
accepting control, each rejecting control, and the fail-closed inspection
paths.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest
import workspace_packages as roster

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = Path(__file__).resolve().parent / "check_release_wheel_metadata.py"
VERSION = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()


def _caret_range(version: str) -> str:
    """Return the metadata range Poetry writes for ``^<version>``."""
    major, minor, *_ = version.split(".")
    ceiling = f"0.{int(minor) + 1}.0" if major == "0" else f"{int(major) + 1}.0.0"
    return f">={version},<{ceiling}"


def _coordinated_requirements() -> dict[str, tuple[str, ...]]:
    """Return each release package's coordinated requirements from its source."""
    release = roster.release_packages()
    distributions = {package.distribution for package in release}
    support = _caret_range(VERSION)
    requirements: dict[str, tuple[str, ...]] = {}
    for package in release:
        document = tomllib.loads(
            (REPO_ROOT / package.name / "pyproject.toml").read_text(encoding="utf-8")
        )
        dependencies = document["tool"]["poetry"]["dependencies"]
        requirements[package.distribution] = tuple(
            f"{name} ({support})" for name in dependencies if name in distributions
        )
    return requirements


VALID_DESCRIPTION = (
    "# Fixture\n\nSee the [repository](https://github.com/Experto-AI/quickscale) for details.\n"
)


def _write_wheel(
    dist_dir: Path,
    distribution: str,
    *,
    filename_version: str = VERSION,
    metadata_version: str | None = None,
    metadata_name: str | None = None,
    requires: tuple[str, ...] = (),
    include_metadata: bool = True,
    description: str | None = VALID_DESCRIPTION,
    content_type: str | None = "text/markdown",
    description_bytes: bytes | None = None,
) -> Path:
    """Write a synthetic wheel with the real ``.dist-info/METADATA`` layout."""
    dist_dir.mkdir(parents=True, exist_ok=True)
    safe_name = distribution.replace("-", "_")
    wheel = dist_dir / f"{safe_name}-{filename_version}-py3-none-any.whl"
    dist_info = f"{safe_name}-{filename_version}.dist-info"
    metadata = [
        "Metadata-Version: 2.4",
        f"Name: {metadata_name or distribution}",
        f"Version: {metadata_version or filename_version}",
        *(f"Requires-Dist: {item}" for item in requires),
    ]
    if content_type is not None:
        metadata.append(f"Description-Content-Type: {content_type}")
    if description_bytes is not None:
        encoded = ("\n".join(metadata) + "\n\n").encode() + description_bytes
    elif description is not None:
        encoded = ("\n".join([*metadata, "", *description.splitlines()]) + "\n").encode()
    else:
        encoded = ("\n".join(metadata) + "\n").encode()
    with zipfile.ZipFile(wheel, "w") as archive:
        if include_metadata:
            archive.writestr(f"{dist_info}/METADATA", encoded)
        archive.writestr(f"{dist_info}/WHEEL", "Wheel-Version: 1.0\n")
    return wheel


@pytest.fixture
def release_bundle(tmp_path: Path) -> Path:
    """Write one valid wheel for every coordinated-release distribution."""
    requirements = _coordinated_requirements()
    for package in roster.release_packages():
        _write_wheel(
            tmp_path,
            package.distribution,
            requires=requirements[package.distribution],
        )
    return tmp_path


def _run_check(dist_dir: Path, repo_root: Path = REPO_ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            str(repo_root),
            "--dist-dir",
            str(dist_dir),
            "--version",
            VERSION,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )


def _write_repo_root(tmp_path: Path, *, release_distributions: set[str]) -> Path:
    """Create a checked-repository root with its own roster and package sources."""
    root = tmp_path / "repo"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    document = json.loads((REPO_ROOT / "scripts/gate_registry.json").read_text(encoding="utf-8"))
    for entry in document["packages"]["roots"]:
        if entry["distribution"] not in release_distributions:
            entry["release_order"] = None
    (scripts / "gate_registry.json").write_text(json.dumps(document), encoding="utf-8")
    (root / "VERSION").write_text(VERSION + "\n", encoding="utf-8")
    for entry in document["packages"]["roots"]:
        if entry["release_order"] is None:
            continue
        target = root / entry["name"]
        target.mkdir()
        shutil.copyfile(REPO_ROOT / entry["name"] / "pyproject.toml", target / "pyproject.toml")
    return root


def test_release_bundle_with_supported_ranges_passes(
    release_bundle: Path,
) -> None:
    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stderr
    assert f"{len(roster.release_packages())} release wheel(s)" in result.stdout


def test_unrelated_direct_reference_is_outside_the_policy(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-core",
        requires=("django @ https://example.invalid/django-6.0.whl",),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stderr


def test_direct_sibling_reference_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        requires=("quickscale-core @ file:///tmp/quickscale_core",),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "quickscale-core is a direct reference" in result.stdout


def test_sibling_without_a_version_range_fails(release_bundle: Path) -> None:
    _write_wheel(release_bundle, "quickscale-cli", requires=("quickscale-core",))

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "quickscale-core carries no version range" in result.stdout


def test_declared_coordinated_dependency_missing_from_wheel_fails(
    release_bundle: Path,
) -> None:
    _write_wheel(release_bundle, "quickscale-cli", requires=())

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "declared coordinated dependency quickscale-core is missing" in result.stdout


@pytest.mark.parametrize("core_requirement", ["=={v}", ">={v},<1.0.0"])
def test_changed_supported_range_fails(release_bundle: Path, core_requirement: str) -> None:
    support = _caret_range(VERSION)
    _write_wheel(
        release_bundle,
        "quickscale",
        requires=(
            f"quickscale-core ({core_requirement.format(v=VERSION)})",
            f"quickscale-cli ({support})",
        ),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "does not match the declared policy" in result.stdout


def test_range_excluding_the_released_version_fails(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        requires=("quickscale-core (>=1.0.0)",),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert f"excludes released {VERSION}" in result.stdout


def test_duplicate_sibling_requirement_fails(release_bundle: Path) -> None:
    support = _caret_range(VERSION)
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        requires=(
            f"quickscale-core ({support})",
            f"quickscale-core (=={VERSION})",
        ),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "duplicate coordinated dependency quickscale-core" in result.stdout


def test_sibling_requirement_with_environment_marker_fails(
    release_bundle: Path,
) -> None:
    support = _caret_range(VERSION)
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        requires=(f'quickscale-core ({support}) ; python_version < "3.14"',),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "quickscale-core carries an environment marker" in result.stdout


def test_unreadable_requirement_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        requires=("quickscale-core (>=>0.90)",),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "unreadable Requires-Dist" in result.stdout


def test_wheel_metadata_name_must_match_the_filename(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        metadata_name="quickscale-core",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "!= wheel distribution quickscale-cli" in result.stdout


def test_wheel_filename_version_must_match_the_release(
    release_bundle: Path,
) -> None:
    (release_bundle / f"quickscale_cli-{VERSION}-py3-none-any.whl").unlink()
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        filename_version="0.89.0",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "filename version 0.89.0 != released" in result.stdout


def test_wheel_metadata_version_must_match_the_release(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        metadata_version="0.89.0",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "metadata version 0.89.0 != released" in result.stdout


def test_missing_release_wheel_is_fail_closed(release_bundle: Path) -> None:
    (release_bundle / f"quickscale_ui-{VERSION}-py3-none-any.whl").unlink()

    result = _run_check(release_bundle)

    assert result.returncode == 2
    assert "no release wheel for: quickscale-ui" in result.stderr


def test_duplicate_release_wheel_is_fail_closed(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-cli",
        filename_version="0.90.1",
        metadata_version="0.90.1",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 2
    assert "expected exactly one quickscale-cli wheel" in result.stderr


def test_missing_metadata_member_is_fail_closed(release_bundle: Path) -> None:
    _write_wheel(release_bundle, "quickscale-cli", include_metadata=False)

    result = _run_check(release_bundle)

    assert result.returncode == 2
    assert "expected one .dist-info/METADATA member" in result.stderr


def test_missing_distribution_directory_is_fail_closed(tmp_path: Path) -> None:
    result = _run_check(tmp_path / "absent")

    assert result.returncode == 2
    assert "distribution directory not found" in result.stderr


def test_roster_comes_from_the_checked_repository(tmp_path: Path) -> None:
    """A checked tree's own roster, not the script checkout's, sets the bundle."""
    release = {"quickscale-core", "quickscale-cli", "quickscale"}
    repo_root = _write_repo_root(tmp_path, release_distributions=release)
    requirements = _coordinated_requirements()
    dist_dir = tmp_path / "dist"
    for package in roster.release_packages():
        if package.distribution in release:
            _write_wheel(
                dist_dir,
                package.distribution,
                requires=requirements[package.distribution],
            )

    result = _run_check(dist_dir, repo_root=repo_root)

    assert result.returncode == 0, result.stderr


def test_relative_link_in_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\nSee [docs](../docs/) and [repo](../README.md).\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '../docs/'" in result.stdout
    assert "relative target '../README.md'" in result.stdout


def test_fragment_link_in_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\nSee [Dark mode](#dark-mode).\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '#dark-mode'" in result.stdout


def test_missing_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(release_bundle, "quickscale-ui", description=None)

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "wheel has no long description" in result.stdout


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("# Fixture\n\n```python\nprint(1)\n", "unclosed code fence"),
        ("# Fixture\n\nAn [empty]() target.\n", "link with an empty target"),
        ("# Fixture\n\nA [text][missing] reference.\n", "undefined reference [missing]"),
    ],
)
def test_broken_markup_in_long_description_fails(
    release_bundle: Path, description: str, expected: str
) -> None:
    _write_wheel(release_bundle, "quickscale-ui", description=description)

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert expected in result.stdout


def test_absolute_links_and_code_examples_in_long_description_pass(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=(
            "# Fixture\n\n"
            "See the [repository](https://github.com/Experto-AI/quickscale).\n\n"
            "```markdown\n[not a link](../relative)\n```\n\n"
            "Inline `[also not](../relative)` code stays code.\n"
        ),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_relative_badge_link_in_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=("# Fixture\n\n[![badge](https://example.org/badge.svg)](../docs/)\n"),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '../docs/'" in result.stdout


def test_indented_code_example_in_long_description_passes(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\nExample:\n\n    [not a link](../relative)\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        ("text/markdown-oops", "content type text/markdown-oops is not text/markdown"),
        (None, "content type (missing) is not text/markdown"),
        ("text/plain", "content type text/plain is not text/markdown"),
    ],
)
def test_non_markdown_long_description_content_type_fails(
    release_bundle: Path, content_type: str | None, expected: str
) -> None:
    _write_wheel(release_bundle, "quickscale-ui", content_type=content_type)

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert expected in result.stdout


@pytest.mark.parametrize(
    "content_type",
    ["text/markdown; variant=unsupported", "text/markdown; charset=not-utf8"],
)
def test_invalid_content_type_parameters_fail(release_bundle: Path, content_type: str) -> None:
    _write_wheel(release_bundle, "quickscale-ui", content_type=content_type)

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert f"content type {content_type} is invalid" in result.stdout


@pytest.mark.parametrize(
    "content_type",
    ["text/markdown; variant=GFM", "text/markdown; charset=utf-8"],
)
def test_valid_content_type_parameters_pass(release_bundle: Path, content_type: str) -> None:
    _write_wheel(release_bundle, "quickscale-ui", content_type=content_type)

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_indented_reference_example_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Heading\n\n    [sample][ref]\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_leading_indented_code_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="    [example](../literal)\n\n# Heading\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_relative_html_link_with_spaced_attribute_fails(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description='# Fixture\n\n<a href = "../docs/">Docs</a>\n',
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '../docs/'" in result.stdout


def test_inline_code_reference_example_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\nUse `[sample][ref]` as an example.\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_long_fence_containing_backticks_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\n````markdown\n```\n````\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_relative_unquoted_html_link_in_long_description_fails(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="# Fixture\n\n<a href=../docs/>Docs</a>\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '../docs/'" in result.stdout


def test_invalid_utf8_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=None,
        description_bytes=b"# Heading \xff\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "is invalid" in result.stdout


def test_relative_footnote_link_in_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="See note[^1].\n\n[^1]: More info.\n\n    [docs](../docs/).\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '../docs/'" in result.stdout


def test_absolute_footnote_link_in_long_description_passes(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=(
            "See note[^1].\n\n[^1]: More info.\n\n    [docs](https://example.org/docs).\n"
        ),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_footnote_navigation_alone_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="See note[^1].\n\n[^1]: More info.\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_named_footnote_with_absolute_link_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=(
            "See note[^note].\n\n[^note]: Named note.\n\n    [docs](https://example.org/docs).\n"
        ),
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_named_footnote_navigation_alone_in_long_description_passes(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="See note[^note].\n\n[^note]: Named note.\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.parametrize("fragment", ["#fn-99", "#user-content-nonexistent"])
def test_authored_fragment_to_missing_anchor_fails(release_bundle: Path, fragment: str) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description=f"# Fixture\n\n[docs]({fragment})\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert fragment in result.stdout


@pytest.mark.parametrize(
    "body",
    [
        "See note[^note].\n\n[^note]: Named.\n",
        "See note[^1].\n\n[^1]: Named.\n",
    ],
)
def test_single_word_footnote_in_long_description_passes(release_bundle: Path, body: str) -> None:
    _write_wheel(release_bundle, "quickscale-ui", description=body)

    result = _run_check(release_bundle)

    assert result.returncode == 0, result.stdout + result.stderr


def test_authored_fragment_in_footnote_continuation_fails(
    release_bundle: Path,
) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="See note[^note].\n\n[^note]: Named note.\n\n    [docs](#fn-note).\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "relative target '#fn-note'" in result.stdout


def test_comment_only_long_description_fails(release_bundle: Path) -> None:
    _write_wheel(
        release_bundle,
        "quickscale-ui",
        description="<!-- Maintainer note -->\n",
    )

    result = _run_check(release_bundle)

    assert result.returncode == 1
    assert "renders to an empty PyPI page" in result.stdout
