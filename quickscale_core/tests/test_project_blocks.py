"""Tests for the generated-project managed regions.

Each test exercises the production renderer and the marker-paired sync that
``quickscale apply``/``update``/``remove`` run, not a hand-built fixture.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from quickscale_core.generator.project_blocks import (
    CI_JOBS_REGION_TITLE,
    CI_STEPS_REGION_TITLE,
    CI_TEST_ENV_REGION_TITLE,
    CI_WORKFLOW_RELATIVE_PATH,
    COMPOSE_FRONTEND_INSTALL_REGION_TITLE,
    COMPOSE_REGION_TITLE,
    COMPOSE_RELATIVE_PATH,
    DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE,
    DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE,
    DOCKERFILE_RELATIVE_PATH,
    MAKEFILE_RELATIVE_PATH,
    MAKE_REGION_TITLE,
    REGION_FILE_MISSING,
    REGION_MARKERS_MISSING,
    REGION_MARKERS_PRESENT,
    REGIONS,
    ProjectBlockRegionError,
    inspect_project_block_regions,
    region_body_from_text,
    render_project_block_content,
    sync_project_block_regions,
)

_ALL_MODULES = [
    "analytics",
    "auth",
    "backups",
    "billing",
    "blog",
    "crm",
    "forms",
    "listings",
    "notifications",
    "orgs",
    "social",
    "storage",
]


def test_render_includes_each_modules_declared_blocks() -> None:
    content = render_project_block_content(_ALL_MODULES, package_name="demo")

    assert "QS_MODULE_PHONY := check-tenant-isolation test-tenant-isolation" in (
        content.make
    )
    assert "QS_TEST_ENV := QS_ALLOW_BYPASSRLS=1" in content.make
    assert 'QS_ALLOW_BYPASSRLS: "1"' in content.ci_test_env
    assert "check-tenant-isolation: ## Run tenant isolation conformance check" in (
        content.make
    )
    assert "\tQS_REQUIRE_TENANT_ISOLATION=1 poetry run pytest" in content.make
    assert "demo.settings.local" in content.ci_steps
    assert "tenant-isolation:" in content.ci_jobs
    assert "postgres:18.6" in content.ci_jobs
    for variable in (
        "STRIPE_PUBLISHABLE_KEY",
        "STRIPE_SECRET_KEY",
        "QS_BILLING_WEBHOOK_SECRET",
        "RESEND_API_KEY",
        "QS_NOTIFICATIONS_WEBHOOK_SECRET",
        "POSTHOG_API_KEY",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "QS_BACKUPS_REMOTE_ACCESS_KEY_ID",
        "QS_BACKUPS_REMOTE_SECRET_ACCESS_KEY",
    ):
        assert f"- {variable}=${{{variable}:-}}" in content.compose_environment


def test_render_uses_the_configured_env_var_name() -> None:
    content = render_project_block_content(
        ["billing"],
        {"billing": {"secret_key_env_var": "OPS_STRIPE_SECRET"}},
        package_name="demo",
    )

    assert "- OPS_STRIPE_SECRET=${OPS_STRIPE_SECRET:-}" in content.compose_environment
    assert "- STRIPE_SECRET_KEY=" not in content.compose_environment


def test_render_empty_selection_has_no_module_content() -> None:
    content = render_project_block_content([], package_name="demo")

    assert content.make == ""
    assert content.ci_test_env == ""
    assert content.ci_steps == ""
    assert content.ci_jobs == ""
    assert content.compose_environment == ""
    # The core-owned Compose frontend body renders for every module selection.
    assert content.compose_frontend_install.startswith(
        "# Use corepack without `enable` because this container runs as non-root.\n"
    )
    assert 'command: sh -c "corepack pnpm install --no-frozen-lockfile ' in (
        content.compose_frontend_install
    )
    assert "--config.fetch-retries=5 && corepack pnpm run build" in (
        content.compose_frontend_install
    )
    # The core-owned Dockerfile bodies render for every module selection.
    assert content.dockerfile_frontend_install.startswith(
        "COPY frontend/package.json frontend/pnpm-lock.yaml "
        "frontend/pnpm-workspace.yaml ./frontend/\n"
    )
    assert "timeout 600 pnpm install" in content.dockerfile_frontend_install
    assert "--config.fetch-retries=5" in content.dockerfile_frontend_install
    assert "--frozen-lockfile" in content.dockerfile_frontend_install
    assert (
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend /app/static/frontend"
        in content.dockerfile_frontend_build_output
    )


def test_unknown_project_token_fails() -> None:
    from quickscale_core.generator.project_blocks import _substitute_tokens

    with pytest.raises(ValueError, match="unknown project token"):
        _substitute_tokens("{not_a_token}", {"package_name": "demo"}, "demo")
    # A shell/GHA reference in the module's own text is not a project token.
    assert (
        _substitute_tokens(
            "${distro_codename} {package_name}", {"package_name": "demo"}, "demo"
        )
        == "${distro_codename} demo"
    )


def _seed_files(root: Path) -> None:
    """Write a minimal project with every managed-region marker pair."""
    (root / MAKEFILE_RELATIVE_PATH).write_text(
        ".DEFAULT_GOAL := help\n"
        f"# QuickScale {MAKE_REGION_TITLE} (managed)\n"
        f"# End QuickScale {MAKE_REGION_TITLE}\n"
    )
    workflow = root / CI_WORKFLOW_RELATIVE_PATH
    workflow.parent.mkdir(parents=True, exist_ok=True)
    workflow.write_text(
        "jobs:\n"
        "  test:\n"
        "    steps:\n"
        "      env:\n"
        f"        # QuickScale {CI_TEST_ENV_REGION_TITLE} (managed)\n"
        f"        # End QuickScale {CI_TEST_ENV_REGION_TITLE}\n"
        f"    # QuickScale {CI_STEPS_REGION_TITLE} (managed)\n"
        f"    # End QuickScale {CI_STEPS_REGION_TITLE}\n"
        f"  # QuickScale {CI_JOBS_REGION_TITLE} (managed)\n"
        f"  # End QuickScale {CI_JOBS_REGION_TITLE}\n"
    )
    (root / COMPOSE_RELATIVE_PATH).write_text(
        "services:\n"
        "  frontend:\n"
        f"    # QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        f"    # End QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE}\n"
        "  backend:\n"
        "    environment:\n"
        f"      # QuickScale {COMPOSE_REGION_TITLE} (managed)\n"
        f"      # End QuickScale {COMPOSE_REGION_TITLE}\n"
    )
    (root / DOCKERFILE_RELATIVE_PATH).write_text(
        "FROM node:24.22.1-slim as frontend-builder\n"
        f"# QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        f"# End QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE}\n"
        "COPY . /app\n"
        f"# QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE} (managed)\n"
        f"# End QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE}\n"
        "USER django\n"
    )


def test_sync_splices_content_at_the_marker_indentation(tmp_path: Path) -> None:
    _seed_files(tmp_path)
    content = render_project_block_content(["orgs", "billing"], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert list(result.changed) == [
        CI_WORKFLOW_RELATIVE_PATH,
        DOCKERFILE_RELATIVE_PATH,
        MAKEFILE_RELATIVE_PATH,
        COMPOSE_RELATIVE_PATH,
    ]
    assert result.missing_markers == ()
    makefile = (tmp_path / MAKEFILE_RELATIVE_PATH).read_text()
    assert "check-tenant-isolation:" in makefile
    workflow = (tmp_path / CI_WORKFLOW_RELATIVE_PATH).read_text()
    assert '        QS_ALLOW_BYPASSRLS: "1"' in workflow
    assert "    - name: Run migrations" in workflow
    assert "  tenant-isolation:" in workflow
    compose = (tmp_path / COMPOSE_RELATIVE_PATH).read_text()
    assert "      - STRIPE_SECRET_KEY=${STRIPE_SECRET_KEY:-}" in compose
    assert (
        '    command: sh -c "corepack pnpm install --no-frozen-lockfile '
        "--config.fetch-retries=5" in compose
    )
    dockerfile = (tmp_path / DOCKERFILE_RELATIVE_PATH).read_text()
    assert "COPY . /app\n" in dockerfile
    assert "timeout 600 pnpm install" in dockerfile
    assert (
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend /app/static/frontend" in dockerfile
    )


def test_sync_is_idempotent(tmp_path: Path) -> None:
    _seed_files(tmp_path)
    content = render_project_block_content(["orgs"], package_name="demo")

    sync_project_block_regions(tmp_path, content)
    assert sync_project_block_regions(tmp_path, content).changed == ()


def test_sync_leaves_a_file_without_markers_untouched(tmp_path: Path) -> None:
    makefile = tmp_path / MAKEFILE_RELATIVE_PATH
    makefile.write_text(".DEFAULT_GOAL := help\n")
    content = render_project_block_content(["orgs"], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)
    assert result.changed == ()
    assert [
        (marker.relative_path, marker.title) for marker in result.missing_markers
    ] == [(MAKEFILE_RELATIVE_PATH, MAKE_REGION_TITLE)]
    assert makefile.read_text() == ".DEFAULT_GOAL := help\n"


def test_sync_fails_on_a_half_present_marker_pair(tmp_path: Path) -> None:
    makefile = tmp_path / MAKEFILE_RELATIVE_PATH
    makefile.write_text(f"# QuickScale {MAKE_REGION_TITLE} (managed)\n")
    content = render_project_block_content(["orgs"], package_name="demo")

    with pytest.raises(ProjectBlockRegionError, match="must carry exactly one"):
        sync_project_block_regions(tmp_path, content)


def test_generated_project_regions_match_the_sync(tmp_path: Path, monkeypatch) -> None:
    """A fresh generation and the apply-side sync agree byte for byte."""
    from quickscale_core.generator.generator import ProjectGenerator

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "1")
    output = tmp_path / "demo"
    ProjectGenerator(selected_modules=_ALL_MODULES).generate("demo", output)
    content = render_project_block_content(_ALL_MODULES, package_name="demo")

    result = sync_project_block_regions(output, content)
    assert result.changed == ()
    assert result.missing_markers == ()


def test_restore_managed_region_content_preserves_outside_edits() -> None:
    """Recovery restores a region body without reverting user content."""
    from quickscale_core.generator.project_blocks import (
        restore_managed_region_content,
    )

    baseline = (
        "USER_LINE := original\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := original\n"
    )
    current = (
        "USER_LINE := operator-edit\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-operator-tail\n"
    )

    restored = restore_managed_region_content(current, baseline)

    assert "USER_LINE := operator-edit" in restored
    assert "USER_TAIL := keep-operator-tail" in restored
    assert "QS_MODULE_PHONY := old" in restored
    assert "QS_MODULE_PHONY := new" not in restored


def test_restore_reterminates_an_lf_baseline_body_to_the_crlf_current() -> None:
    """A CRLF current file gains no LF body lines from an LF baseline."""
    from quickscale_core.generator.project_blocks import (
        restore_managed_region_content,
    )

    baseline = (
        "USER_LINE := original\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := original\n"
    )
    current = (
        "USER_LINE := operator-edit\r\n"
        "# QuickScale module make targets (managed)\r\n"
        "QS_MODULE_PHONY := new\r\n"
        "# End QuickScale module make targets\r\n"
        "USER_TAIL := keep-operator-tail\r\n"
    )

    restored = restore_managed_region_content(current, baseline)

    assert restored == (
        "USER_LINE := operator-edit\r\n"
        "# QuickScale module make targets (managed)\r\n"
        "QS_MODULE_PHONY := old\r\n"
        "# End QuickScale module make targets\r\n"
        "USER_TAIL := keep-operator-tail\r\n"
    )


def test_restore_managed_region_content_refuses_a_marker_mismatch() -> None:
    from quickscale_core.generator.project_blocks import (
        ProjectBlockRegionError,
        restore_managed_region_content,
    )

    with pytest.raises(ProjectBlockRegionError, match="missing or malformed"):
        restore_managed_region_content(
            "no regions here\n",
            "# QuickScale module make targets (managed)\n"
            "# End QuickScale module make targets\n",
        )


def test_region_inspection_reports_each_marker_state(tmp_path: Path) -> None:
    _seed_files(tmp_path)
    inspections = inspect_project_block_regions(tmp_path)

    assert len(inspections) == len(REGIONS)
    assert {inspection.state for inspection in inspections} == {REGION_MARKERS_PRESENT}

    (tmp_path / MAKEFILE_RELATIVE_PATH).write_text(".DEFAULT_GOAL := help\n")
    inspections = inspect_project_block_regions(tmp_path)
    makefile_states = [
        inspection.state
        for inspection in inspections
        if inspection.relative_path == MAKEFILE_RELATIVE_PATH
    ]
    assert makefile_states == [REGION_MARKERS_MISSING]

    (tmp_path / COMPOSE_RELATIVE_PATH).unlink()
    inspections = inspect_project_block_regions(tmp_path)
    compose_states = [
        inspection.state
        for inspection in inspections
        if inspection.relative_path == COMPOSE_RELATIVE_PATH
    ]
    # Both Compose regions (module environment and frontend install) are gone.
    assert compose_states == [REGION_FILE_MISSING, REGION_FILE_MISSING]


def test_region_body_excludes_the_marker_lines() -> None:
    text = (
        "before\n"
        f"# QuickScale {MAKE_REGION_TITLE} (managed)\n"
        "RENDERED := content\n"
        f"# End QuickScale {MAKE_REGION_TITLE}\n"
        "after\n"
    )
    region = next(item for item in REGIONS if item.title == MAKE_REGION_TITLE)

    assert region_body_from_text(text, region) == "RENDERED := content"
    assert region_body_from_text("no markers\n", region) is None


def test_sync_preserves_custom_dockerfile_lines_around_the_regions(
    tmp_path: Path,
) -> None:
    """Custom lines outside the markers survive a Dockerfile region sync."""
    dockerfile = tmp_path / DOCKERFILE_RELATIVE_PATH
    dockerfile.write_text(
        "# custom before\n"
        f"# QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        "stale install body\n"
        f"# End QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE}\n"
        "# custom between\n"
        "COPY . /app\n"
        f"# QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE} (managed)\n"
        "stale output body\n"
        f"# End QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE}\n"
        "# custom after\n",
        encoding="utf-8",
    )
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == (DOCKERFILE_RELATIVE_PATH,)
    updated = dockerfile.read_text(encoding="utf-8")
    assert updated.startswith("# custom before\n")
    assert "# custom between\nCOPY . /app\n" in updated
    assert updated.endswith("# custom after\n")
    assert "stale install body" not in updated
    assert "stale output body" not in updated
    assert sync_project_block_regions(tmp_path, content).changed == ()


def test_sync_leaves_a_markerless_dockerfile_untouched(tmp_path: Path) -> None:
    """A Dockerfile with no marker pair is reported and left byte-identical."""
    dockerfile = tmp_path / DOCKERFILE_RELATIVE_PATH
    original = b"FROM python:3.14\n# operator-owned Dockerfile\n"
    dockerfile.write_bytes(original)
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == ()
    assert [
        (marker.relative_path, marker.title) for marker in result.missing_markers
    ] == [
        (DOCKERFILE_RELATIVE_PATH, DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE),
        (
            DOCKERFILE_RELATIVE_PATH,
            DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE,
        ),
    ]
    assert dockerfile.read_bytes() == original


def test_sync_fails_on_a_half_present_dockerfile_marker_pair(tmp_path: Path) -> None:
    """A lone Dockerfile start marker refuses instead of half-syncing."""
    dockerfile = tmp_path / DOCKERFILE_RELATIVE_PATH
    dockerfile.write_text(
        f"# QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        "COPY frontend/package.json ./frontend/\n",
        encoding="utf-8",
    )
    content = render_project_block_content([], package_name="demo")

    with pytest.raises(ProjectBlockRegionError, match="must carry exactly one"):
        sync_project_block_regions(tmp_path, content)


def test_sync_preserves_crlf_outside_a_changed_dockerfile_region(
    tmp_path: Path,
) -> None:
    """A CRLF Dockerfile keeps CRLF bytes on unchanged lines when a body changes."""
    dockerfile = tmp_path / DOCKERFILE_RELATIVE_PATH
    lines = [
        "# custom before",
        f"# QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE} (managed)",
        "stale install body",
        f"# End QuickScale {DOCKERFILE_FRONTEND_INSTALL_REGION_TITLE}",
        "# custom between stays CRLF",
        f"# QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE} (managed)",
        "stale output body",
        f"# End QuickScale {DOCKERFILE_FRONTEND_BUILD_OUTPUT_REGION_TITLE}",
        "# custom after",
    ]
    dockerfile.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == (DOCKERFILE_RELATIVE_PATH,)
    updated = dockerfile.read_bytes()
    assert b"# custom before\r\n" in updated
    assert b"# custom between stays CRLF\r\n" in updated
    assert updated.endswith(b"# custom after\r\n")
    assert b"stale install body" not in updated
    assert b"stale output body" not in updated
    assert updated.count(b"\n") == updated.count(b"\r\n")


def test_sync_preserves_custom_compose_lines_around_the_frontend_region(
    tmp_path: Path,
) -> None:
    """Custom lines outside the markers survive a Compose frontend sync."""
    compose = tmp_path / COMPOSE_RELATIVE_PATH
    compose.write_text(
        "services:\n"
        "  frontend:\n"
        "    # custom before\n"
        f"    # QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        "    stale command body\n"
        f"    # End QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE}\n"
        "    # custom after the region\n"
        "  backend:\n"
        "    environment:\n"
        f"      # QuickScale {COMPOSE_REGION_TITLE} (managed)\n"
        f"      # End QuickScale {COMPOSE_REGION_TITLE}\n",
        encoding="utf-8",
    )
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == (COMPOSE_RELATIVE_PATH,)
    updated = compose.read_text(encoding="utf-8")
    assert "    # custom before\n" in updated
    assert "    # custom after the region\n" in updated
    assert "stale command body" not in updated
    assert (
        '    command: sh -c "corepack pnpm install --no-frozen-lockfile '
        "--config.fetch-retries=5" in updated
    )
    assert sync_project_block_regions(tmp_path, content).changed == ()


def test_sync_leaves_a_compose_without_frontend_markers_untouched(
    tmp_path: Path,
) -> None:
    """A Compose file with no frontend pair is reported and left byte-identical."""
    compose = tmp_path / COMPOSE_RELATIVE_PATH
    original = (
        "services:\n"
        "  frontend:\n"
        '    command: sh -c "corepack pnpm install --no-frozen-lockfile '
        '--config.fetch-retries=5"\n'
        "  backend:\n"
        "    environment:\n"
        f"      # QuickScale {COMPOSE_REGION_TITLE} (managed)\n"
        f"      # End QuickScale {COMPOSE_REGION_TITLE}\n"
    )
    compose.write_text(original, encoding="utf-8")
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == ()
    assert [
        (marker.relative_path, marker.title) for marker in result.missing_markers
    ] == [(COMPOSE_RELATIVE_PATH, COMPOSE_FRONTEND_INSTALL_REGION_TITLE)]
    assert compose.read_text(encoding="utf-8") == original


def test_sync_fails_on_a_half_present_compose_frontend_marker_pair(
    tmp_path: Path,
) -> None:
    """A lone Compose frontend start marker refuses instead of half-syncing."""
    compose = tmp_path / COMPOSE_RELATIVE_PATH
    compose.write_text(
        "services:\n"
        "  frontend:\n"
        f"    # QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE} (managed)\n"
        '    command: sh -c "corepack pnpm install"\n',
        encoding="utf-8",
    )
    content = render_project_block_content([], package_name="demo")

    with pytest.raises(ProjectBlockRegionError, match="must carry exactly one"):
        sync_project_block_regions(tmp_path, content)


def test_sync_preserves_crlf_outside_a_changed_compose_frontend_region(
    tmp_path: Path,
) -> None:
    """A CRLF Compose keeps CRLF bytes on unchanged lines when a body changes."""
    compose = tmp_path / COMPOSE_RELATIVE_PATH
    lines = [
        "services:",
        "  frontend:",
        "    # custom before",
        f"    # QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE} (managed)",
        "    stale command body",
        f"    # End QuickScale {COMPOSE_FRONTEND_INSTALL_REGION_TITLE}",
        "    # custom after stays CRLF",
        "  backend:",
    ]
    compose.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))
    content = render_project_block_content([], package_name="demo")

    result = sync_project_block_regions(tmp_path, content)

    assert result.changed == (COMPOSE_RELATIVE_PATH,)
    updated = compose.read_bytes()
    assert b"    # custom before\r\n" in updated
    assert b"    # custom after stays CRLF\r\n" in updated
    assert b"stale command body" not in updated
    assert b"--config.fetch-retries=5" in updated
    assert updated.count(b"\n") == updated.count(b"\r\n")


def test_restore_compose_frontend_region_reterminates_to_crlf_current() -> None:
    """Recovery restores the Compose frontend body without mixing endings."""
    from quickscale_core.generator.project_blocks import (
        restore_managed_region_content,
    )

    title = COMPOSE_FRONTEND_INSTALL_REGION_TITLE
    baseline = (
        "services:\n"
        "  frontend:\n"
        f"    # QuickScale {title} (managed)\n"
        "    command: baseline\n"
        f"    # End QuickScale {title}\n"
    )
    current = baseline.replace("baseline", "operator edit").replace("\n", "\r\n")

    restored = restore_managed_region_content(current, baseline)

    assert restored == baseline.replace("\n", "\r\n")
    assert "operator edit" not in restored
