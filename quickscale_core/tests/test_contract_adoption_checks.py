"""Verification of manual generated-project contract content checks (SA336c)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    CHECK_NOT_APPLICABLE,
    CHECK_PASSED,
    check_contract_content,
    check_manual_step_contents,
    failed_content_checks,
)
from quickscale_core.manifest.schema import ContractContentCheck, ProjectContractStep


def _step(
    *,
    step_id: str = "sa336-manual",
    step_class: str = "manual",
    check: ContractContentCheck | None = None,
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum="0.89.0",
        title="Temporary adoption step",
        step_class=step_class,
        manual_adoption_steps=["Adopt the change."],
        content_check=check,
    )


def test_contains_check_passes_when_the_target_carries_the_change(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text("REST_FRAMEWORK = compose()\n")

    result = check_contract_content(
        _step(
            check=ContractContentCheck(path="settings.py", contains="REST_FRAMEWORK")
        ),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.passed
    assert result.reason == ""


def test_contains_check_fails_on_an_unchanged_target(tmp_path: Path) -> None:
    """The finding's acceptance: an unchanged manual target fails the contract."""
    (tmp_path / "settings.py").write_text("REST_FRAMEWORK = {}\n")

    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path="settings.py", contains="compose_rest_framework("
            )
        ),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert not result.passed
    assert "does not contain" in result.reason


def test_missing_target_fails_closed(tmp_path: Path) -> None:
    result = check_contract_content(
        _step(check=ContractContentCheck(path="missing.py", contains="anything")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert result.reason == "target is missing"


def test_sha256_check_matches_the_target_bytes(tmp_path: Path) -> None:
    content = b"exact bytes\n"
    (tmp_path / "file.txt").write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    passing = check_contract_content(
        _step(check=ContractContentCheck(path="file.txt", sha256=digest)),
        tmp_path,
        package="example",
    )
    failing = check_contract_content(
        _step(check=ContractContentCheck(path="file.txt", sha256="0" * 64)),
        tmp_path,
        package="example",
    )

    assert passing.outcome == CHECK_PASSED
    assert failing.outcome == CHECK_FAILED
    assert "digest does not match" in failing.reason


def test_package_placeholder_resolves_from_project_state(tmp_path: Path) -> None:
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    (package_dir / "settings.py").write_text("MODULE_SETTINGS_SCHEMA\n")

    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path="{package}/settings.py", contains="MODULE_SETTINGS_SCHEMA"
            )
        ),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.path == "example/settings.py"


def test_package_placeholder_without_a_package_fails(tmp_path: Path) -> None:
    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path="{package}/settings.py", contains="MODULE_SETTINGS_SCHEMA"
            )
        ),
        tmp_path,
        package=None,
    )

    assert result.outcome == CHECK_FAILED
    assert "cannot be resolved" in result.reason


def test_target_may_not_leave_the_project(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("REST_FRAMEWORK\n", encoding="utf-8")
    project = tmp_path / "project"
    project.mkdir()

    escaping = check_contract_content(
        _step(check=ContractContentCheck(path="../outside.txt", contains="REST")),
        project,
        package="example",
    )
    absolute = check_contract_content(
        _step(check=ContractContentCheck(path=str(outside), contains="REST_FRAMEWORK")),
        project,
        package="example",
    )

    assert escaping.outcome == CHECK_FAILED
    assert "leaves the project" in escaping.reason
    assert absolute.outcome == CHECK_FAILED


def test_requires_modules_skips_the_check_when_the_module_is_absent(
    tmp_path: Path,
) -> None:
    """A project without orgs is not asked to carry the tenant lane."""
    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path=".github/workflows/ci.yml",
                contains="tenant-isolation:",
                requires_modules=("orgs",),
            )
        ),
        tmp_path,
        package="example",
        installed_modules=(),
    )

    assert result.outcome == CHECK_NOT_APPLICABLE
    assert result.passed
    assert not result.applicable


def test_requires_modules_check_fails_when_the_lane_is_missing(
    tmp_path: Path,
) -> None:
    """The finding's acceptance: an adopted sa318 without the lane is rejected."""
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "workflows").mkdir()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "jobs:\n  test:\n    runs-on: ubuntu-24.04\n"
    )

    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path=".github/workflows/ci.yml",
                contains="tenant-isolation:",
                requires_modules=("orgs",),
            )
        ),
        tmp_path,
        package="example",
        installed_modules=("orgs",),
    )

    assert result.outcome == CHECK_FAILED
    assert "does not contain" in result.reason


def test_a_manual_step_without_a_check_fails(tmp_path: Path) -> None:
    result = check_contract_content(_step(), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert result.reason == "declares no content/hash check"


def test_adopted_steps_are_not_rechecked(tmp_path: Path) -> None:
    steps = (
        _step(
            step_id="sa336-kept",
            check=ContractContentCheck(path="kept.py", contains="kept"),
        ),
        _step(
            step_id="sa336-adopted",
            check=ContractContentCheck(path="missing.py", contains="adopted"),
        ),
    )

    results = check_manual_step_contents(
        steps,
        tmp_path,
        package="example",
        adopted_steps=("sa336-adopted",),
    )

    assert [result.step_id for result in results] == ["sa336-kept"]
    assert (
        failed_content_checks(
            steps,
            tmp_path,
            package="example",
            adopted_steps=("sa336-adopted",),
        )[0].reason
        == "target is missing"
    )


def test_informational_steps_are_not_content_checked(tmp_path: Path) -> None:
    steps = (
        _step(
            step_id="sa336-informational",
            step_class="informational",
            check=ContractContentCheck(path="missing.py", contains="x"),
        ),
    )

    assert check_manual_step_contents(steps, tmp_path, package="example") == ()


def test_an_adopted_module_scoped_check_is_reverified(tmp_path: Path) -> None:
    """An adopted safety check cannot hide a missing tenant lane (F-001)."""
    step = _step(
        step_id="sa318-generated-tenant-isolation-lane",
        check=ContractContentCheck(
            path=".github/workflows/ci.yml",
            contains="tenant-isolation:",
            requires_modules=("orgs",),
        ),
    )
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "workflows").mkdir()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "jobs: {}\\n", encoding="utf-8"
    )

    results = failed_content_checks(
        (step,),
        tmp_path,
        package="example",
        installed_modules=("orgs",),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
    )

    assert results and results[0].step_id == step.id


def test_contains_placeholder_resolves_from_project_state(tmp_path: Path) -> None:
    """A check may name the package inside its expected text too."""
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    (package_dir / "urls.py").write_text(
        'path("", include("example.urls_modules")),\n', encoding="utf-8"
    )

    result = check_contract_content(
        _step(
            check=ContractContentCheck(
                path="{package}/urls.py",
                contains='include("{package}.urls_modules")',
            )
        ),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
