"""Regression tests for the generated project's release artifacts.

These hold the defect classes closed by the change: the rendered README must not
present the development Compose stack as production, its YAML examples must
parse, its commands must not overwrite a generated file, the rendered Docker
build must not carry local backups or an installed frontend dependency tree,
the rendered dependencies must declare the Redis cache client, and every action
in the rendered CI workflow must stay pinned by full commit SHA.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

import quickscale_core
from quickscale_core.generator.generator import get_generator_emission_mapping
from quickscale_core.generator.runtime_database import runtime_db_template_context
from quickscale_core.generator.runtime_pins import (
    DJANGO_CI_MATRIX_VERSION,
    DJANGO_CONSTRAINT,
    POSTGRES_DOCKER_TAG,
    POSTGRES_PATCH_VERSION,
    POSTGRES_VERSION,
    PYTHON_CONSTRAINT,
    PYTHON_DOCKER_TAG,
    PYTHON_PATCH_VERSION,
    PYTHON_VERSION,
    QS_CORE_PIN,
    QS_UI_PIN,
)
from quickscale_core.runtime._env_retirement import LOCAL_SETTINGS_FILENAMES

_TEMPLATE_DIR = (
    Path(quickscale_core.__file__).resolve().parent / "generator" / "templates"
)

# ``owner/repo@<40 hex characters>``; a mutable tag such as ``@v6`` fails.
_PINNED_ACTION = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+@[0-9a-f]{40}$")

_WRITE_VERBS = frozenset({"cp", "mv", "tee"})
_REDIRECT = re.compile(r"(?<!>)>{1,2}\s*([^\s;|&]+)")


def _render(template_name: str, **overrides: object) -> str:
    """Render one generated-project template with the generator's sample context."""
    environment = Environment(
        loader=FileSystemLoader(str(_TEMPLATE_DIR)),
        keep_trailing_newline=True,
    )
    context: dict[str, object] = {
        "project_name": "testproject",
        "package_name": "testproject",
        "theme": "showcase_react",
        "python_version": PYTHON_VERSION,
        "python_patch_version": PYTHON_PATCH_VERSION,
        "python_constraint": PYTHON_CONSTRAINT,
        "python_docker_tag": PYTHON_DOCKER_TAG,
        "django_constraint": DJANGO_CONSTRAINT,
        "django_ci_version": DJANGO_CI_MATRIX_VERSION,
        "postgres_version": POSTGRES_VERSION,
        "postgres_patch_version": POSTGRES_PATCH_VERSION,
        "postgres_docker_tag": POSTGRES_DOCKER_TAG,
        "quickscale_core_pin": QS_CORE_PIN,
        "quickscale_ui_pin": QS_UI_PIN,
        "local_settings_filenames": LOCAL_SETTINGS_FILENAMES,
        **runtime_db_template_context("testproject"),
        "selected_modules": None,
    }
    context.update(overrides)
    return environment.get_template(template_name).render(context)


def _fenced_blocks(markdown: str, language: str) -> list[str]:
    """Return the contents of every fenced code block in *language*."""
    pattern = re.compile(rf"```{language}\n(.*?)```", re.DOTALL)
    return pattern.findall(markdown)


def _write_destinations(command_block: str) -> set[str]:
    """Return every path an example command writes, without executing it."""
    destinations: set[str] = set()
    for line in command_block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            tokens = shlex.split(stripped, comments=True)
        except ValueError:
            continue
        for index, token in enumerate(tokens):
            if token not in _WRITE_VERBS:
                continue
            operands = [
                operand
                for operand in tokens[index + 1 :]
                if not operand.startswith("-")
            ]
            if token == "tee":
                destinations.update(operands)
            elif len(operands) >= 2:
                destinations.add(operands[-1])
        for match in _REDIRECT.finditer(stripped):
            destination = match.group(1)
            if not destination.startswith("$"):
                destinations.add(destination)
    return destinations


def _normalize(path: str) -> str:
    """Normalize a project-relative path for comparison with emitted paths."""
    return path.strip("'\"").removeprefix("./").rstrip("/")


def _ignore_entries(template_name: str) -> list[str]:
    """Return the non-comment entries of a rendered generated ignore file."""
    return [
        line.strip()
        for line in _render(template_name).splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]


def _dockerignore_regex(pattern: str) -> str:
    """Translate one emitted ``.dockerignore`` pattern to a full-path regex.

    Covers the forms the generated file emits — literal text, ``*`` and ``?``
    within one path segment, ``[...]`` character classes, and ``**/``
    matching zero or more leading directories — and nothing else.  The
    generated file emits no ``!`` exception, so the membership helper fails
    loudly on one instead of claiming Docker semantics it does not implement.
    """
    parts: list[str] = []
    index = 0
    while index < len(pattern):
        if pattern.startswith("**/", index):
            parts.append(r"(?:[^/]+/)*")
            index += 3
        elif pattern.startswith("**", index):
            parts.append(r".*")
            index += 2
        elif pattern[index] == "*":
            parts.append(r"[^/]*")
            index += 1
        elif pattern[index] == "?":
            parts.append(r"[^/]")
            index += 1
        elif pattern[index] == "[":
            end = pattern.find("]", index + 1)
            assert end != -1, f"unterminated character class in {pattern!r}"
            parts.append(pattern[index : end + 1])
            index = end + 1
        else:
            parts.append(re.escape(pattern[index]))
            index += 1
    return "".join(parts)


def _excluded_from_build_context(relative_path: str, patterns: list[str]) -> bool:
    """Whether Docker would omit *relative_path* from the build context.

    Patterns are anchored at the context root, as Docker's own matcher is, so
    the template writes ``**/`` where a nested match is wanted.  A pattern
    that matches a file or any parent directory excludes the path.
    """
    parts = relative_path.split("/")
    candidates = ["/".join(parts[:depth]) for depth in range(1, len(parts) + 1)]
    for pattern in patterns:
        assert not pattern.startswith("!"), (
            "the build-context helper does not implement .dockerignore exception lines"
        )
        regex = _dockerignore_regex(pattern.removeprefix("/").removesuffix("/"))
        if any(re.fullmatch(regex, candidate) for candidate in candidates):
            return True
    return False


def test_write_destination_scanner_detects_a_clobbering_example() -> None:
    """Control: the scanner catches the ``.env`` overwrite this change removes."""
    assert _write_destinations("cp .env.example .env\n") == {".env"}


def test_every_rendered_readme_yaml_block_parses() -> None:
    """A generated README example must be valid YAML, not tab-indented text."""
    blocks = _fenced_blocks(_render("README.md.j2"), "yaml")

    assert blocks, "expected at least one fenced yaml example"
    for block in blocks:
        parsed = yaml.safe_load(block)
        assert isinstance(parsed, dict)


def test_rendered_readme_examples_do_not_overwrite_generated_files() -> None:
    """No rendered example may copy over a file the generator already emitted."""
    generated = {
        _normalize(path) for path in get_generator_emission_mapping(_TEMPLATE_DIR)
    }
    assert ".env" in generated

    clobbered: set[str] = set()
    for block in _fenced_blocks(_render("README.md.j2"), "bash"):
        clobbered.update(
            destination
            for destination in _write_destinations(block)
            if _normalize(destination) in generated
        )

    assert clobbered == set(), (
        "README examples overwrite generated files: " + ", ".join(sorted(clobbered))
    )


def test_rendered_readme_labels_compose_as_local_development() -> None:
    """The development Compose stack must not be presented as production."""
    output = _render("README.md.j2")

    assert "are ready for production use" not in output
    dock_section = " ".join(
        output.split("### Docker (Local Development)", 1)[1].split()
    )
    assert "`docker-compose.yml` is a" in dock_section
    assert "local development stack" in dock_section
    assert "not a production deployment" in dock_section


def test_rendered_dockerignore_excludes_backups_but_keeps_the_wheel_cache() -> None:
    """Local dumps stay out of the image; the local-wheel cache stays in."""
    entries = {
        line.strip()
        for line in _render(".dockerignore.j2").splitlines()
        if line.strip() and not line.startswith("#")
    }

    assert ".quickscale/backups/" in entries
    assert ".quickscale/*.lock" in entries
    # A project pinned to a locally built quickscale-core wheel installs from
    # `.quickscale/wheels/`, so the whole directory must not be excluded.
    assert ".quickscale/" not in entries
    assert ".quickscale/wheels/" not in entries
    assert "COPY . ." in _render("Dockerfile.j2")


def test_rendered_gitignore_ignores_the_vite_build_output() -> None:
    """A Vite build lands in ``static/frontend/`` and must not dirty the tree."""
    entries = {
        line.strip()
        for line in _render(".gitignore.j2").splitlines()
        if line.strip() and not line.startswith("#")
    }

    assert "/static/frontend/" in entries


def test_rendered_ignore_files_cover_every_supported_local_settings_input() -> None:
    """Both ignore files derive their local-config entries from one runtime list."""
    from decouple import AutoConfig

    # python-decouple is the authority on which local settings files the
    # generated settings read; the runtime list mirrors its own order.
    assert LOCAL_SETTINGS_FILENAMES == tuple(AutoConfig.SUPPORTED)

    dockerignore = _ignore_entries(".dockerignore.j2")
    gitignore = _ignore_entries(".gitignore.j2")
    for filename in LOCAL_SETTINGS_FILENAMES:
        for directory in ("", "testproject/", "testproject/settings/"):
            assert f"{directory}{filename}" in dockerignore
        assert filename in gitignore


def test_emitted_build_context_excludes_local_settings_and_keeps_deployment_inputs() -> (
    None
):
    """A Docker build of the emitted project keeps every deployment input.

    The dummy local files stand in for a developer's `settings.ini` and `.env`
    at the project root and beside the settings package, the two places
    python-decouple can find them.
    """
    emitted = set(
        get_generator_emission_mapping(_TEMPLATE_DIR, package_name="testproject")
    )
    patterns = _ignore_entries(".dockerignore.j2")

    deployment_inputs = (
        "manage.py",
        "start.sh",
        "predeploy.sh",
        "Dockerfile",
        "docker-compose.yml",
        "pyproject.toml",
        "poetry.lock",
        ".env.example",
        "db/init.sql",
        "scripts/lint.sh",
        "templates/base.html",
        "frontend/package.json",
        "testproject/settings/base.py",
    )
    for path in deployment_inputs:
        assert path in emitted, f"not an emitted path: {path}"
        assert not _excluded_from_build_context(path, patterns), path

    for filename in LOCAL_SETTINGS_FILENAMES:
        for directory in ("", "testproject/", "testproject/settings/"):
            secret = f"{directory}{filename}"
            assert _excluded_from_build_context(secret, patterns), secret

    assert not _excluded_from_build_context("testproject/settings/local.py", patterns)
    # Vite reads its own env file while the frontend-builder stage runs; it is
    # a build input, not a Django local-settings file, so it stays visible.
    assert not _excluded_from_build_context("frontend/.env", patterns)
    assert not _excluded_from_build_context("frontend/.env.local", patterns)


def test_emitted_build_context_excludes_installed_frontend_dependencies() -> None:
    """An installed frontend dependency tree stays out of the Docker context.

    Docker anchors ``.dockerignore`` patterns at the context root, so the root
    ``node_modules/`` rule alone leaves ``frontend/node_modules`` in the build
    context; the nested rule keeps pnpm's host store out of the image.
    """
    emitted = set(
        get_generator_emission_mapping(_TEMPLATE_DIR, package_name="testproject")
    )
    patterns = _ignore_entries(".dockerignore.j2")

    assert "frontend/package.json" in emitted
    assert {"node_modules/", "**/node_modules"} <= set(patterns)
    assert _excluded_from_build_context("node_modules", patterns)
    assert _excluded_from_build_context("frontend/node_modules", patterns)
    assert _excluded_from_build_context("frontend/node_modules/.cache/x", patterns)
    assert not _excluded_from_build_context("frontend/package.json", patterns)
    assert not _excluded_from_build_context("frontend/src/index.css", patterns)


def test_rendered_compose_builds_from_the_root_dockerignore() -> None:
    """The backend build context is the project root the .dockerignore covers."""
    compose = yaml.safe_load(_render("docker-compose.yml.j2"))
    build = compose["services"]["backend"]["build"]

    assert build["context"] == "."
    assert build["dockerfile"] == "Dockerfile"


def test_adoption_witness_accepts_the_emitted_ignore_files(
    tmp_path: Path,
) -> None:
    """The packaged manual step verifies against the fresh emitted files."""
    from quickscale_core.contracts.adoption_checks import check_contract_content
    from quickscale_core.manifest import load_project_contract_vintage

    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "sa494-local-settings-build-exclusions"
    )
    (tmp_path / ".dockerignore").write_text(_render(".dockerignore.j2"))
    (tmp_path / ".gitignore").write_text(_render(".gitignore.j2"))

    results = check_contract_content(step, tmp_path, package="testproject")

    assert results
    assert all(result.passed for result in results), results


def test_adoption_witness_accepts_the_emitted_node_modules_exclusion(
    tmp_path: Path,
) -> None:
    """The packaged nested-node_modules step verifies against the emitted file."""
    from quickscale_core.contracts.adoption_checks import check_contract_content
    from quickscale_core.manifest import load_project_contract_vintage

    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "dockerignore-nested-node-modules"
    )
    (tmp_path / ".dockerignore").write_text(_render(".dockerignore.j2"))

    results = check_contract_content(step, tmp_path, package="testproject")

    assert results
    assert all(result.passed for result in results), results


def test_rendered_pyproject_declares_the_redis_cache_client() -> None:
    """RedisCache needs the redis client in the runtime dependency group."""
    output = _render("pyproject.toml.j2")
    runtime_dependencies = output.split("[tool.poetry.group.dev.dependencies]", 1)[0]

    assert re.search(r'^redis = "\^[0-9]', runtime_dependencies, re.MULTILINE)


def test_rendered_ci_workflow_pins_every_action_by_full_sha() -> None:
    """Every ``uses:`` must name a 40-hex commit, never a mutable tag."""
    workflow = yaml.safe_load(_render("github/workflows/ci.yml.j2"))
    references = [
        step["uses"]
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if "uses" in step
    ]

    assert references
    for reference in references:
        assert _PINNED_ACTION.fullmatch(reference), (
            f"unpinned action reference: {reference}"
        )
