"""Verification of manual generated-project contract content checks."""

from __future__ import annotations

import hashlib
import os
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import jinja2
import pytest

from quickscale_core.contracts.adoption_checks import (
    CHECK_FAILED,
    CHECK_NOT_APPLICABLE,
    CHECK_PASSED,
    ContentCheckResult,
    check_contract_content,
    check_manual_step_contents,
    declared_core_version,
    declared_package_step_satisfied,
    failed_content_checks,
    package_step_proof_problems,
    package_step_satisfied,
    recorded_content_check_failures,
    recorded_package_proof_failures,
    satisfied_package_step_ids,
)
from quickscale_core.contracts._adoption_sealed_installation import (
    SealedInstallationProof,
    SealedTreeSide,
    prove_sealed_installation,
)
from quickscale_core.manifest import load_project_contract_vintage
from quickscale_core.manifest.schema import (
    ContentCheckTarget,
    ContractContentCheck,
    ProjectContractStep,
)


def _step(
    *,
    step_id: str = "fixture-manual",
    step_class: str = "manual",
    minimum: str = "0.89.0",
    check: ContractContentCheck | None = None,
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum=minimum,
        title="Temporary adoption step",
        step_class=step_class,
        manual_adoption_steps=["Adopt the change."],
        content_check=check,
    )


def _package_step(
    *,
    step_id: str = "fixture-package",
    package_minimum: str | None = "0.90.0",
    step_class: str = "package",
) -> ProjectContractStep:
    return ProjectContractStep(
        id=step_id,
        minimum="0.89.0",
        title="Temporary package step",
        step_class=step_class,
        manual_adoption_steps=["Update the QuickScale dependency to this release."],
        package_minimum=package_minimum,
    )


def _write_core_dependency(project_path: Path, value: str) -> None:
    (project_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {value}\n",
        encoding="utf-8",
    )


def _write_effective_pin_state(
    project_path: Path,
    *,
    declared_core: str | None = '">=0.90.0,<0.91.0"',
    declared_ui: str | None = '">=0.90.0,<0.91.0"',
    lock_core: str | None = "0.90.0",
    lock_ui: str | None = "0.90.0",
    installed_core: str | None = "0.90.0",
    installed_ui: str | None = "0.90.0",
    write_lock: bool = True,
    write_venv: bool = True,
) -> None:
    """Write declared bounds, a resolved lock, and a fake project interpreter.

    The fake interpreter reports the installed versions as JSON, the same
    shape the effective-pin probe reads from a real project environment.
    ``None`` for a lock or installed version omits that distribution.
    """
    lines = [
        "[tool.poetry.dependencies]",
        'python = ">=3.14,<3.15"',
    ]
    if declared_core is not None:
        lines.append(f"quickscale-core = {declared_core}")
    if declared_ui is not None:
        lines.append(f"quickscale-ui = {declared_ui}")
    (project_path / "pyproject.toml").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    if write_lock:
        entries = []
        if lock_core is not None:
            entries.append(
                f'[[package]]\nname = "quickscale-core"\nversion = "{lock_core}"\n'
            )
        if lock_ui is not None:
            entries.append(
                f'[[package]]\nname = "quickscale-ui"\nversion = "{lock_ui}"\n'
            )
        (project_path / "poetry.lock").write_text("".join(entries), encoding="utf-8")
    if write_venv:
        bin_dir = project_path / ".venv" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        script = bin_dir / "python"

        def _json_version(version: str | None) -> str:
            return f'"{version}"' if version is not None else "null"

        payload = (
            '{"quickscale-core": '
            + _json_version(installed_core)
            + ', "quickscale-ui": '
            + _json_version(installed_ui)
            + "}"
        )
        script.write_text(
            f"#!/bin/sh\nprintf \"%s\\n\" '{payload}'\n", encoding="utf-8"
        )
        script.chmod(0o755)


def _check(
    path: str,
    *,
    contains: str | None = None,
    contains_any: tuple[str, ...] | None = None,
    sha256: str | None = None,
    logging_handlers_require_filter: str | None = None,
    manifest_dependency: str | None = None,
    python_ast_contains: str | None = None,
    package_call: str | None = None,
    managed_region: str | None = None,
    managed_region_contains: str | None = None,
    toml_dependency: str | None = None,
    toml_lockstep_dependency: str | None = None,
    requires_modules: tuple[str, ...] = (),
) -> ContractContentCheck:
    """Build a single-target check for the verification tests."""
    return ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path=path,
                contains=contains,
                contains_any=contains_any,
                sha256=sha256,
                logging_handlers_require_filter=logging_handlers_require_filter,
                manifest_dependency=manifest_dependency,
                python_ast_contains=python_ast_contains,
                package_call=package_call,
                managed_region=managed_region,
                managed_region_contains=managed_region_contains,
                toml_dependency=toml_dependency,
                toml_lockstep_dependency=toml_lockstep_dependency,
            ),
        ),
        requires_modules=requires_modules,
    )


def _result(
    step: ProjectContractStep,
    project_path: Path,
    *,
    package: str | None,
    installed_modules: tuple[str, ...] = (),
) -> ContentCheckResult:
    """Return the only result of a single-target check."""
    results = check_contract_content(
        step,
        project_path,
        package=package,
        installed_modules=installed_modules,
    )
    assert len(results) == 1
    return results[0]


def test_contains_check_passes_when_the_target_carries_the_change(
    tmp_path: Path,
) -> None:
    (tmp_path / "settings.py").write_text("REST_FRAMEWORK = compose()\n")

    result = _result(
        _step(check=_check("settings.py", contains="REST_FRAMEWORK")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.passed
    assert result.reason == ""
    assert result.contains == "REST_FRAMEWORK"


def test_contains_check_fails_on_an_unchanged_target(tmp_path: Path) -> None:
    """The finding's acceptance: an unchanged manual target fails the contract."""
    (tmp_path / "settings.py").write_text("REST_FRAMEWORK = {}\n")

    result = _result(
        _step(check=_check("settings.py", contains="compose_rest_framework(")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert not result.passed
    assert "does not contain" in result.reason


def test_contains_any_passes_on_any_declared_alternative(tmp_path: Path) -> None:
    """A hand-written equivalent form satisfies an alternatives check."""
    (tmp_path / "Dockerfile").write_text(
        "COPY --from=frontend-builder /app/static/frontend/images "
        "/app/static/frontend/images\n"
    )
    step = _step(
        check=_check(
            "Dockerfile",
            contains_any=(
                "COPY --from=frontend-builder /app/static/frontend /app/static/frontend",
                "COPY --from=frontend-builder /app/static/frontend/images "
                "/app/static/frontend/images",
            ),
        )
    )

    result = _result(step, tmp_path, package="example")

    assert result.outcome == CHECK_PASSED
    assert result.passed


def test_contains_any_failure_carries_every_alternative_to_preflight() -> None:
    """A pending region sync rendering any alternative defers the failure."""
    from quickscale_core.contracts.adoption_verification import _repairable_by_region
    from quickscale_core.generator.project_blocks import REGIONS

    region = next(region for region in REGIONS if region.relative_path == "Makefile")
    key = (region.relative_path, region.title)
    failure = ContentCheckResult(
        step_id="fixture-manual",
        path="Makefile",
        outcome=CHECK_FAILED,
        reason="target does not contain any of the declared texts",
        contains="first alternative",
        contains_any=("first alternative", "second alternative"),
    )

    assert _repairable_by_region(
        failure,
        rendered_regions={key: "rendered second alternative\n"},
        present_regions=frozenset({key}),
    )
    assert not _repairable_by_region(
        failure,
        rendered_regions={key: "rendered neither alternative\n"},
        present_regions=frozenset({key}),
    )


def test_contains_any_fails_when_no_alternative_is_present(tmp_path: Path) -> None:
    """The old per-folder list carries none of the accepted whole-output forms."""
    (tmp_path / "Dockerfile").write_text(
        "COPY --from=frontend-builder /app/static/frontend/assets "
        "/app/static/frontend/assets\n"
        "COPY --from=frontend-builder /app/static/frontend/favicon.svg "
        "/app/static/frontend/favicon.svg\n"
        "COPY --from=frontend-builder /app/static/frontend/.vite "
        "/app/static/frontend/.vite\n"
    )
    step = _step(
        check=_check(
            "Dockerfile",
            contains_any=(
                "COPY --from=frontend-builder /app/static/frontend /app/static/frontend",
                "COPY --from=frontend-builder /app/static/frontend/images "
                "/app/static/frontend/images",
            ),
        )
    )

    result = _result(step, tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert not result.passed
    assert "does not contain any of the declared texts" in result.reason


def test_missing_target_fails_closed(tmp_path: Path) -> None:
    result = _result(
        _step(check=_check("missing.py", contains="anything")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert result.reason == "target is missing"


def test_manifest_enabled_setting_uses_the_read_content(tmp_path: Path) -> None:
    """The manifest branch parses the already-read bytes, not a live reopen."""
    from quickscale_core.contracts.adoption_checks import (
        _manifest_enabled_setting_problem,
    )

    manifest_path = tmp_path / "modules" / "forms" / "module.yml"
    manifest_path.mkdir(parents=True)
    content = (
        Path(__file__).parents[2] / "quickscale_modules" / "forms" / "module.yml"
    ).read_bytes()

    assert (
        _manifest_enabled_setting_problem(
            manifest_path, "QS_FORMS_ENABLED", content=content
        )
        is None
    )


def test_special_file_target_fails_closed_without_blocking(tmp_path: Path) -> None:
    """A FIFO witness is refused instead of blocking the adoption check."""
    os.mkfifo(tmp_path / "settings.py")

    result = _result(
        _step(check=_check("settings.py", contains="REST_FRAMEWORK")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "not a regular file" in result.reason


def test_sha256_check_matches_the_target_bytes(tmp_path: Path) -> None:
    content = b"exact bytes\n"
    (tmp_path / "file.txt").write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()

    passing = _result(
        _step(check=_check("file.txt", sha256=digest)),
        tmp_path,
        package="example",
    )
    failing = _result(
        _step(check=_check("file.txt", sha256="0" * 64)),
        tmp_path,
        package="example",
    )

    assert passing.outcome == CHECK_PASSED
    assert failing.outcome == CHECK_FAILED
    assert "digest does not match" in failing.reason


def test_positional_digest_slot_still_verifies_the_digest(tmp_path: Path) -> None:
    """The exported target constructor keeps its established positional slots.

    ``ContentCheckTarget(path, contains, sha256)`` constructed positionally
    meant a digest before the alternatives mode existed; the new field is
    declared last so the third argument can never become alternatives a
    one-character file satisfies.
    """
    content = b"exact bytes\n"
    (tmp_path / "file.txt").write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    step = _step(
        check=ContractContentCheck(
            targets=(ContentCheckTarget("file.txt", None, digest),)
        )
    )

    passing = _result(step, tmp_path, package="example")
    (tmp_path / "file.txt").write_bytes(b"0\n")
    failing = _result(step, tmp_path, package="example")

    assert passing.outcome == CHECK_PASSED
    assert failing.outcome == CHECK_FAILED
    assert failing.contains_any == ()


_REDACTED_LOGGING = (
    "LOGGING = {\n"
    '    "version": 1,\n'
    '    "handlers": {\n'
    '        "console": {"filters": ["correlation_id", "redaction"]},\n'
    '        "mail_admins": {"filters": ["require_debug_false", "redaction"]},\n'
    "    },\n"
    "}\n"
)
_UNREDACTED_MAIL = _REDACTED_LOGGING.replace(
    '["require_debug_false", "redaction"]',
    '["require_debug_false"]',
)


def test_logging_handler_check_passes_when_every_handler_lists_the_filter(
    tmp_path: Path,
) -> None:
    """The accepting control: every handler lists the shared filter."""
    (tmp_path / "settings.py").write_text(_REDACTED_LOGGING, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.reason == ""


def test_logging_handler_check_rejects_a_handler_without_the_filter(
    tmp_path: Path,
) -> None:
    """The rejecting control: a mail_admins handler without redaction fails."""
    (tmp_path / "settings.py").write_text(_UNREDACTED_MAIL, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert 'handler "mail_admins" does not list the "redaction" filter' in result.reason


def test_logging_handler_check_rejects_an_empty_filter_list(tmp_path: Path) -> None:
    """An empty filters list covers no handler."""
    (tmp_path / "settings.py").write_text(
        'LOGGING = {"handlers": {"console": {"filters": []}}}\n', encoding="utf-8"
    )

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert 'handler "console" does not list the "redaction" filter' in result.reason


def test_logging_handler_check_checks_every_logging_block(tmp_path: Path) -> None:
    """Each module-level LOGGING block must carry the filter on every handler."""
    (tmp_path / "settings.py").write_text(
        f"{_REDACTED_LOGGING}\n{_UNREDACTED_MAIL}", encoding="utf-8"
    )

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "mail_admins" in result.reason


def test_logging_handler_check_fails_closed_on_a_non_literal_logging_block(
    tmp_path: Path,
) -> None:
    """A LOGGING value the checker cannot read proves nothing."""
    (tmp_path / "settings.py").write_text(
        "LOGGING = build_logging()\n", encoding="utf-8"
    )

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "not a dict literal" in result.reason


def test_logging_handler_check_fails_closed_when_logging_is_extended(
    tmp_path: Path,
) -> None:
    """A handler added after the block would bypass a block-only check."""
    (tmp_path / "settings.py").write_text(
        f'{_REDACTED_LOGGING}LOGGING["handlers"]["sentry"] = {{}}\n',
        encoding="utf-8",
    )

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "referenced outside its assignment" in result.reason


def test_logging_handler_check_fails_closed_on_an_aliased_assignment(
    tmp_path: Path,
) -> None:
    """A chained assignment can mutate the mapping through the alias."""
    (tmp_path / "settings.py").write_text(
        "LOGGING = alias = {\n"
        '    "handlers": {"console": {"filters": ["redaction"]}},\n'
        "}\n"
        'alias["handlers"]["mail_admins"] = {}\n',
        encoding="utf-8",
    )

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "assigned together with another name" in result.reason


def test_logging_handler_check_fails_closed_without_a_logging_block(
    tmp_path: Path,
) -> None:
    """A settings file with no module-level LOGGING block proves nothing."""
    (tmp_path / "settings.py").write_text("DEBUG = False\n", encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", logging_handlers_require_filter="redaction")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "no module-level LOGGING block" in result.reason


def test_package_placeholder_resolves_from_project_state(tmp_path: Path) -> None:
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    (package_dir / "settings.py").write_text("MODULE_SETTINGS_SCHEMA\n")

    result = _result(
        _step(check=_check("{package}/settings.py", contains="MODULE_SETTINGS_SCHEMA")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.path == "example/settings.py"


def test_package_placeholder_without_a_package_fails(tmp_path: Path) -> None:
    result = _result(
        _step(check=_check("{package}/settings.py", contains="MODULE_SETTINGS_SCHEMA")),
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

    escaping = _result(
        _step(check=_check("../outside.txt", contains="REST")),
        project,
        package="example",
    )
    absolute = _result(
        _step(check=_check(str(outside), contains="REST_FRAMEWORK")),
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
    result = _result(
        _step(
            check=_check(
                ".github/workflows/ci.yml",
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
    """The finding's acceptance: an adopted tenant-lane step without the lane is rejected."""
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "workflows").mkdir()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "jobs:\n  test:\n    runs-on: ubuntu-24.04\n"
    )

    result = _result(
        _step(
            check=_check(
                ".github/workflows/ci.yml",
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
    result = _result(_step(), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert result.reason == "declares no content/hash check"


def test_adopted_steps_are_not_rechecked(tmp_path: Path) -> None:
    steps = (
        _step(step_id="fixture-kept", check=_check("kept.py", contains="kept")),
        _step(
            step_id="fixture-adopted", check=_check("missing.py", contains="adopted")
        ),
    )

    results = check_manual_step_contents(
        steps,
        tmp_path,
        package="example",
        adopted_steps=("fixture-adopted",),
    )

    assert [result.step_id for result in results] == ["fixture-kept"]
    assert (
        failed_content_checks(
            steps,
            tmp_path,
            package="example",
            adopted_steps=("fixture-adopted",),
        )[0].reason
        == "target is missing"
    )


def test_informational_steps_are_not_content_checked(tmp_path: Path) -> None:
    steps = (
        _step(
            step_id="fixture-informational",
            step_class="informational",
            check=_check("missing.py", contains="x"),
        ),
    )

    assert check_manual_step_contents(steps, tmp_path, package="example") == ()


def test_an_adopted_module_scoped_check_is_reverified(tmp_path: Path) -> None:
    """An adopted safety check cannot hide a missing tenant lane (F-001)."""
    step = _step(
        step_id="generated-tenant-isolation-lane",
        check=_check(
            ".github/workflows/ci.yml",
            contains="tenant-isolation:",
            requires_modules=("orgs",),
        ),
    )
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github" / "workflows").mkdir()
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text(
        "jobs: {}\n", encoding="utf-8"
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


def test_an_adopted_check_with_module_targets_is_reverified(
    tmp_path: Path,
) -> None:
    """A recorded project witness still checks module targets it names."""
    (tmp_path / "pyproject.toml").write_text("pin\n", encoding="utf-8")
    module_path = tmp_path / "modules" / "social" / "module.yml"
    module_path.parent.mkdir(parents=True)
    module_path.write_text("old declarations\n", encoding="utf-8")
    step = _step(
        step_id="fixture-kit-witness",
        check=ContractContentCheck(
            targets=(
                ContentCheckTarget(path="pyproject.toml", contains="pin"),
                ContentCheckTarget(
                    path="modules/social/module.yml",
                    contains="kit",
                    optional=True,
                ),
            )
        ),
    )

    assert (
        check_manual_step_contents(
            (step,),
            tmp_path,
            package="example",
            adopted_steps=(step.id,),
        )
        == ()
    )
    assert (
        failed_content_checks(
            (step,),
            tmp_path,
            package="example",
            adopted_steps=(step.id,),
            include_adopted_module_checks=True,
        )
        == ()
    )
    failures = failed_content_checks(
        (step,),
        tmp_path,
        package="example",
        installed_modules=("social",),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
    )
    assert [(failure.step_id, failure.path) for failure in failures] == [
        (step.id, "modules/social/module.yml")
    ]

    module_path.write_text("kit declarations\n", encoding="utf-8")
    assert (
        failed_content_checks(
            (step,),
            tmp_path,
            package="example",
            installed_modules=("social",),
            adopted_steps=(step.id,),
            include_adopted_module_checks=True,
        )
        == ()
    )


def test_contains_placeholder_resolves_from_project_state(tmp_path: Path) -> None:
    """A check may name the package inside its expected text too."""
    package_dir = tmp_path / "example"
    package_dir.mkdir()
    (package_dir / "urls.py").write_text(
        'path("", include("example.urls_modules")),\n', encoding="utf-8"
    )

    result = _result(
        _step(
            check=_check(
                "{package}/urls.py",
                contains='include("{package}.urls_modules")',
            )
        ),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED


def test_a_multi_target_check_passes_only_when_every_target_verifies(
    tmp_path: Path,
) -> None:
    """A lane check proves each file, not one representative file."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "conftest.py").write_text(
        'TENANT_ISOLATION_REQUIRED_ENV_VAR = "QS_REQUIRE_TENANT_ISOLATION"\n',
        encoding="utf-8",
    )
    (tmp_path / "Makefile").write_text(
        "test-tenant-isolation: ## Run the isolation test\n",
        encoding="utf-8",
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="tests/conftest.py",
                contains=(
                    'TENANT_ISOLATION_REQUIRED_ENV_VAR = "QS_REQUIRE_TENANT_ISOLATION"'
                ),
            ),
            ContentCheckTarget(path="Makefile", contains="test-tenant-isolation:"),
        ),
        requires_modules=("orgs",),
    )

    passing = check_contract_content(
        _step(check=check),
        tmp_path,
        package="example",
        installed_modules=("orgs",),
    )

    assert [result.outcome for result in passing] == [CHECK_PASSED, CHECK_PASSED]

    (tmp_path / "Makefile").write_text("test: ## Changed target\n", encoding="utf-8")
    failing = check_contract_content(
        _step(check=check),
        tmp_path,
        package="example",
        installed_modules=("orgs",),
    )

    assert failing[0].outcome == CHECK_PASSED
    assert failing[1].outcome == CHECK_FAILED


def test_an_absent_optional_target_proves_nothing_to_migrate(tmp_path: Path) -> None:
    """A user-owned page a project never emitted is skipped, not failed."""
    (tmp_path / "base.html").write_text(
        "settings.QS_SOCIAL_ENABLED\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(path="base.html", contains="settings.QS_SOCIAL_ENABLED"),
            ContentCheckTarget(
                path="social/link_tree.html",
                contains="settings.QS_SOCIAL_ENABLED",
                optional=True,
            ),
        )
    )

    results = check_contract_content(_step(check=check), tmp_path, package="example")

    assert [result.outcome for result in results] == [
        CHECK_PASSED,
        CHECK_NOT_APPLICABLE,
    ]
    assert all(result.passed for result in results)


def test_a_present_optional_target_is_still_checked(tmp_path: Path) -> None:
    """Optionality skips absence only; a stale present page still fails."""
    (tmp_path / "base.html").write_text(
        "settings.QS_SOCIAL_ENABLED\n", encoding="utf-8"
    )
    (tmp_path / "social").mkdir()
    (tmp_path / "social" / "link_tree.html").write_text(
        "settings.QUICKSCALE_SOCIAL_ENABLED\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(path="base.html", contains="settings.QS_SOCIAL_ENABLED"),
            ContentCheckTarget(
                path="social/link_tree.html",
                contains="settings.QS_SOCIAL_ENABLED",
                optional=True,
            ),
        )
    )

    failures = failed_content_checks((_step(check=check),), tmp_path, package="example")

    assert [(failure.path, failure.reason) for failure in failures] == [
        ("social/link_tree.html", "target does not contain the declared text")
    ]


def test_step_requires_the_operator_cache_command(tmp_path: Path) -> None:
    """A stale operator guide cannot certify the native cache example."""
    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa516-native-migration-privileged-mode"
    )
    (tmp_path / "example" / "settings").mkdir(parents=True)
    (tmp_path / "example" / "settings" / "production.py").write_text(
        "follow the privileged one-shot cache command in OPERATIONS.md\n",
        encoding="utf-8",
    )
    (tmp_path / ".env.example").write_text(
        "The non-serving development and test allowance\n", encoding="utf-8"
    )
    (tmp_path / "README.md").write_text(
        'QS_PRIVILEGED_COMMAND=migrate QS_RUNTIME_DB_URL=""\n', encoding="utf-8"
    )
    # The production comment points at OPERATIONS.md, so a stale guide cannot pass.
    failures = failed_content_checks((step,), tmp_path, package="example")
    assert {failure.path for failure in failures} == {"OPERATIONS.md"}

    (tmp_path / "OPERATIONS.md").write_text(
        "DJANGO_SETTINGS_MODULE=example.settings.local "
        'QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL="" '
        "python manage.py createcachetable\n",
        encoding="utf-8",
    )
    wrong_settings = failed_content_checks((step,), tmp_path, package="example")
    assert {failure.path for failure in wrong_settings} == {"OPERATIONS.md"}

    (tmp_path / "OPERATIONS.md").write_text(
        "DJANGO_SETTINGS_MODULE=example.settings.production "
        'QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL=""\n'
        "python manage.py createcachetable\n",
        encoding="utf-8",
    )
    detached_command = failed_content_checks((step,), tmp_path, package="example")
    assert {failure.path for failure in detached_command} == {"OPERATIONS.md"}

    (tmp_path / "OPERATIONS.md").write_text(
        "DJANGO_SETTINGS_MODULE=example.settings.production "
        'QS_PRIVILEGED_COMMAND=createcachetable QS_RUNTIME_DB_URL="" '
        "python manage.py createcachetable\n",
        encoding="utf-8",
    )
    assert failed_content_checks((step,), tmp_path, package="example") == ()


def test_step_rejects_a_stale_present_social_page(tmp_path: Path) -> None:
    """Adopting base.html alone cannot certify the current social pages."""
    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa373-module-qs-settings-v2"
    )
    (tmp_path / "templates" / "social").mkdir(parents=True)
    (tmp_path / "templates" / "base.html").write_text(
        "settings.QS_SOCIAL_ENABLED\n", encoding="utf-8"
    )
    (tmp_path / "templates" / "index.html").write_text(
        "settings.QS_ORGS_MODE\n", encoding="utf-8"
    )
    (tmp_path / "templates" / "social" / "link_tree.html").write_text(
        "settings.QS_SOCIAL_ENABLED\n", encoding="utf-8"
    )
    stale_page = tmp_path / "templates" / "social" / "embeds.html"
    stale_page.write_text("settings.QUICKSCALE_SOCIAL_ENABLED\n", encoding="utf-8")

    failures = failed_content_checks((step,), tmp_path, package=None)

    assert [failure.path for failure in failures] == ["templates/social/embeds.html"]

    stale_page.unlink()
    assert failed_content_checks((step,), tmp_path, package=None) == ()

    stale_page.write_text("settings.QS_SOCIAL_ENABLED\n", encoding="utf-8")
    assert failed_content_checks((step,), tmp_path, package=None) == ()


def test_a_multi_target_check_names_each_failing_target(tmp_path: Path) -> None:
    """Every failing target is reported with its own path and reason."""
    (tmp_path / "first.py").write_text("old shape\n", encoding="utf-8")
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(path="first.py", contains="new shape"),
            ContentCheckTarget(path="missing.py", contains="new shape"),
        )
    )

    results = failed_content_checks(
        (_step(check=check),),
        tmp_path,
        package="example",
    )

    assert [(result.path, result.reason) for result in results] == [
        ("first.py", "target does not contain the declared text"),
        ("missing.py", "target is missing"),
    ]


def test_a_multi_target_check_applies_as_one_module_scope(tmp_path: Path) -> None:
    """requires_modules governs the whole check, not one target."""
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(path="tests/conftest.py", contains="lane"),
            ContentCheckTarget(path="Makefile", contains="test-tenant-isolation:"),
        ),
        requires_modules=("orgs",),
    )

    results = check_contract_content(
        _step(check=check),
        tmp_path,
        package="example",
        installed_modules=(),
    )

    assert len(results) == 1
    assert results[0].outcome == CHECK_NOT_APPLICABLE
    assert results[0].passed


def test_recorded_failures_report_only_adopted_manual_steps(tmp_path: Path) -> None:
    """Status reports a recorded step whose target regressed."""
    (tmp_path / "recorded.py").write_text("old shape\n", encoding="utf-8")
    (tmp_path / "behind.py").write_text("old shape\n", encoding="utf-8")
    steps = (
        _step(step_id="fixture-recorded", check=_check("recorded.py", contains="new")),
        _step(step_id="fixture-behind", check=_check("behind.py", contains="new")),
        _step(
            step_id="fixture-informational",
            step_class="informational",
            check=_check("missing.py", contains="x"),
        ),
        _step(
            step_id="fixture-other-module",
            check=_check("missing.py", contains="x", requires_modules=("billing",)),
        ),
    )

    failures = recorded_content_check_failures(
        steps,
        tmp_path,
        package="example",
        installed_modules=("orgs",),
        adopted_steps=(
            "fixture-recorded",
            "fixture-informational",
            "fixture-other-module",
        ),
    )

    assert [(failure.step_id, failure.path) for failure in failures] == [
        ("fixture-recorded", "recorded.py")
    ]


def test_recorded_failures_are_empty_when_every_target_still_verifies(
    tmp_path: Path,
) -> None:
    (tmp_path / "recorded.py").write_text("new shape\n", encoding="utf-8")
    steps = (
        _step(step_id="fixture-recorded", check=_check("recorded.py", contains="new")),
    )

    assert (
        recorded_content_check_failures(
            steps,
            tmp_path,
            package="example",
            adopted_steps=("fixture-recorded",),
        )
        == ()
    )


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ('">=0.90.0,<0.91.0"', "0.90.0"),
        ('"^0.89.0"', "0.89.0"),
        ('"~0.90"', "0.90.0"),
        ('"0.90.0"', "0.90.0"),
        ('">=0.89.0"', "0.89.0"),
        ('">=0.90.0,!=0.90.5,<0.91.0"', "0.90.0"),
        ('">=0.89.0,>0.90.0,<0.91.0"', "0.90.0"),
    ],
)
def test_declared_core_version_reads_the_lockstep_pin_floor(
    tmp_path: Path,
    spec: str,
    expected: str,
) -> None:
    _write_core_dependency(tmp_path, spec)

    assert declared_core_version(tmp_path) == expected


@pytest.mark.parametrize("spec", ['"<0.91.0"', '"*"', '"!=0.90.0"'])
def test_declared_core_version_rejects_a_floorless_pin(
    tmp_path: Path,
    spec: str,
) -> None:
    """An upper bound, wildcard, or exclusion proves no installed version."""
    _write_core_dependency(tmp_path, spec)

    assert declared_core_version(tmp_path) is None


def test_declared_core_version_pads_a_short_floor(tmp_path: Path) -> None:
    _write_core_dependency(tmp_path, '">=0.89"')

    assert declared_core_version(tmp_path) == "0.89.0"


def test_declared_core_version_reads_a_wheel_path(tmp_path: Path) -> None:
    _write_core_dependency(
        tmp_path,
        '{path = ".quickscale/wheels/quickscale_core-0.90.0-py3-none-any.whl"}',
    )

    assert declared_core_version(tmp_path) == "0.90.0"


def test_declared_core_version_reads_a_source_path(tmp_path: Path) -> None:
    version_file = (
        tmp_path
        / "vendor"
        / "quickscale_core"
        / "src"
        / "quickscale_core"
        / "version.py"
    )
    version_file.parent.mkdir(parents=True)
    version_file.write_text('__version__ = "0.90.1"\n', encoding="utf-8")
    _write_core_dependency(tmp_path, '{path = "vendor/quickscale_core"}')

    assert declared_core_version(tmp_path) == "0.90.1"


def test_declared_core_version_returns_none_without_a_readable_pin(
    tmp_path: Path,
) -> None:
    assert declared_core_version(tmp_path) is None

    (tmp_path / "pyproject.toml").write_text("not toml = [\n", encoding="utf-8")
    assert declared_core_version(tmp_path) is None

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nDjango = ">=6.0.8,<6.1.0"\n',
        encoding="utf-8",
    )
    assert declared_core_version(tmp_path) is None


def test_package_step_satisfied_requires_the_effective_pin_state(
    tmp_path: Path,
) -> None:
    _write_effective_pin_state(tmp_path)

    assert package_step_satisfied(_package_step(), tmp_path)
    assert not package_step_satisfied(_package_step(package_minimum="0.90.1"), tmp_path)
    assert not package_step_satisfied(_package_step(step_class="manual"), tmp_path)
    assert not package_step_satisfied(_package_step(package_minimum=None), tmp_path)


def test_satisfied_package_step_ids_ignores_other_classes(tmp_path: Path) -> None:
    """The pin proves package steps only; a project-file step stays out."""
    _write_effective_pin_state(tmp_path)
    steps = (
        _package_step(step_id="fixture-package"),
        _package_step(step_id="fixture-informational", step_class="informational"),
        _package_step(step_id="fixture-manual", step_class="manual"),
    )

    assert satisfied_package_step_ids(steps, tmp_path) == ("fixture-package",)


def test_package_proof_accepts_a_supported_upgrade_inside_declared_bounds(
    tmp_path: Path,
) -> None:
    """A lock/installed version above the declared floor proves the step."""
    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.89.0,<0.92.0"',
        declared_ui='">=0.89.0,<0.92.0"',
        lock_core="0.91.0",
        lock_ui="0.91.0",
        installed_core="0.91.0",
        installed_ui="0.91.0",
    )

    assert package_step_satisfied(_package_step(), tmp_path)
    assert package_step_proof_problems(_package_step(), tmp_path) == ()


def test_package_proof_rejects_a_downgraded_lock_and_install(tmp_path: Path) -> None:
    """A downgrade below package_minimum leaves the proof unsatisfied."""
    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.89.0,<0.92.0"',
        declared_ui='">=0.89.0,<0.92.0"',
        lock_core="0.89.0",
        lock_ui="0.91.0",
        installed_core="0.89.0",
        installed_ui="0.91.0",
    )

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any(
        "quickscale-core locked version 0.89.0 is below" in problem
        for problem in problems
    )
    assert any(
        "quickscale-core installed version 0.89.0 is below" in problem
        for problem in problems
    )


def test_package_proof_rejects_a_stale_install(tmp_path: Path) -> None:
    """Installed metadata behind the lock is a partial install."""
    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.89.0,<0.92.0"',
        declared_ui='">=0.89.0,<0.92.0"',
        installed_ui="0.89.0",
    )

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any("does not match locked version" in problem for problem in problems)


def test_package_proof_rejects_versions_outside_the_declared_bounds(
    tmp_path: Path,
) -> None:
    """A locked/installed mismatch with the declared bounds proves nothing."""
    _write_effective_pin_state(
        tmp_path,
        lock_core="0.91.0",
        installed_core="0.91.0",
    )

    # The declared bounds admit the step minimum, so a preflight may proceed
    # to sync; the recording proof still refuses the out-of-bounds versions.
    assert declared_package_step_satisfied(_package_step(), tmp_path)
    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert sum("outside the declared bounds" in problem for problem in problems) == 2


def test_declared_bounds_admit_a_step_before_the_sync_installs_it(
    tmp_path: Path,
) -> None:
    """Preflight admission uses declared bounds, never the stale lock."""
    _write_effective_pin_state(
        tmp_path,
        lock_core="0.89.0",
        lock_ui="0.89.0",
        installed_core="0.89.0",
        installed_ui="0.89.0",
    )

    assert declared_package_step_satisfied(_package_step(), tmp_path)
    assert not package_step_satisfied(_package_step(), tmp_path)


def test_package_proof_rejects_a_missing_lock(tmp_path: Path) -> None:
    """Without a resolved lock the effective versions cannot be verified."""
    _write_effective_pin_state(tmp_path, write_lock=False)

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any("poetry.lock is missing" in problem for problem in problems)


def test_package_proof_rejects_a_partial_lock(tmp_path: Path) -> None:
    """A lock resolving only one lockstep distribution proves nothing."""
    _write_effective_pin_state(tmp_path, lock_ui=None)

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any(
        "quickscale-ui has no resolved poetry.lock entry" in problem
        for problem in problems
    )


def test_package_proof_rejects_an_ambiguous_lock(tmp_path: Path) -> None:
    """Two resolved versions for one distribution prove nothing."""
    _write_effective_pin_state(tmp_path)
    (tmp_path / "poetry.lock").write_text(
        '[[package]]\nname = "quickscale-core"\nversion = "0.90.0"\n'
        '[[package]]\nname = "quickscale-core"\nversion = "0.90.1"\n'
        '[[package]]\nname = "quickscale-ui"\nversion = "0.90.0"\n',
        encoding="utf-8",
    )

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any("multiple poetry.lock versions" in problem for problem in problems)


def test_package_proof_rejects_a_missing_distribution(tmp_path: Path) -> None:
    """A partial install missing the UI distribution proves nothing."""
    _write_effective_pin_state(tmp_path, installed_ui=None)

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any("quickscale-ui is not installed" in problem for problem in problems)


def test_package_proof_rejects_a_missing_project_environment(tmp_path: Path) -> None:
    """Without a project environment the installed metadata cannot be read."""
    _write_effective_pin_state(tmp_path, write_venv=False)

    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any(
        "interpreter" in problem or "not installed" in problem for problem in problems
    )


def test_package_proof_honors_an_excluded_declared_version(tmp_path: Path) -> None:
    """A ``!=`` exclusion is a bound: satisfying versions prove, excluded do not."""
    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.90.0,!=0.90.5,<0.91.0"',
        declared_ui='">=0.90.0,!=0.90.5,<0.91.0"',
    )
    assert package_step_satisfied(_package_step(), tmp_path)

    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.90.0,!=0.90.5,<0.91.0"',
        declared_ui='">=0.90.0,!=0.90.5,<0.91.0"',
        lock_core="0.90.5",
        installed_core="0.90.5",
    )
    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any(
        "quickscale-core locked version 0.90.5 lies outside" in problem
        for problem in problems
    )


def test_toml_lockstep_honors_exclusions_in_the_shared_range(tmp_path: Path) -> None:
    """An excluded-only overlap is no overlap for the manual kit witness."""
    check = _check("pyproject.toml", toml_lockstep_dependency="quickscale-ui")
    step = _step(check=check, minimum="0.91.0")
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0,!=0.91.0"\n'
        'quickscale-ui = "==0.91.0"\n',
        encoding="utf-8",
    )
    failed = _result(step, tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "does not overlap" in failed.reason

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0,!=0.91.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    assert _result(step, tmp_path, package="example").outcome == CHECK_PASSED


def test_package_proof_rejects_a_missing_ui_declaration(tmp_path: Path) -> None:
    """Core-only declared bounds no longer prove a package step."""
    _write_effective_pin_state(tmp_path, declared_ui=None)

    assert not declared_package_step_satisfied(_package_step(), tmp_path)
    assert not package_step_satisfied(_package_step(), tmp_path)
    problems = package_step_proof_problems(_package_step(), tmp_path)
    assert any("declares no 'quickscale-ui'" in problem for problem in problems)

    # A pending dependency sync that will add the UI pin defers the
    # preflight question, but the recording proof still refuses today.
    assert declared_package_step_satisfied(
        _package_step(), tmp_path, pending_dependencies=("quickscale-ui",)
    )
    assert not declared_package_step_satisfied(
        _package_step(), tmp_path, pending_dependencies=("quickscale-core",)
    )


def test_recorded_package_proof_failures_report_only_adopted_package_steps(
    tmp_path: Path,
) -> None:
    """Status re-adjudicates a recorded package step that was downgraded."""
    _write_effective_pin_state(
        tmp_path,
        declared_core='">=0.89.0,<0.92.0"',
        declared_ui='">=0.89.0,<0.92.0"',
        lock_core="0.89.0",
        installed_core="0.89.0",
    )
    steps = (
        _package_step(step_id="fixture-recorded"),
        _package_step(step_id="fixture-unrecorded"),
        _package_step(step_id="fixture-manual", step_class="manual"),
    )

    failures = recorded_package_proof_failures(
        steps, tmp_path, adopted_steps=("fixture-recorded",)
    )

    assert [failure.step_id for failure in failures] == ["fixture-recorded"]
    assert failures[0].outcome == CHECK_FAILED
    assert "below package_minimum" in failures[0].reason

    _write_effective_pin_state(tmp_path)
    assert (
        recorded_package_proof_failures(
            steps, tmp_path, adopted_steps=("fixture-recorded",)
        )
        == ()
    )


def _write_env_name_targets(
    root: Path,
    *,
    make_test_env: str = "QS_TEST_ENV",
    vite_port: str = "QS_FRONTEND_HOST_PORT",
    base_template_origin: str = "QS_FRONTEND_ORIGIN",
    index_template_origin: str = "QS_FRONTEND_ORIGIN",
    frontend_port: str = "5173",
    frontend_origin: str = "http://localhost:5173",
) -> None:
    """Write every operator-interface target of the env-name adoption step."""
    (root / "tests").mkdir(exist_ok=True)
    (root / "templates").mkdir(exist_ok=True)
    (root / "frontend").mkdir(exist_ok=True)
    (root / ".env.example").write_text(
        "QS_RUNTIME_DB_URL=postgresql://runtime\n"
        f"QS_FRONTEND_HOST_PORT={frontend_port}\n",
        encoding="utf-8",
    )
    (root / "Dockerfile").write_text(
        "QS_NON_DB_COMMAND=collectstatic python manage.py collectstatic\n",
        encoding="utf-8",
    )
    (root / "docker-compose.yml").write_text(
        "QS_RUNTIME_DB_URL=postgresql://runtime:password@db/app\n"
        f"QS_FRONTEND_HOST_PORT={frontend_port}\n",
        encoding="utf-8",
    )
    (root / "tests" / "conftest.py").write_text(
        'TENANT_ISOLATION_REQUIRED_ENV_VAR = "QS_REQUIRE_TENANT_ISOLATION"\n',
        encoding="utf-8",
    )
    (root / "Makefile").write_text(
        ".PHONY: test test-backend $(QS_MODULE_PHONY)\n"
        "test-backend:\n"
        f"\t$({make_test_env}) poetry run pytest\n",
        encoding="utf-8",
    )
    template_line = (
        "<link href='{{ settings.__ORIGIN__|default:\"__DEFAULT__\" }}' />\n"
    ).replace("__DEFAULT__", frontend_origin)
    (root / "templates" / "base.html").write_text(
        template_line.replace("__ORIGIN__", base_template_origin), encoding="utf-8"
    )
    (root / "templates" / "index.html").write_text(
        template_line.replace("__ORIGIN__", index_template_origin), encoding="utf-8"
    )
    (root / "frontend" / "vite.config.ts").write_text(
        f"const port = environment.{vite_port}\n", encoding="utf-8"
    )


def test_env_name_adoption_requires_the_operator_consumers(tmp_path: Path) -> None:
    """A project that keeps old Makefile or frontend names cannot record."""
    from quickscale_core.manifest.loader import load_project_contract_vintage

    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "sa486-env-var-rename-v3"
    )

    _write_env_name_targets(tmp_path)
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    _write_env_name_targets(
        tmp_path, frontend_port="6200", frontend_origin="http://localhost:6200"
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    _write_env_name_targets(
        tmp_path,
        make_test_env="QUICKSCALE_TEST_ENV",
        vite_port="QUICKSCALE_FRONTEND_HOST_PORT",
        base_template_origin="QUICKSCALE_FRONTEND_ORIGIN",
    )
    failed = {
        result.path
        for result in check_contract_content(step, tmp_path, package="example")
        if result.outcome == CHECK_FAILED
    }
    assert failed == {
        "Makefile",
        "templates/base.html",
        "frontend/vite.config.ts",
    }


def test_adoption_requires_the_renamed_backups_wiring(
    tmp_path: Path,
) -> None:
    """A project still on QUICKSCALE_BACKUPS_* cannot record the step."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "sa372b-backups-qs-settings"
    )
    wiring = tmp_path / "example" / "settings" / "modules.py"
    wiring.parent.mkdir(parents=True)

    wiring.write_text(
        "MODULE_SETTINGS = {'QS_BACKUPS_ENABLED': True}\n", encoding="utf-8"
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(
            step, tmp_path, package="example", installed_modules=("backups",)
        )
    )

    wiring.write_text(
        "MODULE_SETTINGS = {'QUICKSCALE_BACKUPS_ENABLED': True}\n", encoding="utf-8"
    )
    assert any(
        result.outcome == CHECK_FAILED
        for result in check_contract_content(
            step, tmp_path, package="example", installed_modules=("backups",)
        )
    )

    assert all(
        result.outcome == CHECK_NOT_APPLICABLE
        for result in check_contract_content(step, tmp_path, package="example")
    )


def test_python_ast_contains_requires_executable_statements(tmp_path: Path) -> None:
    """List membership matches executable code; a comment cannot satisfy it."""
    (tmp_path / "settings.py").write_text(
        "from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE\n"
        'INSTALLED_APPS = [\n    "django.contrib.admin",\n    *KIT_APPS,\n]\n',
        encoding="utf-8",
    )
    check = _check("settings.py", python_ast_contains="INSTALLED_APPS = [*KIT_APPS]")
    result = _result(_step(check=check), tmp_path, package="example")
    assert result.outcome == CHECK_PASSED

    (tmp_path / "settings.py").write_text(
        "# INSTALLED_APPS = [*KIT_APPS]\n", encoding="utf-8"
    )
    failed = _result(_step(check=check), tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "does not contain the declared Python statements" in failed.reason


def test_python_ast_contains_matches_an_import_binding_subset(tmp_path: Path) -> None:
    """A declared import matches when its binding is among the target's."""
    (tmp_path / "settings.py").write_text(
        "from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE\n",
        encoding="utf-8",
    )
    passing = _check(
        "settings.py", python_ast_contains="from quickscale_ui.settings import KIT_APPS"
    )
    assert (
        _result(_step(check=passing), tmp_path, package="example").outcome
        == CHECK_PASSED
    )

    renamed = _check(
        "settings.py",
        python_ast_contains="from quickscale_ui.settings import KIT_APPS as APPS",
    )
    assert (
        _result(_step(check=renamed), tmp_path, package="example").outcome
        == CHECK_FAILED
    )


def test_python_ast_contains_rejects_invalid_python_target(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text("INSTALLED_APPS = [\n", encoding="utf-8")
    check = _check("settings.py", python_ast_contains="INSTALLED_APPS = []")
    failed = _result(_step(check=check), tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "not valid Python" in failed.reason


_FACADE_COMPOSE = "quickscale_core.runtime.settings.compose_rest_framework"


@pytest.mark.parametrize(
    "source",
    [
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import (\n"
        "    compose_rest_framework as compose_drf,\n"
        ")\n"
        "REST_FRAMEWORK = compose_drf({})\n",
        "import quickscale_core.runtime.settings as facade\n"
        "REST_FRAMEWORK = facade.compose_rest_framework({})\n",
        "import quickscale_core.runtime.settings\n"
        "REST_FRAMEWORK = quickscale_core.runtime.settings.compose_rest_framework({})\n",
        "from quickscale_core.runtime import settings\n"
        "REST_FRAMEWORK = settings.compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if DEBUG:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({}) if DEBUG else {}\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({}) and {}\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "class Config:\n"
        "    compose_rest_framework = build_default_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if [1]:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
    ],
)
def test_package_call_passes_on_a_live_facade_call(tmp_path: Path, source: str) -> None:
    """Every import form that binds the named facade symbol can call it live."""
    (tmp_path / "settings.py").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", package_call=_FACADE_COMPOSE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.reason == ""


@pytest.mark.parametrize(
    ("declared", "source"),
    [
        (
            "quickscale_ui.settings.KIT_APPS",
            "from quickscale_ui.settings import KIT_APPS\n"
            'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        ),
        (
            "quickscale_ui.settings.KIT_MIDDLEWARE",
            "from quickscale_ui.settings import KIT_MIDDLEWARE\n"
            "MIDDLEWARE = [*KIT_MIDDLEWARE]\n",
        ),
        (
            "quickscale_ui.settings.kit_csp_script_sources",
            "from quickscale_ui.settings import kit_csp_script_sources\n"
            "SCRIPT_SRC = [*kit_csp_script_sources()]\n",
        ),
    ],
)
def test_package_call_passes_on_a_live_kit_binding(
    tmp_path: Path, declared: str, source: str
) -> None:
    """A live binding of a kit settings symbol is verified package evidence."""
    (tmp_path / "settings.py").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", package_call=declared)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED


@pytest.mark.parametrize(
    "source",
    [
        "# REST_FRAMEWORK = compose_rest_framework({})\n",
        'NOTE = "REST_FRAMEWORK = compose_rest_framework({})"\n',
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if False:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "while False:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if not True:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "def build():\n"
        "    return compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "raise SystemExit\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from typing import TYPE_CHECKING\n"
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if TYPE_CHECKING:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "if TYPE_CHECKING:\n"
        "    from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({}) if False else {}\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = False and compose_rest_framework({})\n",
        "REST_FRAMEWORK = compose_rest_framework({})\n"
        "from quickscale_core.runtime.settings import compose_rest_framework\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if False and ENABLED:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if TYPE_CHECKING and ENABLED:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = True or compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if True or ENABLED:\n"
        "    REST_FRAMEWORK = {}\n"
        "else:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "if []:\n"
        "    REST_FRAMEWORK = compose_rest_framework({})\n",
    ],
)
def test_package_call_fails_without_a_live_statement(
    tmp_path: Path, source: str
) -> None:
    """Comments, strings, dead branches and unexecuted bodies prove nothing."""
    (tmp_path / "settings.py").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", package_call=_FACADE_COMPOSE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "no live call or binding" in result.reason


def test_package_call_fails_on_an_unrelated_import_and_raw_sequence(
    tmp_path: Path,
) -> None:
    """An imported name beside unrelated policy text is not a call."""
    check = _check("settings.py", package_call=_FACADE_COMPOSE)

    (tmp_path / "settings.py").write_text(
        "from quickscale_core.runtime.settings import JsonFormatter\n"
        'access_log_format = "%(m)s %(U)s"\n',
        encoding="utf-8",
    )
    unrelated = _result(_step(check=check), tmp_path, package="example")
    assert unrelated.outcome == CHECK_FAILED
    assert "no live call or binding" in unrelated.reason

    (tmp_path / "settings.py").write_text(
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        'REST_FRAMEWORK = {"EXCEPTION_HANDLER": "example.handler"}\n',
        encoding="utf-8",
    )
    raw = _result(_step(check=check), tmp_path, package="example")
    assert raw.outcome == CHECK_FAILED

    (tmp_path / "settings.py").write_text(
        'REST_FRAMEWORK = {"EXCEPTION_HANDLER": "example.handler"}\n',
        encoding="utf-8",
    )
    bare_raw = _result(_step(check=check), tmp_path, package="example")
    assert bare_raw.outcome == CHECK_FAILED

    (tmp_path / "settings.py").write_text(
        "from quickscale_core.runtime.settings import validated_proxy_settings\n"
        "validated_proxy_settings()\n",
        encoding="utf-8",
    )
    wrong_symbol = _result(_step(check=check), tmp_path, package="example")
    assert wrong_symbol.outcome == CHECK_FAILED

    (tmp_path / "settings.py").write_text(
        "def compose_rest_framework(contributed):\n"
        "    return contributed\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        encoding="utf-8",
    )
    local_definition = _result(_step(check=check), tmp_path, package="example")
    assert local_definition.outcome == CHECK_FAILED


def test_package_call_fails_closed_when_the_imported_name_is_rebound(
    tmp_path: Path,
) -> None:
    """A live store to the imported name makes its referent unverifiable."""
    (tmp_path / "settings.py").write_text(
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "compose_rest_framework = build_default_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        encoding="utf-8",
    )

    result = _result(
        _step(check=_check("settings.py", package_call=_FACADE_COMPOSE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "no live call or binding" in result.reason


@pytest.mark.parametrize(
    "source",
    [
        # A later definition rebinds the imported name itself.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "def compose_rest_framework(contributed):\n"
        "    return contributed\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "class compose_rest_framework:\n"
        "    pass\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        # An import under the same local name replaces the facade binding.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "import os as compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "import quickscale_core.runtime.settings as facade\n"
        "from example.other import thing as facade\n"
        "REST_FRAMEWORK = facade.compose_rest_framework({})\n",
        # A star import afterwards may shadow the imported name.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "from example.other import *\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        # A class-body import binds only in the class namespace.
        "class Config:\n"
        "    from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        # Match captures and except names rebind the imported name.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "match [1, 2]:\n"
        "    case [*compose_rest_framework]:\n"
        "        pass\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "match {'k': 1}:\n"
        "    case {'k': first, **compose_rest_framework}:\n"
        "        pass\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "try:\n"
        "    pass\n"
        "except Exception as compose_rest_framework:\n"
        "    pass\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        # Relative imports rebind the name without a facade path.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "from .other import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "from . import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        "import quickscale_core.runtime.settings as facade\n"
        "from .other import thing as facade\n"
        "REST_FRAMEWORK = facade.compose_rest_framework({})\n",
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "from .base import *\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
        # A global declared in a class body rebinds module scope.
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "class Config:\n"
        "    global compose_rest_framework\n"
        "    compose_rest_framework = other\n"
        "REST_FRAMEWORK = compose_rest_framework({})\n",
    ],
)
def test_package_call_fails_when_the_binding_is_shadowed(
    tmp_path: Path, source: str
) -> None:
    """Every live binding construct drops the facade binding it replaces."""
    (tmp_path / "settings.py").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("settings.py", package_call=_FACADE_COMPOSE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "no live call or binding" in result.reason


def test_package_call_template_verdict_without_django() -> None:
    """The template predicate runs in the Django-free generator runtime."""
    import subprocess
    import sys

    code = (
        "import sys\n"
        "class Blocker:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'django' or name.startswith('django.'):\n"
        "            raise ImportError('django blocked')\n"
        "        return None\n"
        "sys.meta_path.insert(0, Blocker())\n"
        "for mod in list(sys.modules):\n"
        "    if mod == 'django' or mod.startswith('django.'):\n"
        "        del sys.modules[mod]\n"
        "from quickscale_core.contracts._adoption_package_call import (\n"
        "    package_call_problem,\n"
        ")\n"
        "print(package_call_problem('{% qs_shell_head %}', 'qs_ui.qs_shell_head'))\n"
        "print(package_call_problem('{# {% qs_shell_head %} #}', 'qs_ui.qs_shell_head'))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "None",
        "target has no live 'qs_shell_head' tag invocation",
    ]


def test_package_call_fails_closed_on_invalid_python(tmp_path: Path) -> None:
    (tmp_path / "settings.py").write_text(
        "from quickscale_core.runtime.settings import compose_rest_framework\n"
        "REST_FRAMEWORK = compose_rest_framework({\n",
        encoding="utf-8",
    )

    result = _result(
        _step(check=_check("settings.py", package_call=_FACADE_COMPOSE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "not valid Python" in result.reason


@pytest.mark.parametrize(
    "source",
    [
        "{% load qs_ui %}\n{% qs_shell_head %}\n",
        "{% qs_shell_head %}\n",
        "{% load qs_ui %}{% qs_shell_head extra %}\n",
        "{# unclosed comment\n{% qs_shell_head %}\n",
    ],
)
def test_package_call_passes_on_a_live_qs_ui_tag(tmp_path: Path, source: str) -> None:
    """A parsed qs_ui invocation outside a comment is verified evidence."""
    (tmp_path / "base.html").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("base.html", package_call="qs_ui.qs_shell_head")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED
    assert result.reason == ""


@pytest.mark.parametrize(
    "source",
    [
        "{# {% qs_shell_head %} #}\n",
        "{% comment %}{% qs_shell_head %}{% endcomment %}\n",
        "{% verbatim %}{% qs_shell_head %}{% endverbatim %}\n",
        "qs_shell_head\n",
        "{% load qs_ui %}\n",
        "{% qs_other_tag %}\n",
        "{%- qs_shell_head -%}\n",
        "{% qs_shell_head\n%}\n",
    ],
)
def test_package_call_fails_without_a_live_qs_ui_tag(
    tmp_path: Path, source: str
) -> None:
    """Commented, verbatim and merely mentioned tags prove nothing."""
    (tmp_path / "base.html").write_text(source, encoding="utf-8")

    result = _result(
        _step(check=_check("base.html", package_call="qs_ui.qs_shell_head")),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "no live 'qs_shell_head' tag invocation" in result.reason


def test_package_call_declaration_loads_in_both_forms() -> None:
    """The single-target shorthand and the targets list carry the mode."""
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    shorthand = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-package-call",
                    "class": "manual",
                    "content_check": {
                        "path": "{package}/settings/base.py",
                        "package_call": _FACADE_COMPOSE,
                    },
                    "minimum": "0.91.0",
                    "title": "Adopt the facade call",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )
    shorthand_check = shorthand.steps[0].content_check
    assert shorthand_check is not None
    assert shorthand_check.targets[0].package_call == _FACADE_COMPOSE

    listed = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-package-call-listed",
                    "class": "manual",
                    "content_check": {
                        "targets": [
                            {
                                "path": "templates/base.html",
                                "package_call": "qs_ui.qs_shell_head",
                            }
                        ]
                    },
                    "minimum": "0.91.0",
                    "title": "Adopt the shell tag",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )
    listed_check = listed.steps[0].content_check
    assert listed_check is not None
    assert listed_check.targets[0].package_call == "qs_ui.qs_shell_head"


@pytest.mark.parametrize(
    "declared",
    [
        "",
        "compose_rest_framework",
        "os.system",
        "qs_ui.",
        "qs_ui.qs_shell_head.extra",
        "quickscale_core.runtime.settings.",
        "quickscale_core.runtime.settings.compose_rest_framework.extra",
        "quickscale_core.runtime.other.compose_rest_framework",
        42,
    ],
)
def test_package_call_malformed_declaration_is_refused(declared: object) -> None:
    """Only a facade symbol or a qs_ui tag is a declared package call."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError, match="package_call"):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-package-call-malformed",
                        "class": "manual",
                        "content_check": {
                            "path": "settings.py",
                            "package_call": declared,
                        },
                        "minimum": "0.91.0",
                        "title": "Adopt the facade call",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


def test_package_call_beside_another_mode_is_refused() -> None:
    """Exactly one mode per target: package_call cannot sit beside contains."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError, match="exactly one"):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-package-call-mixed",
                        "class": "manual",
                        "content_check": {
                            "path": "settings.py",
                            "contains": "compose_rest_framework(",
                            "package_call": _FACADE_COMPOSE,
                        },
                        "minimum": "0.91.0",
                        "title": "Adopt the facade call",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


_REGION_TITLE = "frontend build output"
_REGION_LINE = "COPY --from=frontend-builder /app/static/frontend /app/static/frontend"


def _region_source(
    body: str,
    *,
    before: str = "",
    after: str = "",
    title: str = _REGION_TITLE,
    indent: str = "",
) -> str:
    return (
        f"{before}"
        f"{indent}# QuickScale {title} (managed)\n"
        f"{body}"
        f"{indent}# End QuickScale {title}\n"
        f"{after}"
    )


def _region_check(**kwargs: str) -> ContractContentCheck:
    return _check(
        "Dockerfile",
        managed_region=kwargs.get("title", _REGION_TITLE),
        managed_region_contains=kwargs.get("expected", _REGION_LINE),
    )


@pytest.mark.parametrize(
    "source",
    [
        _region_source(f"{_REGION_LINE}\n"),
        _region_source(
            f"# rationale\n{_REGION_LINE}\nanother body line\n",
            before="FROM python:3.14\n",
            after="CMD custom\n",
        ),
        _region_source(
            f"  {_REGION_LINE}\n",
            indent="  ",
        ),
        _region_source(f"{_REGION_LINE}\n", before="# custom heading\n"),
    ],
)
def test_managed_region_passes_on_the_correct_body(tmp_path: Path, source: str) -> None:
    """A live obligation line inside the pair passes; surrounding code is free."""
    (tmp_path / "Dockerfile").write_text(source, encoding="utf-8")

    result = _result(_step(check=_region_check()), tmp_path, package="example")

    assert result.outcome == CHECK_PASSED
    assert result.reason == ""


def test_managed_region_passes_on_crlf_and_multiline_obligations(
    tmp_path: Path,
) -> None:
    """CRLF endings and several declared lines verify like their LF forms."""
    source = _region_source("first obligation\nsecond obligation\n").replace(
        "\n", "\r\n"
    )
    (tmp_path / "Dockerfile").write_bytes(source.encode("utf-8"))
    check = _check(
        "Dockerfile",
        managed_region=_REGION_TITLE,
        managed_region_contains="first obligation\nsecond obligation",
    )

    result = _result(_step(check=check), tmp_path, package="example")

    assert result.outcome == CHECK_PASSED


@pytest.mark.parametrize(
    "source",
    [
        _region_source(f"# {_REGION_LINE}\n"),
        _region_source(
            "# rationale only\n",
            before=f"{_REGION_LINE}\n",
        ),
        _region_source(
            "some other live line\n",
            after=f"{_REGION_LINE}\n",
        ),
        f"{_REGION_LINE}\n",
    ],
)
def test_managed_region_fails_unless_the_obligation_is_live_inside(
    tmp_path: Path, source: str
) -> None:
    """Commented, outside-marker and unmarked snippets prove nothing."""
    (tmp_path / "Dockerfile").write_text(source, encoding="utf-8")

    result = _result(_step(check=_region_check()), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert result.contains is None
    assert result.contains_any == ()


@pytest.mark.parametrize(
    "source",
    [
        f"# QuickScale {_REGION_TITLE} (managed)\n{_REGION_LINE}\n",
        f"# End QuickScale {_REGION_TITLE}\n{_REGION_LINE}\n",
        _region_source(f"{_REGION_LINE}\n")
        + f"# QuickScale {_REGION_TITLE} (managed)\n",
        f"# End QuickScale {_REGION_TITLE}\n{_REGION_LINE}\n"
        f"# QuickScale {_REGION_TITLE} (managed)\n",
        _region_source(f"{_REGION_LINE}\n", title="other region"),
    ],
)
def test_managed_region_fails_closed_on_a_malformed_pair(
    tmp_path: Path, source: str
) -> None:
    """Half, duplicate, out-of-order and wrong-title pairs fail closed."""
    (tmp_path / "Dockerfile").write_text(source, encoding="utf-8")

    result = _result(_step(check=_region_check()), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED


def test_managed_region_markers_match_the_generator_pair() -> None:
    """The predicate copy of the marker format cannot drift from the generator."""
    from quickscale_core.contracts._adoption_modes import managed_region_markers
    from quickscale_core.generator.project_blocks import REGIONS

    for region in REGIONS:
        assert managed_region_markers(region.title) == (
            region.start_marker,
            region.end_marker,
        )


def test_managed_region_bare_cr_does_not_uncomment_a_command(tmp_path: Path) -> None:
    """A bare CR is not a line separator, so a commented command stays commented."""
    (tmp_path / "Dockerfile").write_bytes(
        _region_source(f"# disabled\r{_REGION_LINE}\n").encode("utf-8")
    )

    result = _result(_step(check=_region_check()), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED


def test_managed_region_fails_when_one_declared_line_is_commented(
    tmp_path: Path,
) -> None:
    """Every declared line must be live; one commented line fails the target."""
    (tmp_path / "Dockerfile").write_text(
        _region_source("first obligation\n# second obligation\n"),
        encoding="utf-8",
    )
    check = _check(
        "Dockerfile",
        managed_region=_REGION_TITLE,
        managed_region_contains="first obligation\nsecond obligation",
    )

    result = _result(_step(check=check), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert "second obligation" in result.reason


def test_managed_region_contains_resolves_the_package_placeholder(
    tmp_path: Path,
) -> None:
    """The expected text expands ``{package}`` like a ``contains`` target."""
    (tmp_path / "Dockerfile").write_text(
        _region_source("run example check\n"), encoding="utf-8"
    )
    check = _check(
        "Dockerfile",
        managed_region=_REGION_TITLE,
        managed_region_contains="run {package} check",
    )

    passing = _result(_step(check=check), tmp_path, package="example")
    assert passing.outcome == CHECK_PASSED

    unresolvable = _result(_step(check=check), tmp_path, package=None)
    assert unresolvable.outcome == CHECK_FAILED
    assert "cannot be resolved" in unresolvable.reason


def test_managed_region_lone_half_fails_closed(tmp_path: Path) -> None:
    """A directly constructed half declaration never passes by fall-through."""
    (tmp_path / "Dockerfile").write_text(
        _region_source(f"{_REGION_LINE}\n"), encoding="utf-8"
    )
    check = _check("Dockerfile", managed_region=_REGION_TITLE)

    result = _result(_step(check=check), tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert "declared together" in result.reason


def test_managed_region_on_a_module_target_is_not_sealed_adjudicated(
    tmp_path: Path,
) -> None:
    """A modal region target under ``modules/`` keeps its region reading."""
    target = tmp_path / "modules" / "synthetic" / "notes.txt"
    target.parent.mkdir(parents=True)
    target.write_text(_region_source("region obligation\n"), encoding="utf-8")
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="modules/synthetic/notes.txt",
                managed_region=_REGION_TITLE,
                managed_region_contains="region obligation",
            ),
        ),
        requires_modules=(_SEALED_MODULE,),
    )

    result = _sealed_result(_step(check=check), tmp_path, provider=None)

    assert result.outcome == CHECK_PASSED


def test_contains_keeps_its_whole_file_reading_on_a_region_file(
    tmp_path: Path,
) -> None:
    """Historical text forms are not retroactively confined to a region body."""
    (tmp_path / "Dockerfile").write_text(
        _region_source(
            "# rationale only\n",
            before=f"{_REGION_LINE}\n",
        ),
        encoding="utf-8",
    )

    result = _result(
        _step(check=_check("Dockerfile", contains=_REGION_LINE)),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_PASSED


def test_managed_region_absent_optional_target_is_not_applicable(
    tmp_path: Path,
) -> None:
    """Optionality skips an absent region target like every other mode."""
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="Dockerfile",
                managed_region=_REGION_TITLE,
                managed_region_contains=_REGION_LINE,
                optional=True,
            ),
        )
    )

    result = _result(_step(check=check), tmp_path, package="example")

    assert result.outcome == CHECK_NOT_APPLICABLE
    assert result.passed


def test_managed_region_declaration_loads_in_both_forms() -> None:
    """The single-target shorthand and the targets list carry the pair."""
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    shorthand = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-managed-region",
                    "class": "manual",
                    "content_check": {
                        "path": "Dockerfile",
                        "managed_region": _REGION_TITLE,
                        "managed_region_contains": _REGION_LINE,
                    },
                    "minimum": "0.91.0",
                    "title": "Adopt the region",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )
    shorthand_check = shorthand.steps[0].content_check
    assert shorthand_check is not None
    assert shorthand_check.targets[0].managed_region == _REGION_TITLE
    assert shorthand_check.targets[0].managed_region_contains == _REGION_LINE

    listed = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-managed-region-listed",
                    "class": "manual",
                    "content_check": {
                        "targets": [
                            {
                                "path": "Dockerfile",
                                "managed_region": _REGION_TITLE,
                                "managed_region_contains": _REGION_LINE,
                            }
                        ]
                    },
                    "minimum": "0.91.0",
                    "title": "Adopt the region",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )
    listed_check = listed.steps[0].content_check
    assert listed_check is not None
    assert listed_check.targets[0].managed_region == _REGION_TITLE
    assert listed_check.targets[0].managed_region_contains == _REGION_LINE


def test_managed_region_declaration_with_a_bare_cr_loads() -> None:
    """A bare CR inside the declared text is one live line, not a comment split."""
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    declaration = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-managed-region-bare-cr",
                    "class": "manual",
                    "content_check": {
                        "path": "Dockerfile",
                        "managed_region": _REGION_TITLE,
                        "managed_region_contains": f"live\r# {_REGION_LINE}",
                    },
                    "minimum": "0.91.0",
                    "title": "Adopt the region",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )

    check = declaration.steps[0].content_check
    assert check is not None
    assert check.targets[0].managed_region_contains == f"live\r# {_REGION_LINE}"


@pytest.mark.parametrize(
    "extra",
    [
        {"managed_region": _REGION_TITLE},
        {"managed_region_contains": _REGION_LINE},
        {"managed_region": "", "managed_region_contains": _REGION_LINE},
        {"managed_region": " padded ", "managed_region_contains": _REGION_LINE},
        {"managed_region": "two\nlines", "managed_region_contains": _REGION_LINE},
        {"managed_region": _REGION_TITLE, "managed_region_contains": ""},
        {"managed_region": _REGION_TITLE, "managed_region_contains": "\n\n"},
        {
            "managed_region": _REGION_TITLE,
            "managed_region_contains": "# rationale\nlive obligation",
        },
        {"managed_region": 42, "managed_region_contains": _REGION_LINE},
        {"managed_region": _REGION_TITLE, "managed_region_contains": 42},
    ],
)
def test_managed_region_malformed_declaration_is_refused(extra: dict) -> None:
    """The pair must be declared together with usable title and text."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError, match="managed_region"):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-managed-region-malformed",
                        "class": "manual",
                        "content_check": {"path": "Dockerfile", **extra},
                        "minimum": "0.91.0",
                        "title": "Adopt the region",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


def test_managed_region_beside_another_mode_is_refused() -> None:
    """Exactly one mode per target: the region pair cannot sit beside contains."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError, match="exactly one"):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-managed-region-mixed",
                        "class": "manual",
                        "content_check": {
                            "path": "Dockerfile",
                            "contains": _REGION_LINE,
                            "managed_region": _REGION_TITLE,
                            "managed_region_contains": _REGION_LINE,
                        },
                        "minimum": "0.91.0",
                        "title": "Adopt the region",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


def test_managed_region_mixed_with_a_targets_list_is_refused() -> None:
    """The shorthand region keys cannot sit beside a targets list."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-managed-region-shorthand-mixed",
                        "class": "manual",
                        "content_check": {
                            "targets": [
                                {
                                    "path": "Dockerfile",
                                    "managed_region": _REGION_TITLE,
                                    "managed_region_contains": _REGION_LINE,
                                }
                            ],
                            "managed_region": _REGION_TITLE,
                        },
                        "minimum": "0.91.0",
                        "title": "Adopt the region",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


def test_finalizer_behavior_witness_rejects_the_stale_loop_even_with_comment(
    tmp_path: Path,
) -> None:
    """The declared finalizer step witnesses order, not a comment or stale code."""
    declaration = load_project_contract_vintage()
    step = next(
        step
        for step in declaration.steps
        if step.id == "orgs-restore-finalizer-chain-order"
    )
    target = tmp_path / "modules/orgs/src/quickscale_modules_orgs/_restore_lease.py"
    target.parent.mkdir(parents=True)
    repo_source = (
        Path(__file__).parents[2]
        / "quickscale_modules/orgs/src/quickscale_modules_orgs/_restore_lease.py"
    ).read_text(encoding="utf-8")
    target.write_text(repo_source, encoding="utf-8")
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(
            step, tmp_path, package="example", installed_modules=("orgs",)
        )
    )

    target.write_text(
        repo_source.replace(
            "    # The shared predicate runs before the resolved-row deletion; equal starts refuse.\n",
            "",
        ),
        encoding="utf-8",
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(
            step, tmp_path, package="example", installed_modules=("orgs",)
        )
    )

    target.write_text(
        "def _retire_attempts():\n"
        "    # The shared predicate runs before the resolved-row deletion; equal starts refuse.\n"
        "    for row in prior:\n"
        "        if row[3] in RESOLVED_RESTORE_ATTEMPT_OUTCOMES:\n"
        "            delete_ids.append(row[0])\n"
        "            continue\n"
        "        problem = _supersede_problem(\n"
        "            started_at=row[1], finished_at=row[2], outcome=row[3],\n"
        "            cross_database=row[5], retry_started_at=current[1],\n"
        "        )\n"
        "        if problem is not None:\n"
        "            raise PurgeAuthorityError(problem)\n",
        encoding="utf-8",
    )
    failed = check_contract_content(
        step, tmp_path, package="example", installed_modules=("orgs",)
    )
    assert [result.outcome for result in failed] == [CHECK_FAILED]
    assert "does not contain the declared Python statements" in failed[0].reason


def test_toml_dependency_reads_the_poetry_table(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-ui = ">=0.91.0,<0.92.0"\n'
        '[tool.poetry.group.dev.dependencies]\npytest = "^9.1.1"\n',
        encoding="utf-8",
    )
    check = _check("pyproject.toml", toml_dependency="quickscale-ui")
    assert (
        _result(_step(check=check), tmp_path, package="example").outcome == CHECK_PASSED
    )

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\n# quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    failed = _result(_step(check=check), tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "does not declare" in failed.reason

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-ui = {path = "../quickscale_ui"}\n',
        encoding="utf-8",
    )
    assert (
        _result(_step(check=check), tmp_path, package="example").outcome == CHECK_PASSED
    )

    (tmp_path / "pyproject.toml").write_text("not toml = [\n", encoding="utf-8")
    assert (
        "not valid TOML"
        in _result(_step(check=check), tmp_path, package="example").reason
    )


def test_toml_lockstep_dependency_requires_overlapping_declared_ranges(
    tmp_path: Path,
) -> None:
    """Declared core and UI pins must overlap and admit the step release."""
    check = _check("pyproject.toml", toml_lockstep_dependency="quickscale-ui")
    step = _step(check=check, minimum="0.91.0")
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    assert _result(step, tmp_path, package="example").outcome == CHECK_PASSED

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )
    failed = _result(step, tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "does not overlap" in failed.reason
    assert failed.toml_dependency == "quickscale-ui"

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.90.0,<0.91.0"\n'
        'quickscale-ui = ">=0.90.0,<0.91.0"\n',
        encoding="utf-8",
    )
    stale = _result(step, tmp_path, package="example")
    assert stale.outcome == CHECK_FAILED
    assert "do not admit the required release" in stale.reason

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.92.0,<0.93.0"\n'
        'quickscale-ui = ">=0.92.0,<0.93.0"\n',
        encoding="utf-8",
    )
    assert _result(step, tmp_path, package="example").outcome == CHECK_PASSED

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = {path = ".quickscale/wheels/quickscale_core-0.91.0-py3-none-any.whl"}\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    assert _result(step, tmp_path, package="example").outcome == CHECK_PASSED

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    missing_core = _result(step, tmp_path, package="example")
    assert missing_core.outcome == CHECK_FAILED
    assert "no 'quickscale-core' lockstep dependency" in missing_core.reason

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = "*"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    unbounded = _result(step, tmp_path, package="example")
    assert unbounded.outcome == CHECK_FAILED
    assert "unbounded" in unbounded.reason


def test_manifest_dependency_uses_the_manifest_loader(tmp_path: Path) -> None:
    target = tmp_path / "modules" / "auth" / "module.yml"
    target.parent.mkdir(parents=True)
    target.write_text(
        'name: auth\nversion: "0.91.0"\ndependencies:\n  - quickscale-ui\n',
        encoding="utf-8",
    )
    check = _check("modules/auth/module.yml", manifest_dependency="quickscale-ui")
    assert (
        _result(_step(check=check), tmp_path, package="example").outcome == CHECK_PASSED
    )

    target.write_text(
        'name: auth\nversion: "0.91.0"\n# quickscale-ui\n', encoding="utf-8"
    )
    failed = _result(_step(check=check), tmp_path, package="example")
    assert failed.outcome == CHECK_FAILED
    assert "does not declare" in failed.reason


_SEALED_MODULE = "synthetic"
_SEALED_PATH = "modules/synthetic/pyproject.toml"
_SEALED_SEAL_PYPROJECT = (
    '[tool.poetry.dependencies]\nquickscale-core = {path = "../../quickscale_core"}\n'
)
_SEALED_INSTALLED_PYPROJECT = (
    '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n'
)
_SEALED_SERVICES = b"def renamed_helper():\n    return 1\n"


def _sealed_step(
    *,
    requires_modules: tuple[str, ...] = (_SEALED_MODULE,),
    optional: bool = False,
    minimum: str = "0.91.0",
    path: str = _SEALED_PATH,
) -> ProjectContractStep:
    """Build a synthetic sealed-module step (no text mode on the target)."""
    return _step(
        step_id="fixture-sealed-module",
        minimum=minimum,
        check=ContractContentCheck(
            targets=(ContentCheckTarget(path=path, optional=optional),),
            requires_modules=requires_modules,
        ),
    )


def _sealed_provider(
    project_path: Path,
    *,
    receipt_version: str = "0.91.0",
    installed_services: bytes = _SEALED_SERVICES,
    installed_pyproject: str = _SEALED_INSTALLED_PYPROJECT,
) -> Callable[[str, str], SealedInstallationProof]:
    """Bind the real core proof to synthetic seal/installed tree evidence."""
    seal_entries = {
        "pyproject.toml": ("100644", "seal-pyproject"),
        "services.py": ("100644", "seal-services"),
    }
    installed_entries = {
        "pyproject.toml": ("100644", "installed-pyproject"),
        "services.py": ("100644", "installed-services"),
    }
    blobs = {
        "seal-pyproject": _SEALED_SEAL_PYPROJECT.encode(),
        "installed-pyproject": installed_pyproject.encode(),
        "seal-services": _SEALED_SERVICES,
        "installed-services": installed_services,
    }

    def prove(module: str, minimum_version: str) -> SealedInstallationProof:
        return prove_sealed_installation(
            module=module,
            receipt_version=receipt_version,
            receipt_commit_sha="c" * 40,
            receipt_branch=f"splits/{module}-module",
            canonical_branch=f"splits/{module}-module",
            seal_entries_provider=lambda: dict(seal_entries),
            worktree_side_provider=lambda: SealedTreeSide(
                "present", dict(installed_entries)
            ),
            staged_side_provider=lambda: SealedTreeSide(
                "present", dict(installed_entries)
            ),
            install_evidence_provider=lambda: (None, {}),
            ignored_paths_provider=lambda: (),
            read_blob=blobs.get,
            project_path=project_path,
            minimum_version=minimum_version,
        )

    return prove


def _sealed_result(
    step: ProjectContractStep,
    project_path: Path,
    *,
    provider: Callable[[str, str], SealedInstallationProof] | None,
    installed_modules: tuple[str, ...] = (_SEALED_MODULE,),
) -> ContentCheckResult:
    return check_contract_content(
        step,
        project_path,
        package="example",
        installed_modules=installed_modules,
        sealed_proof_provider=provider,
    )[0]


def test_sealed_module_target_passes_on_a_proven_seal(tmp_path: Path) -> None:
    """A proven seal at the step minimum satisfies the modaless target."""
    seen: list[tuple[str, str]] = []

    def prove(module: str, minimum_version: str) -> SealedInstallationProof:
        seen.append((module, minimum_version))
        return SealedInstallationProof(module, True)

    result = _sealed_result(_sealed_step(), tmp_path, provider=prove)

    assert result.outcome == CHECK_PASSED
    assert seen == [(_SEALED_MODULE, "0.91.0")]


def test_sealed_module_proves_unchanged_tree_on_lf_and_crlf(tmp_path: Path) -> None:
    """The real seal proof passes a renamed helper on LF and CRLF trees.

    The named target file is absent from the project tree: the sealed
    tree, not the target text, is the evidence.
    """
    for installed_services in (
        _SEALED_SERVICES,
        _SEALED_SERVICES.replace(b"\n", b"\r\n"),
    ):
        result = _sealed_result(
            _sealed_step(),
            tmp_path,
            provider=_sealed_provider(tmp_path, installed_services=installed_services),
        )
        assert result.outcome == CHECK_PASSED


def test_sealed_module_rejects_a_stale_embed(tmp_path: Path) -> None:
    """One reverted string inside the module diverges from the seal."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=_sealed_provider(
            tmp_path,
            installed_services=b"def renamed_helper():\n    return 2\n",
        ),
    )

    assert result.outcome == CHECK_FAILED
    assert "modules/synthetic/services.py" in result.reason


def test_sealed_module_rejects_an_unknown_exception(tmp_path: Path) -> None:
    """A pin edit outside the closed managed exceptions diverges."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=_sealed_provider(
            tmp_path,
            installed_pyproject=(
                '[tool.poetry.dependencies]\nquickscale-core = ">=0.90.0,<0.91.0"\n'
            ),
        ),
    )

    assert result.outcome == CHECK_FAILED
    assert "modules/synthetic/pyproject.toml" in result.reason


def test_sealed_module_rejects_an_older_intact_seal(tmp_path: Path) -> None:
    """A genuine older seal never credits the newer obligation minimum."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=_sealed_provider(tmp_path, receipt_version="0.90.0"),
    )

    assert result.outcome == CHECK_FAILED
    assert "older than" in result.reason


def test_sealed_module_rejects_a_wrong_module_scope(tmp_path: Path) -> None:
    """Requires must name exactly the target module, nothing else."""
    for requires_modules, installed in (
        ((), (_SEALED_MODULE,)),
        (("other",), (_SEALED_MODULE, "other")),
        ((_SEALED_MODULE, "other"), (_SEALED_MODULE, "other")),
    ):
        result = _sealed_result(
            _sealed_step(requires_modules=requires_modules),
            tmp_path,
            provider=lambda module, minimum: SealedInstallationProof(module, True),
            installed_modules=installed,
        )
        assert result.outcome == CHECK_FAILED
        assert "requires exactly module 'synthetic'" in result.reason


def test_sealed_module_wrong_scope_fails_when_the_other_module_is_absent(
    tmp_path: Path,
) -> None:
    """Shape refusal precedes applicability: an absent scope is no excuse."""
    result = _sealed_result(
        _sealed_step(requires_modules=("other",)),
        tmp_path,
        provider=lambda module, minimum: SealedInstallationProof(module, True),
        installed_modules=(_SEALED_MODULE,),
    )

    assert result.outcome == CHECK_FAILED
    assert "requires exactly module 'synthetic'" in result.reason


def test_sealed_module_optional_fails_when_the_module_is_absent(
    tmp_path: Path,
) -> None:
    """An optional sealed target fails even with no module installed."""
    result = _sealed_result(
        _sealed_step(optional=True),
        tmp_path,
        provider=lambda module, minimum: SealedInstallationProof(module, True),
        installed_modules=(),
    )

    assert result.outcome == CHECK_FAILED
    assert "must not be optional" in result.reason


def test_sealed_module_well_formed_absent_module_is_not_applicable(
    tmp_path: Path,
) -> None:
    """A well-formed sealed step stays inapplicable until its module installs."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=None,
        installed_modules=(),
    )

    assert result.outcome == CHECK_NOT_APPLICABLE
    assert result.passed


def test_sealed_module_wrappers_forward_the_proof_provider(
    tmp_path: Path,
) -> None:
    """Manual, failed and adopted recheck paths all forward the provider."""
    step = _sealed_step()
    provider = _sealed_provider(tmp_path)

    manual = check_manual_step_contents(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
        sealed_proof_provider=provider,
    )
    assert [result.outcome for result in manual] == [CHECK_PASSED]
    assert (
        failed_content_checks(
            (step,),
            tmp_path,
            package="example",
            installed_modules=(_SEALED_MODULE,),
            sealed_proof_provider=provider,
        )
        == ()
    )

    adopted = check_manual_step_contents(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
        sealed_proof_provider=provider,
    )
    assert [result.outcome for result in adopted] == [CHECK_PASSED]

    # Without a provider every wrapper path fails closed.
    assert (
        failed_content_checks(
            (step,),
            tmp_path,
            package="example",
            installed_modules=(_SEALED_MODULE,),
        )[0].outcome
        == CHECK_FAILED
    )
    adopted_without_provider = check_manual_step_contents(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
    )
    assert [result.outcome for result in adopted_without_provider] == [CHECK_FAILED]


def test_sealed_module_malformed_shape_fails_on_the_adopted_path(
    tmp_path: Path,
) -> None:
    """Adopted recheck shape-fails even with empty requires and absent module."""
    step = _sealed_step(requires_modules=(), optional=True)

    failures = failed_content_checks(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
    )

    assert [(failure.outcome, failure.reason) for failure in failures] == [
        (CHECK_FAILED, "sealed_module target must not be optional")
    ]


def test_sealed_module_malformed_shape_keeps_sibling_target_failures(
    tmp_path: Path,
) -> None:
    """An applicable malformed sealed target never hides sibling failures."""
    (tmp_path / "notes.txt").write_text("unrelated prose\n", encoding="utf-8")
    step = _step(
        step_id="fixture-sealed-module",
        minimum="0.91.0",
        check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/synthetic/pyproject.toml", optional=True
                ),
                ContentCheckTarget(path="notes.txt", contains="required marker"),
            ),
            requires_modules=(_SEALED_MODULE,),
        ),
    )

    failures = failed_content_checks(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
    )

    assert [(failure.path, failure.outcome) for failure in failures] == [
        ("modules/synthetic/pyproject.toml", CHECK_FAILED),
        ("notes.txt", CHECK_FAILED),
    ]


def test_sealed_module_malformed_shape_keeps_siblings_on_the_adopted_path(
    tmp_path: Path,
) -> None:
    """Adopted recheck returns the shape failure and every sibling failure."""
    (tmp_path / "notes.txt").write_text("unrelated prose\n", encoding="utf-8")
    step = _step(
        step_id="fixture-sealed-module",
        minimum="0.91.0",
        check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/synthetic/pyproject.toml", optional=True
                ),
                ContentCheckTarget(path="notes.txt", contains="required marker"),
            ),
            requires_modules=(_SEALED_MODULE,),
        ),
    )

    failures = failed_content_checks(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
        adopted_steps=(step.id,),
        include_adopted_module_checks=True,
    )

    assert [(failure.path, failure.outcome) for failure in failures] == [
        ("modules/synthetic/pyproject.toml", CHECK_FAILED),
        ("notes.txt", CHECK_FAILED),
    ]


def test_sealed_module_rejects_a_proof_for_another_module(tmp_path: Path) -> None:
    """A proof naming a different module never settles this target."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=lambda module, minimum: SealedInstallationProof("other", True),
    )

    assert result.outcome == CHECK_FAILED
    assert "covers module 'other'" in result.reason


def test_sealed_module_rejects_an_optional_target(tmp_path: Path) -> None:
    """Optionality cannot excuse a changed module's sealed coverage."""
    seen: list[str] = []

    def prove(module: str, minimum_version: str) -> SealedInstallationProof:
        seen.append(module)
        return SealedInstallationProof(module, True)

    result = _sealed_result(_sealed_step(optional=True), tmp_path, provider=prove)

    assert result.outcome == CHECK_FAILED
    assert "must not be optional" in result.reason
    assert seen == []


def test_sealed_module_fails_closed_without_a_proof_provider(
    tmp_path: Path,
) -> None:
    """No provider means no seal evidence, never a text-mode pass."""
    result = _sealed_result(_sealed_step(), tmp_path, provider=None)

    assert result.outcome == CHECK_FAILED
    assert "proof is unavailable" in result.reason


def test_sealed_module_fails_closed_when_the_proof_cannot_be_read(
    tmp_path: Path,
) -> None:
    """A local read failure in the proof stays a failed check, not a raise."""

    def prove(module: str, minimum_version: str) -> SealedInstallationProof:
        raise OSError("seal evidence unreadable")

    result = _sealed_result(_sealed_step(), tmp_path, provider=prove)

    assert result.outcome == CHECK_FAILED
    assert "proof could not be read" in result.reason


def test_sealed_module_failure_carries_divergent_paths(tmp_path: Path) -> None:
    """An unproven verdict keeps the proof's divergent paths as guidance."""
    result = _sealed_result(
        _sealed_step(),
        tmp_path,
        provider=lambda module, minimum: SealedInstallationProof(
            module,
            False,
            divergent_paths=("modules/synthetic/services.py",),
            reason="the installed module tree diverges from the sealed tree",
        ),
    )

    assert result.outcome == CHECK_FAILED
    assert "modules/synthetic/services.py" in result.reason


def test_sealed_module_recorded_failures_use_the_provider(
    tmp_path: Path,
) -> None:
    """Recorded sealed steps re-verify through the same provider seam."""
    step = _sealed_step()
    assert (
        recorded_content_check_failures(
            (step,),
            tmp_path,
            package="example",
            installed_modules=(_SEALED_MODULE,),
            adopted_steps=(step.id,),
            sealed_proof_provider=_sealed_provider(tmp_path),
        )
        == ()
    )

    failures = recorded_content_check_failures(
        (step,),
        tmp_path,
        package="example",
        installed_modules=(_SEALED_MODULE,),
        adopted_steps=(step.id,),
    )
    assert [failure.outcome for failure in failures] == [CHECK_FAILED]


def test_module_target_with_a_text_mode_keeps_its_reading(
    tmp_path: Path,
) -> None:
    """A declared text mode on a module target is not a sealed target."""
    target = tmp_path / "modules" / "synthetic" / "module.yml"
    target.parent.mkdir(parents=True)
    target.write_text("kit declarations\n", encoding="utf-8")
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(path="modules/synthetic/module.yml", contains="kit"),
        ),
        requires_modules=(_SEALED_MODULE,),
    )

    result = _sealed_result(_step(check=check), tmp_path, provider=None)

    assert result.outcome == CHECK_PASSED


def test_kit_behavior_witness_covers_pin_import_and_module_declarations(
    tmp_path: Path,
) -> None:
    """A partial ``*KIT_APPS`` adoption no longer satisfies the kit step."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "ui-kit-lockstep-adoption"
    )
    package = tmp_path / "example"
    (package / "settings").mkdir(parents=True)
    (package / "settings" / "base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS, KIT_MIDDLEWARE\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )

    def applicable_results():
        return tuple(
            result
            for result in check_contract_content(step, tmp_path, package="example")
            if result.applicable
        )

    assert all(result.outcome == CHECK_PASSED for result in applicable_results())

    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    assert any(
        result.outcome == CHECK_FAILED and result.path == "pyproject.toml"
        for result in applicable_results()
    )

    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    (package / "settings" / "base.py").write_text("# *KIT_APPS\n", encoding="utf-8")
    failed = [
        result for result in applicable_results() if result.outcome == CHECK_FAILED
    ]
    assert len(failed) == 2
    assert all(result.path == "example/settings/base.py" for result in failed)

    (package / "settings" / "base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    auth = tmp_path / "modules" / "auth"
    auth.mkdir(parents=True)
    (auth / "module.yml").write_text(
        'name: auth\nversion: "0.91.0"\n', encoding="utf-8"
    )
    (auth / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    failed = [
        result for result in applicable_results() if result.outcome == CHECK_FAILED
    ]
    assert [result.path for result in failed] == ["modules/auth/module.yml"]

    (auth / "module.yml").write_text(
        'name: auth\nversion: "0.91.0"\ndependencies:\n  - quickscale-ui\n',
        encoding="utf-8",
    )
    assert all(result.outcome == CHECK_PASSED for result in applicable_results())


def test_kit_behavior_witness_rejects_an_older_social_split(
    tmp_path: Path,
) -> None:
    """An installed older Social split must declare the kit in both files."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "ui-kit-lockstep-adoption"
    )
    package = tmp_path / "example"
    (package / "settings").mkdir(parents=True)
    (package / "settings" / "base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    social = tmp_path / "modules" / "social"
    social.mkdir(parents=True)
    (social / "module.yml").write_text(
        'name: social\nversion: "0.89.0"\ndependencies:\n'
        "  - sqlparse\n  - quickscale-core\n",
        encoding="utf-8",
    )
    (social / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../quickscale_core"}\n',
        encoding="utf-8",
    )
    failed = [
        result
        for result in check_contract_content(step, tmp_path, package="example")
        if result.outcome == CHECK_FAILED
    ]
    assert sorted(result.path for result in failed) == [
        "modules/social/module.yml",
        "modules/social/pyproject.toml",
    ]

    repo_root = Path(__file__).parents[2]
    (social / "module.yml").write_text(
        (repo_root / "quickscale_modules/social/module.yml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    (social / "pyproject.toml").write_text(
        (repo_root / "quickscale_modules/social/pyproject.toml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
        if result.applicable
    )


def test_kit_behavior_witness_checks_the_effective_nested_module_pyproject(
    tmp_path: Path,
) -> None:
    """The witness follows dependency sync's nested-first module layout."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "ui-kit-lockstep-adoption"
    )
    repo_root = Path(__file__).parents[2]
    base = tmp_path / "plain"
    package = base / "example"
    (package / "settings").mkdir(parents=True)
    (package / "settings" / "base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    (base / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, base, package="example")
        if result.applicable
    )

    nested = tmp_path / "nested"
    (nested / "example/settings").mkdir(parents=True)
    (nested / "example/settings/base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    (nested / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    social = nested / "modules" / "social"
    module_package = social / "quickscale_modules" / "social"
    module_package.mkdir(parents=True)
    (social / "module.yml").write_text(
        (repo_root / "quickscale_modules/social/module.yml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    (module_package / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
        'quickscale-core = {path = "../../quickscale_core"}\n',
        encoding="utf-8",
    )
    failed = [
        result
        for result in check_contract_content(step, nested, package="example")
        if result.outcome == CHECK_FAILED
    ]
    assert [result.path for result in failed] == [
        "modules/social/quickscale_modules/social/pyproject.toml"
    ]

    (module_package / "pyproject.toml").write_text(
        (repo_root / "quickscale_modules/social/pyproject.toml").read_text(
            encoding="utf-8"
        ),
        encoding="utf-8",
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, nested, package="example")
        if result.applicable
    )


def test_kit_behavior_witness_rejects_a_module_without_kit_pyproject(
    tmp_path: Path,
) -> None:
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "ui-kit-lockstep-adoption"
    )
    package = tmp_path / "example"
    (package / "settings").mkdir(parents=True)
    (package / "settings" / "base.py").write_text(
        "from quickscale_ui.settings import KIT_APPS\n"
        'INSTALLED_APPS = ["django.contrib.admin", *KIT_APPS]\n',
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    auth = tmp_path / "modules" / "auth"
    auth.mkdir(parents=True)
    (auth / "module.yml").write_text(
        'name: auth\nversion: "0.91.0"\ndependencies:\n  - quickscale-ui\n',
        encoding="utf-8",
    )
    (auth / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\nquickscale-core = ">=0.91.0,<0.92.0"\n',
        encoding="utf-8",
    )
    failed = [
        result
        for result in check_contract_content(step, tmp_path, package="example")
        if result.outcome == CHECK_FAILED
    ]
    assert [result.path for result in failed] == ["modules/auth/pyproject.toml"]


_MEDIA_OWNERSHIP_STEP_ID = "release-2026-11-30-compose-media-ownership-v3"

_MEDIA_BUILD_ARGS = (
    "    build:\n"
    "      args:\n"
    '        DOCKER_UID: "${DOCKER_UID:-1000}"\n'
    '        DOCKER_GID: "${DOCKER_GID:-1000}"\n'
)

_MEDIA_BACKEND_USER_BLOCK = (
    '    user: "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"\n'
    "    volumes:\n"
    "      - .:/app\n"
    "      - static_volume:/app/staticfiles\n"
    "      - media_volume:/app/media\n"
)

# The full literal anchor the old check accepted, supplied under `frontend`
# so a regression to a file-wide text match cannot pass these controls.
_MEDIA_FRONTEND_ONLY = (
    "  frontend:\n"
    "    image: node:24\n"
    '    user: "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"\n'
    "    volumes:\n"
    "      - .:/app\n"
    "      - static_volume:/app/staticfiles\n"
    "      - media_volume:/app/media\n"
)


def _media_ownership_step() -> ProjectContractStep:
    return next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == _MEDIA_OWNERSHIP_STEP_ID
    )


def _write_media_ownership_targets(root: Path, compose: str) -> None:
    (root / "Dockerfile").write_text(
        "ARG DOCKER_UID=1000\n"
        "ARG DOCKER_GID=1000\n"
        'RUN chown "${DOCKER_UID}:${DOCKER_GID}" /app/media\n',
        encoding="utf-8",
    )
    (root / "docker-compose.yml").write_text(compose, encoding="utf-8")


def test_media_ownership_check_requires_the_backend_user(tmp_path: Path) -> None:
    """The shared frontend user line cannot certify the backend media owner."""
    compose_prefix = "services:\n  backend:\n    image: busybox\n" + _MEDIA_BUILD_ARGS

    _write_media_ownership_targets(tmp_path, compose_prefix + _MEDIA_FRONTEND_ONLY)
    failures = failed_content_checks((_media_ownership_step(),), tmp_path, package=None)
    assert [failure.path for failure in failures] == ["docker-compose.yml"]
    assert "services.backend.user" in failures[0].reason

    _write_media_ownership_targets(tmp_path, compose_prefix + _MEDIA_BACKEND_USER_BLOCK)
    assert (
        failed_content_checks((_media_ownership_step(),), tmp_path, package=None) == ()
    )


def test_media_ownership_check_rejects_a_commented_backend_user(
    tmp_path: Path,
) -> None:
    """A commented-out backend user does not satisfy the YAML value check."""
    _write_media_ownership_targets(
        tmp_path,
        "services:\n  backend:\n    image: busybox\n"
        + _MEDIA_BUILD_ARGS
        + '    # user: "${DOCKER_UID:-1000}:${DOCKER_GID:-1000}"\n'
        "    volumes:\n"
        "      - .:/app\n"
        "      - static_volume:/app/staticfiles\n"
        "      - media_volume:/app/media\n" + _MEDIA_FRONTEND_ONLY,
    )

    failures = failed_content_checks((_media_ownership_step(),), tmp_path, package=None)
    assert [failure.path for failure in failures] == ["docker-compose.yml"]
    assert "services.backend.user" in failures[0].reason


def test_media_ownership_check_rejects_a_custom_backend_user(
    tmp_path: Path,
) -> None:
    """The matching frontend user cannot stand in for a different backend user."""
    _write_media_ownership_targets(
        tmp_path,
        "services:\n  backend:\n    image: busybox\n"
        + _MEDIA_BUILD_ARGS
        + '    user: "2000:2000"\n'
        + _MEDIA_FRONTEND_ONLY,
    )

    failures = failed_content_checks((_media_ownership_step(),), tmp_path, package=None)
    assert [failure.path for failure in failures] == ["docker-compose.yml"]
    assert "services.backend.user" in failures[0].reason


def test_media_ownership_check_matches_the_generated_compose_template(
    tmp_path: Path,
) -> None:
    """The adoption witness matches the backend block the generator emits."""
    template = (
        Path(__file__).parents[1]
        / "src"
        / "quickscale_core"
        / "generator"
        / "templates"
        / "docker-compose.yml.j2"
    ).read_text(encoding="utf-8")
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    frontend_install = render_project_block_content(
        [], package_name="testproject"
    ).compose_frontend_install
    rendered = jinja2.Template(template).render(
        postgres_docker_tag="18",
        project_name="testproject",
        package_name="testproject",
        theme="showcase_react",
        runtime_db_role="quickscale_runtime",
        runtime_db_password="runtime-password",
        module_compose_environment="",
        compose_frontend_install=frontend_install,
    )
    _write_media_ownership_targets(tmp_path, rendered)

    assert (
        failed_content_checks((_media_ownership_step(),), tmp_path, package=None) == ()
    )


def test_yaml_value_check_reads_the_active_mapping(tmp_path: Path) -> None:
    """A YAML path compares the active mapping value, not a literal line."""
    (tmp_path / "config.yml").write_text(
        "services:\n  backend:\n    user: '1000:1000'\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_PASSED


def test_yaml_value_check_rejects_a_commented_mapping_entry(tmp_path: Path) -> None:
    """A commented-out mapping entry is absent from the parsed YAML."""
    (tmp_path / "config.yml").write_text(
        "services:\n  backend:\n    # user: '1000:1000'\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_FAILED
    assert "no YAML value" in result.reason


def test_yaml_value_check_ignores_an_unconstructible_scalar(tmp_path: Path) -> None:
    """A date-like scalar Compose accepts cannot abort the adoption check."""
    (tmp_path / "config.yml").write_text(
        "services:\n  backend:\n    user: '1000:1000'\n"
        "x-maintenance-date: 2026-02-30\n",
        encoding="utf-8",
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_PASSED


def test_yaml_value_check_fails_closed_on_malformed_yaml(tmp_path: Path) -> None:
    """A malformed target returns a failed check instead of raising."""
    (tmp_path / "config.yml").write_text("services: [\n", encoding="utf-8")
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_FAILED
    assert "not valid YAML" in result.reason


def test_yaml_value_check_rejects_an_explicit_tag(tmp_path: Path) -> None:
    """A tagged value Compose would reinterpret is not a plain string."""
    (tmp_path / "config.yml").write_text(
        "services:\n  backend:\n    user: !reset '1000:1000'\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_FAILED
    assert "not a plain string value" in result.reason


def test_yaml_value_check_rejects_a_tagged_mapping(tmp_path: Path) -> None:
    """A tag on an enclosing mapping can change the meaning of the path."""
    (tmp_path / "config.yml").write_text(
        "services:\n  backend: !reset\n    user: '1000:1000'\n", encoding="utf-8"
    )
    check = ContractContentCheck(
        targets=(
            ContentCheckTarget(
                path="config.yml",
                yaml_path="services.backend.user",
                yaml_equals="1000:1000",
            ),
        )
    )

    result = check_contract_content(_step(check=check), tmp_path, package=None)[0]

    assert result.outcome == CHECK_FAILED
    assert "no YAML value" in result.reason


def test_gunicorn_access_log_step_requires_the_formatter_binding(
    tmp_path: Path,
) -> None:
    """An import and format without the logger class do not certify adoption."""
    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa493-gunicorn-access-log-policy"
    )
    (tmp_path / "start.sh").write_text(
        "--config ./gunicorn.conf.py\n", encoding="utf-8"
    )
    (tmp_path / "gunicorn.conf.py").write_text(
        "from quickscale_core.runtime.settings import JsonFormatter\n"
        'access_log_format = "%(m)s %(U)s %(s)s %(b)s %(L)s %(h)s"\n',
        encoding="utf-8",
    )

    assert any(
        result.outcome == CHECK_FAILED
        for result in check_contract_content(step, tmp_path, package=None)
    )


def _write_ignore_files(root: Path, *, dockerignore: str, gitignore: str) -> None:
    """Write the two user-owned ignore files the adoption witness inspects."""
    (root / ".dockerignore").write_text(dockerignore, encoding="utf-8")
    (root / ".gitignore").write_text(gitignore, encoding="utf-8")


def test_adoption_requires_effective_local_settings_rules(tmp_path: Path) -> None:
    """Root-only Docker rules and comment-only Git names cannot record the step."""
    declaration = load_project_contract_vintage()
    step = next(
        step
        for step in declaration.steps
        if step.id == "sa494-local-settings-build-exclusions"
    )

    fresh_dockerignore = (
        "# Local configuration and environment variables\n"
        "settings.ini\n"
        "example/settings.ini\n"
        "example/settings/settings.ini\n"
        ".env\n"
        "example/.env\n"
        "example/settings/.env\n"
        ".env.local\n"
        ".env.*.local\n"
        "*.env\n"
    )
    fresh_gitignore = (
        "# Local configuration and environment variables\n"
        "settings.ini\n"
        ".env\n"
        ".env.local\n"
        ".env.*.local\n"
        "*.env\n"
    )
    _write_ignore_files(
        tmp_path, dockerignore=fresh_dockerignore, gitignore=fresh_gitignore
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # A CRLF checkout carries the same rules and still verifies.
    _write_ignore_files(
        tmp_path,
        dockerignore=fresh_dockerignore.replace("\n", "\r\n"),
        gitignore=fresh_gitignore.replace("\n", "\r\n"),
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # A bare-CR file is not a line-separated rules file for Docker or Git.
    _write_ignore_files(
        tmp_path,
        dockerignore=fresh_dockerignore.replace("\n", "\r"),
        gitignore=fresh_gitignore.replace("\n", "\r"),
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_FAILED, CHECK_FAILED, CHECK_FAILED]

    # A root-only Docker .env rule leaves the nested input in the context even
    # when the settings.ini group and the Git witness are correct.
    _write_ignore_files(
        tmp_path,
        dockerignore=(
            "# Local configuration and environment variables\n"
            "settings.ini\n"
            "example/settings.ini\n"
            "example/settings/settings.ini\n"
            ".env\n"
        ),
        gitignore=fresh_gitignore,
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_PASSED, CHECK_FAILED, CHECK_PASSED]

    # An old root-only Docker rule or a commented-out Git line leaves the
    # supported local inputs in the build context or the source tree.
    _write_ignore_files(
        tmp_path,
        dockerignore=(
            "# settings.ini\n"
            "example/settings.ini\n"
            "example/settings/settings.ini\n"
            ".env\n"
            "example/.env\n"
            "example/settings/.env\n"
        ),
        gitignore="# settings.ini\n.env\n",
    )
    failed = {
        result.path
        for result in check_contract_content(step, tmp_path, package="example")
        if result.outcome == CHECK_FAILED
    }
    assert failed == {".dockerignore", ".gitignore"}


def test_adoption_requires_the_nested_node_modules_exclusion(
    tmp_path: Path,
) -> None:
    """A root-only Docker rule cannot certify the nested build-context fix."""
    declaration = load_project_contract_vintage()
    step = next(
        step
        for step in declaration.steps
        if step.id == "dockerignore-nested-node-modules"
    )

    fresh_dockerignore = (
        "# Other\n*.bak\n*.tmp\nnode_modules/\n**/node_modules\nnpm-debug.log*\n"
    )
    (tmp_path / ".dockerignore").write_text(fresh_dockerignore, encoding="utf-8")
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # A CRLF checkout carries the same rules and still verifies.
    (tmp_path / ".dockerignore").write_text(
        fresh_dockerignore.replace("\n", "\r\n"), encoding="utf-8"
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # The pre-fix root-only rule leaves frontend/node_modules in the context.
    (tmp_path / ".dockerignore").write_text(
        fresh_dockerignore.replace("**/node_modules\n", ""), encoding="utf-8"
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_PASSED, CHECK_FAILED]

    # Dropping the root rule also leaves the step outstanding: the generator
    # derives its scaffold-owned top-level names from that line.
    (tmp_path / ".dockerignore").write_text(
        fresh_dockerignore.replace("node_modules/\n", ""), encoding="utf-8"
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_FAILED, CHECK_PASSED]


def test_adoption_requires_the_prod_local_rehearsal(tmp_path: Path) -> None:
    """A Makefile without the target or an env example without the marker fails."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "makefile-prod-local-rehearsal"
    )

    makefile = (
        "PROD_LOCAL_IMAGE ?= example-prod-local:latest\n"
        "PROD_LOCAL_DB ?= example_prodlocal\n"
        "\n.PHONY: prod-local\n"
        "prod-local: ## Build the production image and rehearse pre-deploy, serving and /ready/\n"
        "\t@docker compose up -d --wait db; ./predeploy.sh; ./start.sh; /ready/\n"
    )
    env_example = (
        "# Production-image rehearsal (make prod-local)\n"
        "QS_RUNTIME_DB_PASSWORD=example\n"
    )
    (tmp_path / "Makefile").write_text(makefile, encoding="utf-8")
    (tmp_path / ".env.example").write_text(env_example, encoding="utf-8")
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # A CRLF checkout carries the same lines and still verifies.
    (tmp_path / "Makefile").write_text(makefile.replace("\n", "\r\n"), encoding="utf-8")
    (tmp_path / ".env.example").write_text(
        env_example.replace("\n", "\r\n"), encoding="utf-8"
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # The pre-fix Makefile keeps the variables but has no rehearsal target.
    (tmp_path / "Makefile").write_text(
        makefile.replace(
            "prod-local: ## Build the production image and rehearse pre-deploy, "
            "serving and /ready/\n"
            "\t@docker compose up -d --wait db; ./predeploy.sh; ./start.sh; /ready/\n",
            "",
        ),
        encoding="utf-8",
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_FAILED, CHECK_PASSED, CHECK_PASSED]

    # The target alone is not enough: the env guidance must carry the marker.
    (tmp_path / "Makefile").write_text(makefile, encoding="utf-8")
    (tmp_path / ".env.example").write_text("# no rehearsal marker\n", encoding="utf-8")
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_PASSED, CHECK_PASSED, CHECK_FAILED]


def test_frontend_whole_output_copy_accepts_both_carried_forms(
    tmp_path: Path,
) -> None:
    """The shipped whole-output copy and a hand-added images copy both record.

    A project whose Dockerfile still carries only the old per-folder list
    (assets, favicon.svg, .vite) has neither form and stays outstanding, so
    its other frontend/public files keep 404ing until it adopts.
    """
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "frontend-whole-output-copy"
    )

    shipped = (
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend /app/static/frontend\n"
    )
    hand_added = (
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/assets /app/static/frontend/assets\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/images /app/static/frontend/images\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/favicon.svg /app/static/frontend/favicon.svg\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/.vite /app/static/frontend/.vite\n"
    )
    old_list = (
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/assets /app/static/frontend/assets\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/favicon.svg /app/static/frontend/favicon.svg\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/.vite /app/static/frontend/.vite\n"
    )

    for dockerfile, expected in (
        (shipped, CHECK_PASSED),
        (hand_added, CHECK_PASSED),
        (old_list, CHECK_FAILED),
    ):
        (tmp_path / "Dockerfile").write_text(dockerfile, encoding="utf-8")
        assert [
            result.outcome
            for result in check_contract_content(step, tmp_path, package="example")
        ] == [expected]


_WHOLE_OUTPUT_COPY_LINE = (
    "COPY --from=frontend-builder --chown=django:django "
    "/app/static/frontend /app/static/frontend"
)
_LEGACY_IMAGES_COPY_LINE = (
    "COPY --from=frontend-builder --chown=django:django "
    "/app/static/frontend/images /app/static/frontend/images"
)


def _shipped_step(step_id: str) -> ProjectContractStep:
    """Return one shipped declaration step by id."""
    return next(
        step for step in load_project_contract_vintage().steps if step.id == step_id
    )


def _dockerfile_region_bodies() -> tuple[str, str]:
    """Return the rendered (install, build-output) Dockerfile region bodies."""
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    blocks = render_project_block_content([], package_name="example")
    return blocks.dockerfile_frontend_install, blocks.dockerfile_frontend_build_output


def _live_lines(body: str) -> list[str]:
    """Return a region body's stripped live (non-comment, non-blank) lines."""
    return [
        line.strip()
        for line in body.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _dockerfile_with_regions(
    install_body: str,
    output_body: str,
    *,
    before: str = "",
    between: str = "",
    after: str = "",
) -> str:
    """Return a Dockerfile carrying both region pairs around the given bodies."""
    return (
        f"{before}"
        "# QuickScale frontend install (managed)\n"
        f"{install_body}"
        "# End QuickScale frontend install\n"
        f"{between}"
        "# QuickScale frontend build output (managed)\n"
        f"{output_body}"
        "# End QuickScale frontend build output\n"
        f"{after}"
    )


def test_shipped_dockerfile_region_steps_pass_on_the_rendered_bodies(
    tmp_path: Path,
) -> None:
    """Both successors pass on the exact rendered bodies amid custom lines."""
    install_body, output_body = _dockerfile_region_bodies()
    output_step = _shipped_step("frontend-whole-output-region")
    install_step = _shipped_step("dockerfile-frontend-install-region")

    assert output_step.supersedes == ("frontend-whole-output-copy",)
    assert install_step.supersedes == ()
    for step, body in ((output_step, output_body), (install_step, install_body)):
        check = step.content_check
        assert check is not None
        declared = _live_lines(check.targets[0].managed_region_contains or "")
        assert declared == _live_lines(body)

    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(
            install_body,
            output_body,
            before="FROM node:24.22.1-slim as frontend-builder\n# custom before\n",
            between="# custom between the regions\n",
            after="# custom after\nUSER django\n",
        ),
        encoding="utf-8",
    )

    for step in (output_step, install_step):
        assert [
            result.outcome
            for result in check_contract_content(step, tmp_path, package="example")
        ] == [CHECK_PASSED]


@pytest.mark.parametrize(
    "output_body",
    [
        # The whole-output COPY is commented inside the region.
        (
            'RUN echo "📦 Copying frontend assets..."\n'
            f"# {_WHOLE_OUTPUT_COPY_LINE}\n"
            'RUN echo "✅ Frontend assets copied"\n'
        ),
        # The whole-output COPY is active only outside the markers.
        (
            'RUN echo "📦 Copying frontend assets..."\n'
            'RUN echo "✅ Frontend assets copied"\n'
        ),
        # Only the legacy per-folder images COPY sits inside the region.
        (
            'RUN echo "📦 Copying frontend assets..."\n'
            f"{_LEGACY_IMAGES_COPY_LINE}\n"
            'RUN echo "✅ Frontend assets copied"\n'
        ),
    ],
)
def test_frontend_whole_output_region_rejects_nonconforming_bodies(
    tmp_path: Path, output_body: str
) -> None:
    """Commented, outside-marker, and legacy-images copies fail the successor."""
    install_body, _ = _dockerfile_region_bodies()
    source = _dockerfile_with_regions(install_body, output_body)
    if _WHOLE_OUTPUT_COPY_LINE not in output_body:
        source += f"{_WHOLE_OUTPUT_COPY_LINE}\n"
    (tmp_path / "Dockerfile").write_text(source, encoding="utf-8")

    result = _result(
        _shipped_step("frontend-whole-output-region"),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert result.contains is None
    assert result.contains_any == ()


def test_frontend_whole_output_region_legacy_form_keeps_order_240_reading(
    tmp_path: Path,
) -> None:
    """A legacy images-only copy fails the successor but credits order 240."""
    install_body, _ = _dockerfile_region_bodies()
    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(
            install_body,
            f"{_LEGACY_IMAGES_COPY_LINE}\n",
        ),
        encoding="utf-8",
    )

    assert (
        _result(
            _shipped_step("frontend-whole-output-region"),
            tmp_path,
            package="example",
        ).outcome
        == CHECK_FAILED
    )
    assert (
        _result(
            _shipped_step("frontend-whole-output-copy"),
            tmp_path,
            package="example",
        ).outcome
        == CHECK_PASSED
    )


@pytest.mark.parametrize(
    "install_body",
    [
        # The install RUN's first live line is commented inside the region.
        (
            "COPY frontend/package.json frontend/pnpm-lock.yaml "
            "frontend/pnpm-workspace.yaml ./frontend/\n"
            "WORKDIR /app/frontend\n"
            '# RUN echo "📦 Installing frontend dependencies..." && \\\n'
        ),
        # A required install line was removed from the region body.
        ("COPY frontend/package.json frontend/pnpm-lock.yaml ./frontend/\n"),
    ],
)
def test_dockerfile_frontend_install_region_rejects_nonconforming_bodies(
    tmp_path: Path, install_body: str
) -> None:
    """A commented or trimmed install fails the install successor."""
    _, output_body = _dockerfile_region_bodies()
    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(install_body, output_body),
        encoding="utf-8",
    )

    result = _result(
        _shipped_step("dockerfile-frontend-install-region"),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED


def test_dockerfile_frontend_install_region_rejects_outside_and_trimmed_install(
    tmp_path: Path,
) -> None:
    """An install outside R1, or one missing the fetch-retries line, fails."""
    install_body, output_body = _dockerfile_region_bodies()

    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(
            "COPY frontend/package.json frontend/pnpm-lock.yaml "
            "frontend/pnpm-workspace.yaml ./frontend/\n",
            output_body,
            between=install_body,
        ),
        encoding="utf-8",
    )
    outside = _result(
        _shipped_step("dockerfile-frontend-install-region"),
        tmp_path,
        package="example",
    )
    assert outside.outcome == CHECK_FAILED

    trimmed = install_body.replace(
        "            --config.fetch-retries=5 && break; \\\n", ""
    )
    assert trimmed != install_body
    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(trimmed, output_body),
        encoding="utf-8",
    )
    removed = _result(
        _shipped_step("dockerfile-frontend-install-region"),
        tmp_path,
        package="example",
    )
    assert removed.outcome == CHECK_FAILED
    assert "--config.fetch-retries=5" in removed.reason


def test_dockerfile_region_steps_refuse_at_preflight_and_record_when_conforming(
    tmp_path: Path,
) -> None:
    """A nonconforming body is refused even on a writing run; conforming records."""
    from quickscale_core.contracts.adoption_verification import (
        manual_content_failures,
        recordable_manual_step_ids,
    )
    from quickscale_core.schema.state_schema import ProjectState, QuickScaleState

    steps = (
        _shipped_step("frontend-whole-output-region"),
        _shipped_step("dockerfile-frontend-install-region"),
    )
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
        ),
    )
    install_body, output_body = _dockerfile_region_bodies()

    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(install_body, f"{_LEGACY_IMAGES_COPY_LINE}\n"),
        encoding="utf-8",
    )
    failures = manual_content_failures(
        state,
        steps,
        tmp_path,
        writes_managed_files=True,
        include_unadopted=True,
    )
    assert [failure.step_id for failure in failures] == ["frontend-whole-output-region"]
    assert recordable_manual_step_ids(
        state, steps, tmp_path, writes_managed_files=True
    ) == ("dockerfile-frontend-install-region",)

    (tmp_path / "Dockerfile").write_text(
        _dockerfile_with_regions(install_body, output_body),
        encoding="utf-8",
    )
    assert (
        manual_content_failures(
            state,
            steps,
            tmp_path,
            writes_managed_files=True,
            include_unadopted=True,
        )
        == ()
    )
    assert recordable_manual_step_ids(
        state, steps, tmp_path, writes_managed_files=True
    ) == (
        "frontend-whole-output-region",
        "dockerfile-frontend-install-region",
    )


def _compose_frontend_region_body() -> str:
    """Return the rendered (unindented) Compose frontend region body."""
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    blocks = render_project_block_content([], package_name="example")
    return blocks.compose_frontend_install


def _indented(body: str, indent: str = "    ") -> str:
    """Indent every non-blank line of *body* as it appears in a Compose file."""
    return "".join(
        f"{indent}{line}\n" if line.strip() else "\n" for line in body.splitlines()
    )


def _compose_with_frontend_region(
    body: str,
    *,
    before: str = "",
    after: str = "",
) -> str:
    """Return a Compose file carrying the frontend-install region pair."""
    return (
        "services:\n"
        "  frontend:\n"
        f"{before}"
        "    # QuickScale frontend install (managed)\n"
        f"{body}"
        "    # End QuickScale frontend install\n"
        "  backend:\n"
        "    environment:\n"
        "      # QuickScale module environment (managed)\n"
        "      # End QuickScale module environment\n"
        f"{after}"
    )


def test_shipped_compose_frontend_region_step_passes_on_the_rendered_body(
    tmp_path: Path,
) -> None:
    """The Compose successor passes on the exact rendered body amid custom lines."""
    body = _compose_frontend_region_body()
    step = _shipped_step("compose-frontend-install-region")

    assert step.supersedes == ()
    check = step.content_check
    assert check is not None
    declared = _live_lines(check.targets[0].managed_region_contains or "")
    assert declared == _live_lines(body)

    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region(
            _indented(body),
            before="    # custom before the region\n",
            after="    # custom after the services\n",
        ),
        encoding="utf-8",
    )

    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_PASSED]


@pytest.mark.parametrize(
    "body",
    [
        # The command is commented inside the region.
        (
            "    # Use corepack without `enable` because this container runs "
            "as non-root.\n"
            '    # command: sh -c "corepack pnpm install --no-frozen-lockfile '
            "--config.fetch-retries=5 && corepack pnpm run build && "
            'corepack pnpm run dev --host 0.0.0.0"\n'
        ),
        # The command was removed from the region body altogether.
        (
            "    # Use corepack without `enable` because this container runs "
            "as non-root.\n"
        ),
        # The fetch-retries flag was removed from the live command.
        (
            '    command: sh -c "corepack pnpm install --no-frozen-lockfile '
            "&& corepack pnpm run build && "
            'corepack pnpm run dev --host 0.0.0.0"\n'
        ),
    ],
)
def test_compose_frontend_region_rejects_nonconforming_bodies(
    tmp_path: Path, body: str
) -> None:
    """A commented, absent, or flag-trimmed command fails the successor."""
    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region(body),
        encoding="utf-8",
    )

    result = _result(
        _shipped_step("compose-frontend-install-region"),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert result.contains is None
    assert result.contains_any == ()


def test_compose_frontend_region_rejects_a_command_outside_the_region(
    tmp_path: Path,
) -> None:
    """A command outside the markers fails the successor but keeps 0.89 reading."""
    command_line = (
        '    command: sh -c "corepack pnpm install --no-frozen-lockfile '
        "--config.fetch-retries=5 && corepack pnpm run build && "
        'corepack pnpm run dev --host 0.0.0.0"\n'
    )
    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region(
            "    # Use corepack without `enable` because this container runs "
            "as non-root.\n",
        )
        + command_line,
        encoding="utf-8",
    )

    result = _result(
        _shipped_step("compose-frontend-install-region"),
        tmp_path,
        package="example",
    )
    assert result.outcome == CHECK_FAILED

    historical = _result(
        _shipped_step("compose-frontend-install-retries"),
        tmp_path,
        package="example",
    )
    assert historical.outcome == CHECK_PASSED


def test_compose_frontend_region_removed_flag_names_the_flag(
    tmp_path: Path,
) -> None:
    """A body missing `--config.fetch-retries=5` fails naming the flag."""
    body = _compose_frontend_region_body().replace("--config.fetch-retries=5", "")
    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region(_indented(body)),
        encoding="utf-8",
    )

    result = _result(
        _shipped_step("compose-frontend-install-region"),
        tmp_path,
        package="example",
    )

    assert result.outcome == CHECK_FAILED
    assert "--config.fetch-retries=5" in result.reason


def test_compose_region_step_refuses_at_preflight_and_records_when_conforming(
    tmp_path: Path,
) -> None:
    """A nonconforming body is refused even on a writing run; conforming records."""
    from quickscale_core.contracts.adoption_verification import (
        manual_content_failures,
        recordable_manual_step_ids,
    )
    from quickscale_core.schema.state_schema import ProjectState, QuickScaleState

    step = _shipped_step("compose-frontend-install-region")
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
        ),
    )

    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region('    command: sh -c "corepack pnpm install"\n'),
        encoding="utf-8",
    )
    failures = manual_content_failures(
        state,
        (step,),
        tmp_path,
        writes_managed_files=True,
        include_unadopted=True,
    )
    assert [failure.step_id for failure in failures] == [
        "compose-frontend-install-region"
    ]
    assert (
        recordable_manual_step_ids(state, (step,), tmp_path, writes_managed_files=True)
        == ()
    )

    (tmp_path / "docker-compose.yml").write_text(
        _compose_with_frontend_region(_indented(_compose_frontend_region_body())),
        encoding="utf-8",
    )
    assert (
        manual_content_failures(
            state,
            (step,),
            tmp_path,
            writes_managed_files=True,
            include_unadopted=True,
        )
        == ()
    )
    assert recordable_manual_step_ids(
        state, (step,), tmp_path, writes_managed_files=True
    ) == ("compose-frontend-install-region",)


def test_adoption_requires_the_threaded_gunicorn_launcher(tmp_path: Path) -> None:
    """A launcher without the thread setting or its flag cannot record the step."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "gunicorn-threaded-default"
    )

    fresh_launcher = (
        'gunicorn_workers="${GUNICORN_WORKERS:-${WEB_CONCURRENCY:-1}}"\n'
        'gunicorn_threads="${GUNICORN_THREADS:-4}"\n'
        "exec gunicorn example.wsgi:application \\\n"
        '    --workers "${gunicorn_workers}" \\\n'
        '    --threads "${gunicorn_threads}" \\\n'
        "    --timeout 60\n"
    )
    (tmp_path / "start.sh").write_text(fresh_launcher, encoding="utf-8")
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )

    # The pre-change launcher passes only --workers and stays single-threaded.
    (tmp_path / "start.sh").write_text(
        fresh_launcher.replace(
            'gunicorn_threads="${GUNICORN_THREADS:-4}"\n', ""
        ).replace('    --threads "${gunicorn_threads}" \\\n', ""),
        encoding="utf-8",
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_FAILED, CHECK_FAILED]

    # Declaring the variable without passing the flag leaves Gunicorn at 1 thread.
    (tmp_path / "start.sh").write_text(
        fresh_launcher.replace('    --threads "${gunicorn_threads}" \\\n', ""),
        encoding="utf-8",
    )
    assert [
        result.outcome
        for result in check_contract_content(step, tmp_path, package="example")
    ] == [CHECK_PASSED, CHECK_FAILED]


def test_adoption_requires_both_social_templates(tmp_path: Path) -> None:
    """A project that adopts only one social template cannot record the step."""
    from quickscale_core.manifest.loader import load_project_contract_vintage

    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "sa367-kit-component-classes"
    )

    (tmp_path / "frontend" / "src").mkdir(parents=True)
    (tmp_path / "frontend" / "src" / "index.css").write_text(
        '@import "./quickscaleUi.css";\n', encoding="utf-8"
    )
    (tmp_path / "templates" / "social").mkdir(parents=True)
    (tmp_path / "templates" / "base.html").write_text(
        '<main class="qs-shell-main"></main>\n', encoding="utf-8"
    )
    (tmp_path / "templates" / "social" / "link_tree.html").write_text(
        '<section class="qs-social-card"></section>\n', encoding="utf-8"
    )
    (tmp_path / "templates" / "social" / "embeds.html").write_text(
        '<section class="qs-card"></section>\n', encoding="utf-8"
    )

    partial = check_contract_content(step, tmp_path, package="example")
    assert {result.path for result in partial if result.outcome == CHECK_FAILED} == {
        "templates/social/embeds.html"
    }

    (tmp_path / "templates" / "social" / "embeds.html").write_text(
        '<section class="qs-social-card"></section>\n', encoding="utf-8"
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )


def _write_island_targets(root: Path, *, tsconfig_paths: str) -> None:
    """Write every island target with the given tsconfig paths body."""
    (root / "frontend" / "src" / "islands" / "quickscale").mkdir(
        parents=True, exist_ok=True
    )
    (root / "frontend" / "src" / "components" / "kit").mkdir(
        parents=True, exist_ok=True
    )
    (root / "example" / "settings").mkdir(parents=True, exist_ok=True)
    (root / "frontend" / "vite.config.ts").write_text(
        "quickscale-island-dependencies\n", encoding="utf-8"
    )
    (root / "frontend" / "src" / "islands" / "_defineIsland.tsx").write_text(
        "export function defineIsland() {}\n", encoding="utf-8"
    )
    (root / "frontend" / "src" / "components" / "kit" / "button.tsx").write_text(
        "qs-btn-primary\n", encoding="utf-8"
    )
    (root / "example" / "settings" / "base.py").write_text(
        "INSTALLED_APPS = [*KIT_APPS]\n", encoding="utf-8"
    )
    (root / "pyproject.toml").write_text('django-vite = "^3.2.0"\n', encoding="utf-8")
    (root / "frontend" / "src" / "quickscaleIslands.ts").write_text(
        "export const QS_ISLAND_ENTRIES = []\n", encoding="utf-8"
    )
    (root / "frontend" / "tsconfig.json").write_text(tsconfig_paths, encoding="utf-8")
    (root / "Dockerfile").write_text(
        "COPY /app/static/frontend/.vite /app/static/frontend/.vite\n",
        encoding="utf-8",
    )


def test_adoption_requires_the_island_typescript_paths(
    tmp_path: Path,
) -> None:
    """A pre-island tsconfig keeps the island step outstanding."""
    declaration = load_project_contract_vintage()
    step = next(
        step for step in declaration.steps if step.id == "sa391b-island-convention-v2"
    )

    _write_island_targets(
        tmp_path,
        tsconfig_paths='{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}',
    )
    failed = [
        result
        for result in check_contract_content(step, tmp_path, package="example")
        if result.outcome == CHECK_FAILED
    ]
    assert [result.path for result in failed] == ["frontend/tsconfig.json"]

    _write_island_targets(
        tmp_path,
        tsconfig_paths=(
            '{"compilerOptions": {"paths": {"@/*": ["./src/*"], '
            '"react-dom": ["./node_modules/@types/react-dom"]}}}'
        ),
    )
    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )


def test_single_target_manifest_enabled_setting_declaration_loads() -> None:
    """A path plus manifest_enabled_setting is the single-target form."""
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    declaration = _parse_project_contract_vintage(
        {
            "steps": [
                {
                    "id": "fixture-single-target",
                    "class": "manual",
                    "content_check": {
                        "path": "modules/forms/module.yml",
                        "manifest_enabled_setting": "QS_FORMS_ENABLED",
                    },
                    "minimum": "0.90.0",
                    "title": "Adopt the enabled setting",
                    "adoption_steps": ["Adopt it."],
                }
            ]
        }
    )

    check = declaration.steps[0].content_check
    assert check is not None
    assert check.targets[0].manifest_enabled_setting == "QS_FORMS_ENABLED"


def test_mixed_manifest_enabled_setting_declaration_is_refused() -> None:
    """The single-target mode cannot sit beside a targets list."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage

    with pytest.raises(ManifestError):
        _parse_project_contract_vintage(
            {
                "steps": [
                    {
                        "id": "fixture-mixed-target",
                        "class": "manual",
                        "content_check": {
                            "targets": [
                                {
                                    "path": "modules/forms/module.yml",
                                    "manifest_enabled_setting": "QS_FORMS_ENABLED",
                                }
                            ],
                            "manifest_enabled_setting": "QS_FORMS_ENABLED",
                        },
                        "minimum": "0.90.0",
                        "title": "Adopt the enabled setting",
                        "adoption_steps": ["Adopt it."],
                    }
                ]
            }
        )


def test_runtime_database_selection_accepts_any_database_binding(
    tmp_path: Path,
) -> None:
    """The serving-gated read is not tied to the generated database_url name."""
    declaration = load_project_contract_vintage()
    step = next(
        step
        for step in declaration.steps
        if step.id == "sa486-runtime-database-selection-v3"
    )
    settings = tmp_path / "example" / "settings"
    settings.mkdir(parents=True)
    (settings / "production.py").write_text(
        'admin_url = None if process_serves_requests() else config("DATABASE_URL", default=None)\n',
        encoding="utf-8",
    )
    (settings / "local.py").write_text(
        "_db_url = resolve_runtime_database_url(\n"
        "    runtime_database_url=runtime_database_url(config),\n"
        '    database_url=config("DATABASE_URL", default=None),\n'
        "    allow_database_url_fallback=True,\n"
        ")\n",
        encoding="utf-8",
    )

    assert all(
        result.outcome == CHECK_PASSED
        for result in check_contract_content(step, tmp_path, package="example")
    )


def _marked(step: ProjectContractStep) -> ProjectContractStep:
    """Return *step* declared under the structured-evidence contract."""
    return replace(step, structured_evidence=True)


def _write_embedded_billing(project_path: Path) -> Path:
    target = project_path / "modules" / "billing" / "_settings.py"
    target.parent.mkdir(parents=True)
    target.write_text("BILLING_ENABLED = True\n", encoding="utf-8")
    return target


def test_marked_step_text_evidence_on_an_embedded_target_fails(tmp_path: Path) -> None:
    """A marked step gets no credit for matching embedded text evidence."""
    _write_embedded_billing(tmp_path)
    step = _marked(
        _step(
            step_id="fixture-marked-billing",
            check=_check(
                "modules/billing/_settings.py",
                contains="BILLING_ENABLED",
                requires_modules=("billing",),
            ),
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=("billing",))

    assert result.outcome == CHECK_FAILED
    assert "embedded" in result.reason


def test_unmarked_step_keeps_its_historical_embedded_text_reading(
    tmp_path: Path,
) -> None:
    """The same embedded text check passes on an unmarked step."""
    _write_embedded_billing(tmp_path)
    step = _step(
        step_id="fixture-existing-billing",
        check=_check(
            "modules/billing/_settings.py",
            contains="BILLING_ENABLED",
            requires_modules=("billing",),
        ),
    )

    result = _result(step, tmp_path, package="example", installed_modules=("billing",))

    assert result.outcome == CHECK_PASSED


def test_multiple_mode_target_fails_instead_of_first_match(tmp_path: Path) -> None:
    """A target declaring two modes fails even when both contents match."""
    _write_embedded_billing(tmp_path)
    step = _step(
        check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="modules/billing/_settings.py",
                    contains="BILLING_ENABLED",
                    sha256=hashlib.sha256(b"BILLING_ENABLED = True\n").hexdigest(),
                ),
            ),
            requires_modules=("billing",),
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=("billing",))

    assert result.outcome == CHECK_FAILED
    assert "mode" in result.reason


def test_zero_mode_host_target_fails(tmp_path: Path) -> None:
    """A modaless non-module target proves nothing and must not pass."""
    (tmp_path / "settings.py").write_text("REST_FRAMEWORK = {}\n", encoding="utf-8")
    step = _step(check=_check("settings.py"))

    result = _result(step, tmp_path, package="example")

    assert result.outcome == CHECK_FAILED
    assert "mode" in result.reason


def test_marked_multiple_mode_target_fails_before_applicability(tmp_path: Path) -> None:
    """Declaration-policy failures fire even when the module is absent."""
    step = _marked(
        _step(
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="modules/billing/_settings.py",
                        contains="BILLING_ENABLED",
                        sha256=hashlib.sha256(b"BILLING_ENABLED = True\n").hexdigest(),
                    ),
                ),
                requires_modules=("billing",),
            )
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_FAILED
    assert "mode" in result.reason


def test_unresolvable_target_stays_not_applicable_when_module_absent(
    tmp_path: Path,
) -> None:
    """An unresolvable path carries no policy failure of its own."""
    step = _marked(
        _step(
            check=_check(
                "{bogus}/_settings.py",
                contains="BILLING_ENABLED",
                requires_modules=("billing",),
            )
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_NOT_APPLICABLE


def test_loader_parses_a_modaless_sealed_module_target() -> None:
    """The modaless modules/<module>/ shape parses as the sealed declaration."""
    from quickscale_core.manifest._loader_contract_checks import (
        _parse_contract_content_check,
    )

    check = _parse_contract_content_check(
        {
            "path": "modules/billing/_settings.py",
            "requires_modules": ["billing"],
        },
        "content_check",
    )

    assert check is not None
    assert check.targets[0].contains is None
    assert check.requires_modules == ("billing",)


def test_loader_refuses_a_zero_mode_non_module_target() -> None:
    """A modaless host target stays malformed in the loader."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest._loader_contract_checks import (
        _parse_contract_content_check,
    )

    with pytest.raises(ManifestError, match="exactly one"):
        _parse_contract_content_check({"path": "settings.py"}, "content_check")


def _sealed_proof(*, proven: bool, reason: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        module="billing", proven=proven, reason=reason, divergent_paths=()
    )


def test_marked_sealed_target_follows_the_proof_verdict(tmp_path: Path) -> None:
    """A proven seal passes a marked sealed step; an older seal fails it."""
    step = _marked(
        _step(
            step_id="fixture-sealed-billing",
            check=_check("modules/billing/_settings.py", requires_modules=("billing",)),
        )
    )
    proven = check_contract_content(
        step,
        tmp_path,
        package="example",
        installed_modules=("billing",),
        sealed_proof_provider=lambda module, minimum: _sealed_proof(proven=True),
    )
    older = check_contract_content(
        step,
        tmp_path,
        package="example",
        installed_modules=("billing",),
        sealed_proof_provider=lambda module, minimum: _sealed_proof(
            proven=False, reason="sealed embed predates the minimum"
        ),
    )

    assert proven[0].outcome == CHECK_PASSED
    assert older[0].outcome == CHECK_FAILED


def test_absent_module_sealed_target_is_not_applicable(tmp_path: Path) -> None:
    """A well-formed sealed step for an absent module stays inapplicable."""
    step = _marked(
        _step(
            step_id="fixture-sealed-billing",
            check=_check("modules/billing/_settings.py", requires_modules=("billing",)),
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_NOT_APPLICABLE


def test_inapplicable_declaration_failures_tolerate_a_checkless_step() -> None:
    """The pre-applicability adjudication reports nothing without a check."""
    from quickscale_core.contracts._adoption_contains import (
        inapplicable_declaration_failures,
    )

    assert inapplicable_declaration_failures(_step(), package="example") == ()


def test_loader_refuses_malformed_sealed_targets() -> None:
    """Wrong-module and optional modaless sealed shapes refuse at parse."""
    from quickscale_core.manifest import ManifestError
    from quickscale_core.manifest._loader_contract_checks import (
        _parse_contract_content_check,
    )

    wrong_module = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["blog"],
    }
    optional = {
        "path": "modules/billing/_settings.py",
        "requires_modules": ["billing"],
        "optional": True,
    }
    for raw_check in (wrong_module, optional):
        with pytest.raises(ManifestError, match="sealed-module"):
            _parse_contract_content_check(raw_check, "content_check")


def test_unresolvable_multiple_mode_target_fails_before_applicability(
    tmp_path: Path,
) -> None:
    """Mode-count refusal is path-independent when the module is absent."""
    step = _marked(
        _step(
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="{bogus}/settings.py",
                        contains="X",
                        sha256=hashlib.sha256(b"X\n").hexdigest(),
                    ),
                ),
                requires_modules=("billing",),
            )
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_FAILED
    assert "mode" in result.reason


def test_adopted_recheck_refuses_marked_embedded_text_when_module_absent(
    tmp_path: Path,
) -> None:
    """The adopted recheck path applies the embedded policy too."""
    _write_embedded_billing(tmp_path)
    step = _marked(
        _step(
            step_id="fixture-adopted-marked",
            check=_check("modules/billing/_settings.py", contains="BILLING_ENABLED"),
        )
    )

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="example",
        installed_modules=(),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert results
    assert all(result.outcome == CHECK_FAILED for result in results)
    assert "embedded" in results[0].reason


def test_adopted_recheck_refuses_multiple_modes_when_module_absent(
    tmp_path: Path,
) -> None:
    """The adopted recheck path refuses multiple modes too."""
    step = _marked(
        _step(
            step_id="fixture-adopted-multi",
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="modules/billing/_settings.py",
                        contains="BILLING_ENABLED",
                        sha256=hashlib.sha256(b"BILLING_ENABLED = True\n").hexdigest(),
                    ),
                )
            ),
        )
    )

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="example",
        installed_modules=(),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert results
    assert all(result.outcome == CHECK_FAILED for result in results)
    assert "mode" in results[0].reason


def test_unresolvable_malformed_sealed_shape_fails_before_applicability(
    tmp_path: Path,
) -> None:
    """An optional sealed shape refuses even when its path cannot expand."""
    step = _marked(
        _step(
            step_id="fixture-sealed-bogus",
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="modules/billing/{bogus}/_settings.py", optional=True
                    ),
                ),
                requires_modules=("billing",),
            ),
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_FAILED
    assert "optional" in result.reason


def test_adopted_zero_mode_host_target_yields_one_failure(tmp_path: Path) -> None:
    """One adopted target yields one policy failure, never a sealed duplicate."""
    step = _step(
        step_id="fixture-adopted-host",
        check=_check("example/settings.py"),
    )

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="example",
        installed_modules=(),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert len(results) == 1
    assert results[0].outcome == CHECK_FAILED
    assert "mode" in results[0].reason


def test_adopted_unresolvable_malformed_sealed_shape_fails(tmp_path: Path) -> None:
    """The adopted recheck refuses an unresolvable optional sealed shape."""
    step = _marked(
        _step(
            step_id="fixture-adopted-sealed-bogus",
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="modules/billing/{bogus}/_settings.py", optional=True
                    ),
                )
            ),
        )
    )

    results = check_manual_step_contents(
        [step],
        tmp_path,
        package="example",
        installed_modules=(),
        adopted_steps=[step.id],
        include_adopted_module_checks=True,
    )

    assert len(results) == 1
    assert results[0].outcome == CHECK_FAILED
    assert "optional" in results[0].reason


def test_non_normalized_path_fails_when_module_absent(tmp_path: Path) -> None:
    """A duplicate-separator path refuses before applicability."""
    step = _marked(
        _step(
            step_id="fixture-slash-path",
            check=ContractContentCheck(
                targets=(
                    ContentCheckTarget(
                        path="modules//billing/_settings.py",
                        contains="BILLING_ENABLED",
                    ),
                ),
                requires_modules=("billing",),
            ),
        )
    )

    result = _result(step, tmp_path, package="example", installed_modules=())

    assert result.outcome == CHECK_FAILED
    assert "segments" in result.reason
