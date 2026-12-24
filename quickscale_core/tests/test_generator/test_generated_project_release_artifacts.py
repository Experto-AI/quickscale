"""Regression tests for the generated project's release artifacts.

These hold the defect classes closed by the change: the rendered README must not
present the development Compose stack as production, its YAML examples must
parse, its commands must not overwrite a generated file, the rendered Docker
build must not carry local backups or an installed frontend dependency tree,
the rendered dependencies must declare the Redis cache client, and every action
in the rendered CI workflow must stay pinned by full commit SHA.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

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
    from quickscale_core.generator.project_blocks import (
        render_project_block_content,
    )

    _blocks = render_project_block_content([], package_name="testproject")
    context.update(
        {
            "compose_frontend_install": _blocks.compose_frontend_install,
            "dockerfile_frontend_install": _blocks.dockerfile_frontend_install,
            "dockerfile_frontend_build_output": (
                _blocks.dockerfile_frontend_build_output
            ),
        }
    )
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
    assert ".quickscale/remove-recovery/" in entries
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
    # The removal recovery store holds local preimages, including a copy of
    # `.env`, so the build context must omit it while a removal is unfinished.
    assert _excluded_from_build_context(
        ".quickscale/remove-recovery/record.yml", patterns
    )
    assert _excluded_from_build_context(
        ".quickscale/remove-recovery/preimages/dotenv", patterns
    )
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

    (tmp_path / ".dockerignore").write_text(_render(".dockerignore.j2"))
    (tmp_path / ".gitignore").write_text(_render(".gitignore.j2"))
    steps = {step.id: step for step in load_project_contract_vintage().steps}

    results = check_contract_content(
        steps["sa494-local-settings-build-exclusions"],
        tmp_path,
        package="testproject",
    )
    assert results
    assert all(result.passed for result in results), results
    # The removal-recovery ignore change is informational: the runtime removal
    # guard checks the effective .dockerignore rule, including later exceptions.
    assert steps["sa507-removal-recovery-ignores-v2"].step_class == "informational"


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


def test_rendered_makefile_rehearses_the_production_image_locally() -> None:
    """The generated Makefile builds and runs the production image locally."""
    output = _render("Makefile.j2")

    assert "prod-local: ## " in output
    assert "PROD_LOCAL_DB ?= testproject_prodlocal" in output
    assert "PROD_LOCAL_DB_ROLE ?= quickscale_runtime_prodlocal" in output
    assert "PROD_LOCAL_READY_TIMEOUT ?= 120" in output
    assert "must not be the development database" in output
    assert "must not be the development runtime role" in output
    assert "PROD_LOCAL_DB_ROLE must not be empty" in output
    assert "must end with _prodlocal" in output
    assert "63-byte identifier limit" in output
    assert "already exists but is not rehearsal-owned" in output
    assert "COMMENT ON DATABASE" in output
    assert "COMMENT ON ROLE" in output
    assert "PROD_LOCAL_PROBE_TIMEOUT" in output
    assert "docker build --build-arg INSTALL_DEV=false" in output
    assert "docker compose exec -T db psql" in output
    assert '-c "CREATE DATABASE' in output
    assert "--env-file .env --env-file .env.prod.local" in output
    assert "./predeploy.sh" in output
    assert "./start.sh" in output
    assert "/ready/" in output
    assert "PROD_LOCAL_PROBE :=" in output
    assert "http.client.HTTPConnection" in output
    assert "response.status == 200" in output
    assert "time.monotonic()" in output
    assert "subprocess.run" in output
    assert ".env.*.local" in _ignore_entries(".gitignore.j2")


_FAKE_DOCKER = r"""#!/bin/sh
printf '%s\n' "$*" >> "$DOCKER_LOG"
case "$1" in
  compose)
    shift
    if [ "$1" = "exec" ]; then
      case "$*" in
        *"SELECT 1 FROM pg_database"*) printf '%s\n' "${FAKE_DB_EXISTS-0}" ;;
        *"SELECT 1 FROM pg_roles"*) printf '%s\n' "${FAKE_ROLE_EXISTS-0}" ;;
        *"shobj_description"*"pg_database"*) printf '%s\n' "${FAKE_DB_OWNER:-}" ;;
        *"pg_authid"*) printf '%s\n' "${FAKE_ROLE_OWNER:-}" ;;
      esac
      exit 0
    fi
    case "$1" in
      up) exit 0 ;;
      ps) printf 'fake-container\n'; exit 0 ;;
    esac
    exit 0 ;;
  inspect)
    case "$*" in
      *NetworkSettings*) printf 'fake-network\n' ;;
      *) printf 'true\n' ;;
    esac
    exit 0 ;;
  exec)
    sleep "${FAKE_PROBE_SLEEP:-0}"
    exit "${FAKE_PROBE_EXIT:-0}" ;;
  run)
    case "$*" in
      *predeploy.sh*) [ "${FAKE_PREDEPLOY_FAIL:-0}" = "1" ] && exit 1 ;;
    esac
    exit 0 ;;
  *) exit 0 ;;
esac
"""


def _run_prod_local_with_fake_docker(
    root: Path, *, timeout: int = 120, extra_env: dict[str, str] | None = None
) -> tuple[subprocess.CompletedProcess[str], str]:
    project = root / "project"
    project.mkdir(parents=True)
    (project / ".env").write_text(
        "DATABASE_URL=postgresql://postgres:postgres@localhost:5432/testproject\n"
    )
    (project / ".env.prod.local").write_text(
        "ALLOWED_HOSTS=localhost\nQS_RUNTIME_DB_PASSWORD=rehearsal-password\n"
    )
    (project / "Makefile").write_text(_render("Makefile.j2"))
    stub_dir = root / "bin"
    stub_dir.mkdir()
    docker = stub_dir / "docker"
    docker.write_text(_FAKE_DOCKER)
    docker.chmod(0o755)
    log = root / "docker.log"
    environment = {
        **os.environ,
        "PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
        "DOCKER_LOG": str(log),
    }
    if extra_env:
        environment.update(extra_env)
    result = subprocess.run(
        ["make", "-f", "Makefile", "prod-local", f"PROD_LOCAL_READY_TIMEOUT={timeout}"],
        cwd=project,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return result, log.read_text() if log.exists() else ""


def _prod_local_probe_code() -> str:
    """Return the readiness probe's Python source from the rendered Makefile."""
    match = re.search(
        r"^PROD_LOCAL_PROBE := (.+)$", _render("Makefile.j2"), re.MULTILINE
    )
    assert match, "the rendered Makefile must carry the readiness probe"
    return match.group(1)


def _probe_handler(status: int, delay: float = 0.0) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
            if delay:
                time.sleep(delay)
            self.send_response(status)
            if status == 302:
                self.send_header("Location", "/ok")
            self.end_headers()
            self.wfile.write(b"OK")

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


def _run_probe(port: int) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "PORT": str(port)}
    return subprocess.run(
        [sys.executable, "-c", _prod_local_probe_code()],
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def test_prod_local_readiness_probe_requires_a_direct_http_200() -> None:
    """The probe accepts only a direct 200, never a 204 or a redirect."""
    for status, expected in ((200, 0), (204, 1), (302, 1)):
        server = HTTPServer(("127.0.0.1", 0), _probe_handler(status))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            result = _run_probe(server.server_address[1])
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
        assert result.returncode == expected, (status, result.stderr)

    stalled_server = HTTPServer(("127.0.0.1", 0), _probe_handler(200, delay=6))
    stalled_thread = Thread(target=stalled_server.serve_forever, daemon=True)
    stalled_thread.start()
    try:
        stalled = _run_probe(stalled_server.server_address[1])
    finally:
        stalled_server.shutdown()
        stalled_server.server_close()
        stalled_thread.join(timeout=10)
    assert stalled.returncode != 0, "a stalled /ready/ must fail the probe"


def test_prod_local_guards_refuse_development_targets_before_docker(
    tmp_path: Path,
) -> None:
    """Empty or development database/role choices fail before any Docker call."""
    cases = (
        ({"PROD_LOCAL_DB": ""}, "PROD_LOCAL_DB must not be empty"),
        ({"PROD_LOCAL_DB_ROLE": ""}, "PROD_LOCAL_DB_ROLE must not be empty"),
        ({"PROD_LOCAL_DB": "testproject"}, "must not be the development database"),
        (
            {"PROD_LOCAL_DB_ROLE": "quickscale_runtime"},
            "must not be the development runtime role",
        ),
    )
    for index, (environment, message) in enumerate(cases):
        result, docker_log = _run_prod_local_with_fake_docker(
            tmp_path / f"guard-{index}", extra_env=environment
        )
        assert result.returncode != 0, message
        assert message in result.stderr + result.stdout
        assert docker_log == "", docker_log


def test_prod_local_refuses_an_unowned_existing_database_or_role(
    tmp_path: Path,
) -> None:
    """An existing target without the rehearsal marker is never dropped or altered."""
    db_result, db_log = _run_prod_local_with_fake_docker(
        tmp_path / "unowned-db",
        extra_env={"FAKE_DB_EXISTS": "1", "FAKE_DB_OWNER": "retained"},
    )
    assert db_result.returncode != 0
    assert "already exists but is not rehearsal-owned" in (
        db_result.stderr + db_result.stdout
    )
    assert "DROP DATABASE" not in db_log

    role_result, role_log = _run_prod_local_with_fake_docker(
        tmp_path / "unowned-role",
        extra_env={
            "FAKE_DB_EXISTS": "0",
            "FAKE_ROLE_EXISTS": "1",
            "FAKE_ROLE_OWNER": "retained",
        },
    )
    assert role_result.returncode != 0
    assert "already exists but is not rehearsal-owned" in (
        role_result.stderr + role_result.stdout
    )
    assert "predeploy.sh" not in role_log


def test_prod_local_rejects_late_and_stalled_readiness(tmp_path: Path) -> None:
    """A just-late 200 or a stalled probe fails within the elapsed budget."""
    late_start = time.monotonic()
    late, _ = _run_prod_local_with_fake_docker(
        tmp_path / "late",
        timeout=1,
        extra_env={"FAKE_PROBE_SLEEP": "1.2", "FAKE_PROBE_EXIT": "0"},
    )
    late_elapsed = time.monotonic() - late_start
    assert late.returncode != 0
    assert "did not answer HTTP 200 within 1 seconds" in late.stderr + late.stdout
    assert late_elapsed < 3

    stalled_start = time.monotonic()
    stalled, _ = _run_prod_local_with_fake_docker(
        tmp_path / "stalled",
        timeout=1,
        extra_env={"FAKE_PROBE_SLEEP": "3", "FAKE_PROBE_EXIT": "1"},
    )
    stalled_elapsed = time.monotonic() - stalled_start
    assert stalled.returncode != 0
    assert "did not answer HTTP 200 within 1 seconds" in stalled.stderr + stalled.stdout
    assert stalled_elapsed < 3


def test_prod_local_marks_a_new_role_after_a_failed_predeploy(
    tmp_path: Path,
) -> None:
    """A role created before a preflight refusal is marked for the retry."""
    failed, failed_log = _run_prod_local_with_fake_docker(
        tmp_path / "failed-first-run",
        extra_env={
            "FAKE_PREDEPLOY_FAIL": "1",
            "FAKE_DB_EXISTS": "",
            "FAKE_ROLE_EXISTS": "",
        },
    )
    assert failed.returncode != 0
    assert "COMMENT ON ROLE" in failed_log

    retry, _ = _run_prod_local_with_fake_docker(
        tmp_path / "retry",
        extra_env={
            "FAKE_ROLE_EXISTS": "1",
            "FAKE_ROLE_OWNER": "quickscale prod-local rehearsal",
        },
    )
    assert retry.returncode == 0, retry.stderr


def test_prod_local_control_reaches_success_with_the_fake_docker(
    tmp_path: Path,
) -> None:
    """The control path proves the harness can reach the success branch."""
    result, _ = _run_prod_local_with_fake_docker(tmp_path / "success", timeout=5)
    assert result.returncode == 0, result.stderr
    assert "answered HTTP 200 from the production image" in result.stdout


def test_adoption_witness_accepts_the_emitted_prod_local_rehearsal(
    tmp_path: Path,
) -> None:
    """The packaged prod-local step verifies against the emitted files."""
    from quickscale_core.contracts.adoption_checks import check_contract_content
    from quickscale_core.manifest import load_project_contract_vintage

    step = next(
        step
        for step in load_project_contract_vintage().steps
        if step.id == "makefile-prod-local-rehearsal"
    )
    (tmp_path / "Makefile").write_text(_render("Makefile.j2"))
    (tmp_path / ".env.example").write_text(_render(".env.example.j2"))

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
