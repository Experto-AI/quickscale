"""Hermetic contracts for the project-contract vintage gate."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import check_project_contract_vintage as vintage
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CHECKER = REPO_ROOT / "scripts" / "check_project_contract_vintage.py"

SETTINGS_TEMPLATE = (
    "quickscale_core/src/quickscale_core/generator/templates/project_name/settings/base.py.j2"
)
START_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/start.sh.j2"
DOCKERFILE_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/Dockerfile.j2"
PYPROJECT_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/pyproject.toml.j2"
OPERATIONS_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/OPERATIONS.md.j2"
DECLARATION = "quickscale_core/src/quickscale_core/data/project_contract.yml"
DECLARATION_RELEASE = "quickscale_core/src/quickscale_core/data/contract_steps/0.90.0.yml"
SOURCE_MANIFEST = "quickscale_modules/billing/module.yml"
BUNDLED_MANIFEST = "quickscale_core/src/quickscale_core/data/manifests/billing/module.yml"

_MANIFEST_DECLARED = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: example-stripe-webhook-version\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at the current API version.\n"
)
_MANIFEST_REWORDED = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: example-stripe-webhook-version\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at the new API version.\n"
)
_MANIFEST_RENEWED = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: example-stripe-webhook-version-v2\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at the new API version.\n"
)
_MANIFEST_WITHOUT_ID = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at the current API version.\n"
)
_MANIFEST_THIRD_TEXT = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: example-stripe-webhook-version\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at a third API version.\n"
)
_ORGS_MANIFEST = (
    "name: orgs\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: example-provider-id-classification\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Classify provider-ID fields.\n"
)
_ORGS_MANIFEST_PATH = "quickscale_modules/orgs/module.yml"
_MANIFEST_COLLIDING_ID = _MANIFEST_REWORDED.replace(
    "example-stripe-webhook-version", "example-provider-id-classification"
)
_RELEASE_089 = "quickscale_core/src/quickscale_core/data/contract_steps/0.89.0.yml"
_MANIFEST_WITHOUT_VINTAGE = "name: billing\nversion: '0.89.0'\n"
_MODULE_ENTRY_089 = (
    "module_steps:\n"
    "  - module: billing\n"
    "    id: example-stripe-webhook-version\n"
    "    manual_adoption_steps:\n"
    "      - Recreate the webhook endpoint at the current API version.\n"
)
_MODULE_ENTRY_089_REWORDED = _MODULE_ENTRY_089.replace("current API version", "new API version")
_EMITTED_NEW_TEMPLATE = (
    "quickscale_core/src/quickscale_core/generator/templates/common/widget.html.j2"
)
_UNEMITTED_TEMPLATE = (
    "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/README.md"
)
_GENERATOR_PACKAGE = {
    "quickscale_core/src/quickscale_core/__init__.py": "",
    "quickscale_core/src/quickscale_core/generator/__init__.py": (
        "from quickscale_core.generator.generator import get_generator_emission_mapping\n"
    ),
    "quickscale_core/src/quickscale_core/generator/generator.py": (
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def get_generator_emission_mapping(template_root: Path) -> dict[str, str]:\n"
        "    mapping = {}\n"
        "    for path in sorted(template_root.rglob('*.j2')):\n"
        "        rel = str(path.relative_to(template_root))\n"
        "        mapping[rel[:-3]] = rel\n"
        "    return mapping\n"
    ),
}
_GENERATOR_EMPTIES_THE_MAPPING = {
    **_GENERATOR_PACKAGE,
    "quickscale_core/src/quickscale_core/generator/generator.py": (
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def get_generator_emission_mapping(template_root: Path) -> dict[str, str]:\n"
        "    return {}\n"
    ),
}
_GENERATOR_REROUTES_A_TEMPLATE = {
    **_GENERATOR_PACKAGE,
    "quickscale_core/src/quickscale_core/generator/generator.py": (
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def get_generator_emission_mapping(template_root: Path) -> dict[str, str]:\n"
        "    mapping = {}\n"
        "    for path in sorted(template_root.rglob('*.j2')):\n"
        "        rel = str(path.relative_to(template_root))\n"
        "        mapping['rerouted/' + rel[:-3]] = rel\n"
        "    return mapping\n"
    ),
}
_DECLARATION_WITH_COLLIDING_STEP = (
    "steps:\n  - id: example-provider-id-classification\n    minimum: '0.89.0'\n"
)
_MANIFEST_SHARED_NEW_ID = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: shared-new-id\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Recreate the webhook endpoint at a third API version.\n"
)
_DECLARATION_SHARED_NEW_ID = "steps:\n  - id: shared-new-id\n    minimum: '0.89.0'\n"
_CLEAN_MERGE_DECLARATION = "steps:\n  - id: shared-merge-id\n    minimum: '0.89.0'\n"
_CLEAN_MERGE_MANIFEST = (
    "name: billing\n"
    "version: '0.89.0'\n"
    "contract_vintage:\n"
    "  id: shared-merge-id\n"
    "  minimum: '0.89.0'\n"
    "  manual_adoption_steps:\n"
    "    - Reconcile the shared merge step.\n"
)
_CLEAN_MERGE_MANIFEST_OTHER_ID = _CLEAN_MERGE_MANIFEST.replace("shared-merge-id", "other-merge-id")
_GADGET_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/common/gadget.html.j2"
RUNTIME_SETTINGS = "quickscale_core/src/quickscale_core/runtime/settings.py"
RUNTIME_PRIVATE = "quickscale_core/src/quickscale_core/runtime/_error_shape.py"
_RUNTIME_DEFAULTS_BEFORE = "COMPOSED_DEFAULTS = {}\n"
_RUNTIME_DEFAULTS_AFTER = (
    "COMPOSED_DEFAULTS = {\n"
    "    'DEFAULT_RENDERER_CLASSES': ['rest_framework.renderers.JSONRenderer'],\n"
    "}\n"
)
_RUNTIME_DEFAULTS_MAIN = "COMPOSED_DEFAULTS = {'main': True}\n"
_RUNTIME_DEFAULTS_FEATURE = "COMPOSED_DEFAULTS = {'feature': True}\n"
_RUNTIME_DEFAULTS_RESOLVED = "COMPOSED_DEFAULTS = {'resolved': True}\n"
_RUNTIME_STEP_DECLARATION = "steps:\n  - id: example-runtime-defaults\n    minimum: '0.89.0'\n"
_RUNTIME_WATCH_FIELD = "runtime_watch_since: '0.89.0'\n"
_DECLARATION_WITH_RUNTIME_WATCH = _RUNTIME_WATCH_FIELD + "steps: []\n"


def _empty_hooks(repo: Path) -> Path:
    hooks = repo.parent / f"{repo.name}-empty-hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    return hooks


def _git(
    repo: Path, *args: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "tag.gpgsign=false",
            *args,
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
        env=env,
    )


def _commit(repo: Path, message: str, files: dict[str, str], *, date: int | None = None) -> str:
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")
    env = None
    if date is not None:
        stamp = f"@{date} +0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
    _git(repo, "commit", "-qm", message, env=env)
    return _git(repo, "rev-parse", "HEAD").stdout.strip()


def _stage(repo: Path, files: dict[str, str]) -> None:
    for relative, content in files.items():
        path = repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _git(repo, "add", "-A")


@pytest.fixture
def repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose starting tree already carries the declaration."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: _DECLARATION_WITH_RUNTIME_WATCH},
    )
    return repo, base


@pytest.fixture
def unwatched_runtime_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration predates the runtime watch."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: "steps: []\n"},
    )
    return repo, base


@pytest.fixture
def pre_declaration_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose starting tree predates the declaration."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(repo, "initial", {"README.md": "initial\n"})
    return repo, base


def _run(
    repo: Path, *args: str, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for name in (
        "GITHUB_BASE_REF",
        "GITHUB_EVENT_PATH",
        "PROJECT_VINTAGE_BASE_REF",
    ):
        env.pop(name, None)
    if environment:
        env.update(environment)
    return subprocess.run(
        [sys.executable, str(CHECKER), *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


@pytest.mark.parametrize(
    "template_path",
    [SETTINGS_TEMPLATE, START_TEMPLATE, DOCKERFILE_TEMPLATE],
)
def test_template_change_without_declaration_fails(
    repository: tuple[Path, str], template_path: str
) -> None:
    repo, base = repository
    commit = _commit(repo, "tweak generated settings", {template_path: "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert template_path in result.stderr
    assert DECLARATION in result.stderr
    assert f"Declare the change in {DECLARATION} under a new adoption step id" in result.stderr
    assert "Traceback" not in result.stderr


@pytest.mark.parametrize(
    "template_path",
    [SETTINGS_TEMPLATE, START_TEMPLATE, DOCKERFILE_TEMPLATE],
)
def test_template_change_with_declaration_passes(
    repository: tuple[Path, str], template_path: str
) -> None:
    repo, base = repository
    _commit(
        repo,
        "declare the template contract change",
        {
            template_path: "changed\n",
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_template_change_before_declaration_exists_is_exempt(
    pre_declaration_repository: tuple[Path, str],
) -> None:
    """Historical template changes predate the rule and do not block a PR."""
    repo, base = pre_declaration_repository
    _commit(repo, "historical template change", {SETTINGS_TEMPLATE: "old\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_introducing_commit_may_change_template_with_declaration(
    pre_declaration_repository: tuple[Path, str],
) -> None:
    """The commit that adds the declaration may also change a template."""
    repo, base = pre_declaration_repository
    _commit(
        repo,
        "introduce the declaration",
        {
            SETTINGS_TEMPLATE: "new\n",
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_template_change_with_unchanged_step_id_fails(
    repository: tuple[Path, str],
) -> None:
    """Editing the declaration without a new id leaves adopters passing."""
    repo, _ = repository
    base = _commit(
        repo,
        "declare the step",
        {DECLARATION: ("steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n")},
    )
    _commit(
        repo,
        "template change with prose-only edit",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: (
                "steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n    note: clarified\n"
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


@pytest.mark.parametrize(
    "template_path",
    [PYPROJECT_TEMPLATE, OPERATIONS_TEMPLATE],
)
def test_emission_manifest_watched_template_change_fails(
    repository: tuple[Path, str], template_path: str
) -> None:
    """The watched set follows the generator's emission mapping."""
    repo, base = repository
    commit = _commit(repo, "tweak a generated root file", {template_path: "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert template_path in result.stderr
    assert DECLARATION in result.stderr


@pytest.mark.parametrize(
    "template_path",
    [PYPROJECT_TEMPLATE, OPERATIONS_TEMPLATE],
)
def test_emission_manifest_watched_template_change_with_new_step_passes(
    repository: tuple[Path, str], template_path: str
) -> None:
    repo, base = repository
    _commit(
        repo,
        "declare the generated-root contract change",
        {
            template_path: "changed\n",
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_deleted_emitted_template_still_fails(repository: tuple[Path, str]) -> None:
    """Deleting an emitted template removes a generated file: still a change."""
    repo, _ = repository
    base = _commit(repo, "add an emitted template", {_EMITTED_NEW_TEMPLATE: "widget\n"})
    (repo / _EMITTED_NEW_TEMPLATE).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the emitted template")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _EMITTED_NEW_TEMPLATE in result.stderr


def test_deleted_unemitted_template_tree_file_passes(
    repository: tuple[Path, str],
) -> None:
    """A repo-tracking file the generator never emitted is not a contract change."""
    repo, _ = repository
    base = _commit(repo, "add a theme README", {_UNEMITTED_TEMPLATE: "notes\n"})
    (repo / _UNEMITTED_TEMPLATE).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the theme README")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_generator_code_change_without_a_step_fails(
    repository: tuple[Path, str],
) -> None:
    """A revision that stops emitting a file is a contract change."""
    repo, _ = repository
    base = _commit(
        repo,
        "introduce a generator emitting one template",
        {**_GENERATOR_PACKAGE, PYPROJECT_TEMPLATE: "poetry\n"},
    )
    _commit(repo, "stop emitting it", _GENERATOR_EMPTIES_THE_MAPPING)

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "generator emission mapping changed without a new adoption step id" in result.stderr


def test_generator_code_change_with_a_new_step_passes(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    base = _commit(
        repo,
        "introduce a generator emitting one template",
        {**_GENERATOR_PACKAGE, PYPROJECT_TEMPLATE: "poetry\n"},
    )
    _commit(
        repo,
        "stop emitting it and declare the change",
        {
            **_GENERATOR_EMPTIES_THE_MAPPING,
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_generator_destination_change_without_a_step_fails(
    repository: tuple[Path, str],
) -> None:
    """Rerouting an unchanged template to a new generated path is a contract change."""
    repo, _ = repository
    base = _commit(
        repo,
        "introduce a generator emitting one template",
        {**_GENERATOR_PACKAGE, PYPROJECT_TEMPLATE: "poetry\n"},
    )
    _commit(repo, "reroute the emitted path", _GENERATOR_REROUTES_A_TEMPLATE)

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "generator emission mapping changed without a new adoption step id" in result.stderr


def test_template_edit_before_a_later_mapping_removal_passes(
    repository: tuple[Path, str],
) -> None:
    """The endpoint diff is covered by the later step in the same range."""
    repo, _ = repository
    base = _commit(
        repo,
        "introduce a generator emitting one template",
        {**_GENERATOR_PACKAGE, _GADGET_TEMPLATE: "one\n"},
    )
    _commit(repo, "edit it without a step", {_GADGET_TEMPLATE: "two\n"})
    _commit(
        repo,
        "stop emitting it and declare the change",
        {
            **_GENERATOR_EMPTIES_THE_MAPPING,
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_template_added_before_a_later_mapping_addition_passes(
    repository: tuple[Path, str],
) -> None:
    """A template the generator did not emit yet is not a contract change."""
    repo, _ = repository
    base = _commit(repo, "generator emits nothing yet", _GENERATOR_EMPTIES_THE_MAPPING)
    _commit(repo, "add a template the generator skips", {_GADGET_TEMPLATE: "one\n"})
    _commit(
        repo,
        "start emitting it and declare the change",
        {
            **_GENERATOR_PACKAGE,
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_template_added_while_the_generator_emits_nothing_passes(
    repository: tuple[Path, str],
) -> None:
    """A file the compared revision does not emit is not a contract change yet."""
    repo, _ = repository
    base = _commit(
        repo,
        "generator emits nothing",
        {**_GENERATOR_EMPTIES_THE_MAPPING, _GADGET_TEMPLATE: "one\n"},
    )
    _commit(
        repo,
        "add pyproject.toml.j2 before the generator emits it",
        {PYPROJECT_TEMPLATE: "poetry\n"},
    )
    _commit(
        repo,
        "start emitting templates and declare the change",
        {
            **_GENERATOR_PACKAGE,
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_runtime_public_module_change_without_step_fails(
    repository: tuple[Path, str],
) -> None:
    """A change shaped like 936b8d0b needs an adoption step."""
    repo, _ = repository
    base = _commit(
        repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE}
    )
    commit = _commit(
        repo,
        "make the composed DRF defaults JSON-only",
        {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert RUNTIME_SETTINGS in result.stderr
    assert DECLARATION in result.stderr


def test_runtime_public_module_change_with_new_step_passes(
    repository: tuple[Path, str],
) -> None:
    """A runtime behavior change ships with its declared adoption step."""
    repo, _ = repository
    base = _commit(
        repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE}
    )
    _commit(
        repo,
        "declare the runtime contract change",
        {
            RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER,
            DECLARATION: _RUNTIME_STEP_DECLARATION,
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_runtime_change_before_the_watch_boundary_passes(
    unwatched_runtime_repository: tuple[Path, str],
) -> None:
    """The runtime watch is not retroactive: pre-boundary history stays exempt."""
    repo, base = unwatched_runtime_repository
    _commit(repo, "historical runtime change", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _commit(repo, "later historical runtime change", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_runtime_change_before_the_watch_boundary_passes(
    unwatched_runtime_repository: tuple[Path, str],
) -> None:
    """A pre-boundary checkout stays exempt on the pre-commit path too."""
    repo, _ = unwatched_runtime_repository
    _commit(repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _stage(repo, {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER})

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_runtime_watch_at_head_governs_the_net_diff(
    unwatched_runtime_repository: tuple[Path, str],
) -> None:
    """Endpoint semantics: the head declaration's watch governs the whole diff."""
    repo, base = unwatched_runtime_repository
    _commit(repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature rewrites the defaults", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_FEATURE})
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main rewrites the defaults", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_MAIN})
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / RUNTIME_SETTINGS).write_text(_RUNTIME_DEFAULTS_RESOLVED, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "historical merge with a resolved runtime module")
    _commit(repo, "activate the runtime watch", {DECLARATION: _DECLARATION_WITH_RUNTIME_WATCH})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert RUNTIME_SETTINGS in result.stderr


def test_runtime_change_after_the_watch_boundary_fails(
    unwatched_runtime_repository: tuple[Path, str],
) -> None:
    """Once the boundary lands, a runtime change needs its own step."""
    repo, base = unwatched_runtime_repository
    _commit(repo, "activate the runtime watch", {DECLARATION: _RUNTIME_WATCH_FIELD + "steps: []\n"})
    commit = _commit(
        repo, "runtime change without a step", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER}
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert RUNTIME_SETTINGS in result.stderr


def test_release_range_with_historical_runtime_change_passes(
    unwatched_runtime_repository: tuple[Path, str],
) -> None:
    """A release range carrying runtime commits before the runtime watch still passes."""
    repo, base = unwatched_runtime_repository
    _commit(repo, "historical runtime change", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _commit(repo, "activate the runtime watch", {DECLARATION: _DECLARATION_WITH_RUNTIME_WATCH})
    _commit(
        repo,
        "declare a post-boundary runtime change",
        {
            RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER,
            DECLARATION: _DECLARATION_WITH_RUNTIME_WATCH
            + "steps:\n  - id: example-runtime-defaults\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_runtime_private_module_refactor_passes(
    repository: tuple[Path, str],
) -> None:
    """An internal refactor stays outside the contract boundary."""
    repo, _ = repository
    base = _commit(
        repo,
        "add the private runtime module",
        {RUNTIME_PRIVATE: "def error_shape():\n    return {'code': 'x'}\n"},
    )
    _commit(
        repo,
        "refactor the private helper",
        {RUNTIME_PRIVATE: "def error_shape():\n    return {'code': 'y'}\n"},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_deleted_runtime_public_module_still_fails(
    repository: tuple[Path, str],
) -> None:
    """Removing a public runtime module is also a contract change."""
    repo, _ = repository
    base = _commit(
        repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE}
    )
    _git(repo, "rm", "-q", RUNTIME_SETTINGS)
    _git(repo, "commit", "-qm", "delete the public runtime module")
    commit = _git(repo, "rev-parse", "HEAD").stdout.strip()

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert RUNTIME_SETTINGS in result.stderr


def test_staged_runtime_change_without_step_fails(
    repository: tuple[Path, str],
) -> None:
    """The pre-commit path watches public runtime modules too."""
    repo, _ = repository
    _commit(repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _stage(repo, {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "staged changes" in result.stderr
    assert RUNTIME_SETTINGS in result.stderr


def test_staged_runtime_change_with_new_step_passes(
    repository: tuple[Path, str],
) -> None:
    """A staged runtime change and its new step pass the authorship check."""
    repo, _ = repository
    _commit(repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _stage(
        repo,
        {
            RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_AFTER,
            DECLARATION: _RUNTIME_STEP_DECLARATION,
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_merge_resolution_runtime_change_without_step_fails(
    repository: tuple[Path, str],
) -> None:
    """A merge resolution that authors a runtime change needs its own step."""
    repo, _ = repository
    _commit(repo, "add the runtime settings module", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_BEFORE})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature rewrites the defaults", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_FEATURE})
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main rewrites the defaults", {RUNTIME_SETTINGS: _RUNTIME_DEFAULTS_MAIN})
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / RUNTIME_SETTINGS).write_text(_RUNTIME_DEFAULTS_RESOLVED, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a resolved runtime module")
    commit = _git(repo, "rev-parse", "HEAD").stdout.strip()

    result = _run(repo, "--base-ref", "HEAD^1")

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert RUNTIME_SETTINGS in result.stderr
    assert RUNTIME_SETTINGS in result.stderr


def test_module_manifest_id_colliding_with_another_declaration_fails(
    repository: tuple[Path, str],
) -> None:
    """Adoption ids share one namespace across declarations and modules."""
    repo, _ = repository
    base = _commit(
        repo,
        "declare both module steps",
        {_ORGS_MANIFEST_PATH: _ORGS_MANIFEST, SOURCE_MANIFEST: _MANIFEST_DECLARED},
    )
    _commit(
        repo,
        "rename billing's step onto orgs' id",
        {SOURCE_MANIFEST: _MANIFEST_COLLIDING_ID},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


def test_declaration_step_id_collision_fails(
    repository: tuple[Path, str],
) -> None:
    """A project step cannot reuse a module's adopted id, template change or not."""
    repo, _ = repository
    base = _commit(repo, "declare the orgs step", {_ORGS_MANIFEST_PATH: _ORGS_MANIFEST})
    _commit(
        repo,
        "declare a colliding project step",
        {DECLARATION: _DECLARATION_WITH_COLLIDING_STEP},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


def test_retired_manifest_id_still_blocks_reuse(
    repository: tuple[Path, str],
) -> None:
    """A retired module's ids stay in the adoption namespace."""
    repo, _ = repository
    _commit(repo, "declare the orgs step", {_ORGS_MANIFEST_PATH: _ORGS_MANIFEST})
    (repo / _ORGS_MANIFEST_PATH).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "retire the orgs module")
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _commit(
        repo,
        "reuse the retired id for billing",
        {SOURCE_MANIFEST: _MANIFEST_COLLIDING_ID},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


@pytest.mark.parametrize("manifest_path", [SOURCE_MANIFEST, BUNDLED_MANIFEST])
def test_merge_resolution_reworded_manifest_step_passes(
    repository: tuple[Path, str], manifest_path: str
) -> None:
    """Net against the base the step is introduced in-range, so the diff credits it."""
    repo, base = repository
    _commit(repo, "main manifest step", {manifest_path: _MANIFEST_DECLARED})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature manifest step", {manifest_path: _MANIFEST_REWORDED})
    _git(repo, "checkout", "-q", "-")
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    (repo / manifest_path).write_text(_MANIFEST_THIRD_TEXT, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a resolved manifest")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_clean_merge_combining_one_id_across_branches_fails(
    repository: tuple[Path, str],
) -> None:
    """A clean merge must not combine one adopted id into two sources."""
    repo, base = repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature declares a billing step", {SOURCE_MANIFEST: _CLEAN_MERGE_MANIFEST})
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main declares a project step", {DECLARATION: _CLEAN_MERGE_DECLARATION})
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
            "-m",
            "merge feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


def test_clean_merge_with_distinct_ids_passes(
    repository: tuple[Path, str],
) -> None:
    """Combining distinct declarations is not a collision."""
    repo, base = repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature declares a billing step",
        {SOURCE_MANIFEST: _CLEAN_MERGE_MANIFEST_OTHER_ID},
    )
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main declares a project step", {DECLARATION: _CLEAN_MERGE_DECLARATION})
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
            "-m",
            "merge feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_merge_resolution_simultaneous_id_collision_fails(
    repository: tuple[Path, str],
) -> None:
    """IDs first introduced together by a resolution must not collide either."""
    repo, base = repository
    _commit(repo, "main manifest step", {SOURCE_MANIFEST: _MANIFEST_DECLARED})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature manifest step", {SOURCE_MANIFEST: _MANIFEST_REWORDED})
    _git(repo, "checkout", "-q", "-")
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    (repo / SOURCE_MANIFEST).write_text(_MANIFEST_SHARED_NEW_ID, encoding="utf-8")
    (repo / DECLARATION).write_text(_DECLARATION_SHARED_NEW_ID, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge resolves with a shared new id")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


def test_staged_simultaneous_id_collision_fails(
    repository: tuple[Path, str],
) -> None:
    """The staged check sees ids added together in the index."""
    repo, _ = repository
    _stage(
        repo,
        {
            SOURCE_MANIFEST: _MANIFEST_SHARED_NEW_ID,
            DECLARATION: _DECLARATION_SHARED_NEW_ID,
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "step id collides with another declaration" in result.stderr


def test_merge_resolution_inheriting_a_renewed_step_passes(
    repository: tuple[Path, str],
) -> None:
    """Taking a side's legitimately renewed step is an inherited change."""
    repo, base = repository
    _commit(repo, "main manifest step", {SOURCE_MANIFEST: _MANIFEST_DECLARED})
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature renews the step", {SOURCE_MANIFEST: _MANIFEST_RENEWED})
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main docs tweak", {"docs/readme.md": "hello\n"})
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
            "-m",
            "merge feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert (repo / SOURCE_MANIFEST).read_text(encoding="utf-8") == _MANIFEST_RENEWED

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_merge_resolution_keeping_an_inherited_step_passes(
    repository: tuple[Path, str],
) -> None:
    """Editing unrelated manifest metadata must not make an inherited step look new."""
    repo, base = repository
    _commit(
        repo,
        "main manifest",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED + "settings:\n  A: 1\n"},
    )
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature renews the step",
        {SOURCE_MANIFEST: _MANIFEST_RENEWED + "settings:\n  B: 1\n"},
    )
    _git(repo, "checkout", "-q", "-")
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    (repo / SOURCE_MANIFEST).write_text(
        _MANIFEST_RENEWED + "settings:\n  merged: 1\n", encoding="utf-8"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a metadata-only resolution")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_pre_commit_hook_selects_the_expanded_watched_paths() -> None:
    """The authorship-time hook triggers for everything the gate watches."""
    config = yaml.safe_load((REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    hooks = {
        hook["id"]: hook
        for repo in config["repos"]
        for hook in repo["hooks"]
        if hook.get("id") == "project-contract-vintage"
    }
    assert hooks, "the project-contract-vintage pre-commit hook is missing"
    hook = hooks["project-contract-vintage"]
    assert "generated-project" in hook["name"], "the hook label must describe the expanded gate"
    selector = re.compile(hook["files"])

    for path in (
        PYPROJECT_TEMPLATE,
        _EMITTED_NEW_TEMPLATE,
        "quickscale_core/src/quickscale_core/generator/generator.py",
        RUNTIME_SETTINGS,
        DECLARATION,
        DECLARATION_RELEASE,
        SOURCE_MANIFEST,
        BUNDLED_MANIFEST,
        _MODULE_RUNTIME,
    ):
        assert selector.match(path), f"pre-commit hook does not select {path}"


@pytest.mark.parametrize("manifest_path", [SOURCE_MANIFEST, BUNDLED_MANIFEST])
def test_module_manifest_step_text_change_without_new_id_fails(
    repository: tuple[Path, str], manifest_path: str
) -> None:
    repo, _ = repository
    base = _commit(repo, "declare the module step", {manifest_path: _MANIFEST_DECLARED})
    commit = _commit(repo, "reword the module step", {manifest_path: _MANIFEST_REWORDED})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert manifest_path in result.stderr
    assert "step text changed without a new id" in result.stderr


@pytest.mark.parametrize("manifest_path", [SOURCE_MANIFEST, BUNDLED_MANIFEST])
def test_module_manifest_step_text_change_with_new_id_passes(
    repository: tuple[Path, str], manifest_path: str
) -> None:
    repo, _ = repository
    base = _commit(repo, "declare the module step", {manifest_path: _MANIFEST_DECLARED})
    _commit(repo, "renew the module step", {manifest_path: _MANIFEST_RENEWED})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_manifest_new_step_without_id_fails(
    repository: tuple[Path, str],
) -> None:
    repo, base = repository
    _commit(repo, "declare the step without an id", {SOURCE_MANIFEST: _MANIFEST_WITHOUT_ID})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SOURCE_MANIFEST in result.stderr
    assert "manifest steps changed without a step id" in result.stderr


def test_module_manifest_removed_step_id_fails(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    base = _commit(repo, "declare the module step", {SOURCE_MANIFEST: _MANIFEST_DECLARED})
    _commit(repo, "drop the step id", {SOURCE_MANIFEST: _MANIFEST_WITHOUT_ID})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SOURCE_MANIFEST in result.stderr
    assert "manifest step id removed" in result.stderr


def test_module_manifest_unrelated_change_passes(
    repository: tuple[Path, str],
) -> None:
    """A manifest edit outside contract_vintage is not a step change."""
    repo, _ = repository
    base = _commit(repo, "declare the module step", {SOURCE_MANIFEST: _MANIFEST_DECLARED})
    _commit(
        repo,
        "tweak module metadata",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED + "settings:\n  ACCOUNT_ADAPTER: x.y\n"},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_module_manifest_step_text_change_fails(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    _commit(repo, "declare the module step", {SOURCE_MANIFEST: _MANIFEST_DECLARED})
    _stage(repo, {SOURCE_MANIFEST: _MANIFEST_REWORDED})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert SOURCE_MANIFEST in result.stderr
    assert "step text changed without a new id" in result.stderr


def test_local_ci_success_label_describes_the_expanded_gate() -> None:
    """The local gate output must not claim only template coupling."""
    script = (REPO_ROOT / "scripts" / "check_ci_locally.sh").read_text(encoding="utf-8")

    assert "Generated-project contract changes declare an adoption step id" in script
    assert "Generated-template changes declare a project-vintage edit" not in script


def test_reintroducing_a_removed_step_id_fails(
    repository: tuple[Path, str],
) -> None:
    """Reusing an id projects already recorded is not a new adoption step."""
    repo, _ = repository
    _commit(
        repo,
        "declare the step",
        {DECLARATION: ("steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n")},
    )
    base = _commit(repo, "remove the step", {DECLARATION: "steps: []\n"})
    _commit(
        repo,
        "template change reintroducing the id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: (
                "steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n"
                "    note: new contract\n"
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


def test_reintroduced_id_from_before_the_floor_tag_counts_new(
    repository: tuple[Path, str],
) -> None:
    """The sweep starts at the direct-upgrade floor tag, not at the root."""
    repo, _ = repository
    floor_declaration = "direct_upgrade_floor: '0.90.0'\nsteps: []\n"
    _commit(repo, "reset the declaration at the floor", {DECLARATION: floor_declaration})
    _floor_step = (
        "direct_upgrade_floor: '0.90.0'\nsteps:\n"
        "  - id: example-floor-step\n    minimum: '0.89.0'\n"
    )
    _commit(repo, "declare the step before the floor", {DECLARATION: _floor_step})
    base = _commit(repo, "remove the step at the floor", {DECLARATION: floor_declaration})
    _git(repo, "tag", "0.90.0", base)
    _commit(
        repo,
        "template change reintroducing the pre-floor id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: (
                "direct_upgrade_floor: '0.90.0'\nsteps:\n"
                "  - id: example-floor-step\n    minimum: '0.90.0'\n"
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_sweep_starts_at_the_floor_tag_when_head_declares_no_floor(
    repository: tuple[Path, str],
) -> None:
    """A floorless head still bounds the sweep at the literal floor tag."""
    repo, _ = repository
    _commit(
        repo,
        "declare the step before the floor",
        {DECLARATION: "steps:\n  - id: example-floor-step\n    minimum: '0.89.0'\n"},
    )
    base = _commit(repo, "remove the step at the floor", {DECLARATION: "steps: []\n"})
    _git(repo, "tag", "0.90.0", base)
    _commit(
        repo,
        "template change reintroducing the pre-floor id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: "steps:\n  - id: example-floor-step\n    minimum: '0.90.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_tagged_candidate_head_credits_its_own_steps(tmp_path: Path) -> None:
    """At the exact release tag, the candidate's own file still ships."""
    repo, base = _eligible_credit_repository(tmp_path)
    head = _commit(
        repo,
        "declare the candidate step and tag this head",
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )
    _git(repo, "tag", "0.91.0", head)

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_floorless_head_with_an_older_tag_still_uses_the_floor(
    repository: tuple[Path, str],
) -> None:
    """Snapshot selection uses the effective floor, not the raw field."""
    repo, _ = repository
    _commit(
        repo,
        "declare the step before the floor",
        {DECLARATION: "steps:\n  - id: example-floor-step\n    minimum: '0.89.0'\n"},
    )
    older = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _git(repo, "tag", "0.89.0", older)
    base = _commit(repo, "remove the step at the floor", {DECLARATION: "steps: []\n"})
    _git(repo, "tag", "0.90.0", base)
    _commit(
        repo,
        "template change reintroducing the pre-floor id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: "steps:\n  - id: example-floor-step\n    minimum: '0.90.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_index_on_a_tagged_head_is_not_the_tagged_candidate(tmp_path: Path) -> None:
    """Staged credit distinguishes the index from the tagged commit at HEAD."""
    repo, _base = _eligible_credit_repository(tmp_path)
    head = _commit(repo, "stamp down to the published release", {"VERSION": "0.90.0\n"})
    _git(repo, "tag", "-f", "0.90.0", head)
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_backfill_on_a_tagged_head_is_rejected(tmp_path: Path) -> None:
    """A staged append to the tagged release file never credits the index."""
    repo, _base = _eligible_credit_repository(tmp_path)
    head = _commit(repo, "stamp down to the published release", {"VERSION": "0.90.0\n"})
    _git(repo, "tag", "-f", "0.90.0", head)
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_IDENTITY_NEW_STEP, order=1),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "no eligible" in result.stderr or "published release" in result.stderr


def test_replayed_tip_keeps_credit_after_a_descendant_tag(tmp_path: Path) -> None:
    """Tagging a descendant does not invalidate the verified pre-tag tip."""
    repo, base = _eligible_credit_repository(tmp_path)
    tip = _commit(
        repo,
        "declare the candidate step",
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )
    _commit(repo, "descendant merge tree", {"README.md": "release\n"})
    _git(repo, "tag", "0.91.0", "HEAD")

    result = _run(repo, "--base-ref", base, "--head-ref", tip)

    assert result.returncode == 0, result.stderr


def test_declaration_only_append_to_a_published_release_fails(tmp_path: Path) -> None:
    """A new obligation filed in a published release file is a released edit."""
    repo, base = _eligible_credit_repository(tmp_path)
    _commit(
        repo,
        "append a fresh obligation to the published file",
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_IDENTITY_NEW_STEP, order=1),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "filed in a published release" in result.stderr


def test_declaration_only_append_after_an_inline_fold_into_published_file_fails(
    tmp_path: Path,
) -> None:
    """The append check applies from an inline base after the fold lands."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial inline declaration",
        {
            "VERSION": "0.91.0\n",
            DECLARATION: (
                "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\nsteps:\n"
                + _IDENTITY_STEP
            ),
        },
    )
    _git(repo, "tag", "0.90.0", base)
    _commit(
        repo,
        "fold inline steps and append a fresh obligation",
        {
            DECLARATION: "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\n",
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_IDENTITY_NEW_STEP, order=1),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "filed in a published release" in result.stderr


def test_staged_replay_on_parent_of_a_descendant_tag_credits(tmp_path: Path) -> None:
    """Staged ancestry uses HEAD: a descendant tag does not publish yet."""
    repo, base = _eligible_credit_repository(tmp_path)
    _commit(
        repo,
        "declare the candidate step",
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )
    _git(repo, "checkout", "-q", base)
    _git(repo, "checkout", "-q", "-")
    _git(repo, "tag", "0.91.0", "HEAD")
    _git(repo, "checkout", "-q", base)
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_merge_published_module_from_second_parent_fails(tmp_path: Path) -> None:
    """A staged merge resolution replacing a second parent's module vintage fails."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    index = "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\n"
    entry_v1 = (
        "steps:\n"
        + _split_step(_IDENTITY_STEP)
        + "\nmodule_steps:\n"
        + "  - module: billing\n"
        + "    id: example-stripe-webhook-version\n"
        + "    manual_adoption_steps:\n"
        + "      - Recreate the webhook endpoint at the current API version.\n"
    )
    _commit(
        repo,
        "root",
        {
            "VERSION": "0.91.0\n",
            DECLARATION: index,
            DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_STEP),
        },
    )
    _git(repo, "checkout", "-q", "-b", "release")
    release_tip = _commit(
        repo,
        "ship the billing vintage on the release branch",
        {DECLARATION_RELEASE: entry_v1},
    )
    _git(repo, "tag", "0.90.0", release_tip)
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main notes", {"README.md": "main\n"})
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-commit",
            "release",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    entry_v2 = entry_v1.replace(
        "example-stripe-webhook-version", "example-stripe-webhook-version-v2"
    ).replace("current API version", "new API version")
    (repo / DECLARATION_RELEASE).write_text(entry_v2, encoding="utf-8")
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "published module vintage 0.90.0/billing/example-stripe-webhook-version" in (
        result.stderr
    )


def test_staged_merge_next_release_step_credits_after_tagged_release_merges(
    tmp_path: Path,
) -> None:
    """A tag reachable only via MERGE_HEAD still publishes the older stem."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    index = "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\n"
    _commit(
        repo,
        "root",
        {
            "VERSION": "0.91.0\n",
            DECLARATION: index,
            DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_STEP),
        },
    )
    _git(repo, "checkout", "-q", "-b", "release")
    release_step = _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'")
    release_tip = _commit(
        repo,
        "ship the 0.91.0 step on the release branch",
        {
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n" + _split_step(release_step, order=1)
            )
        },
    )
    _git(repo, "tag", "0.91.0", release_tip)
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main notes", {"README.md": "main\n"})
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-commit",
            "release",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    next_step = _IDENTITY_NEW_STEP.replace("id: example-new-step", "id: example-next-step").replace(
        "minimum: '0.90.0'", "minimum: '0.92.0'"
    )
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.92.0.yml": (
                "steps:\n" + _split_step(next_step, order=2)
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_comment_only_declaration_edit_fails(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    _commit(
        repo,
        "declare the step",
        {DECLARATION: ("steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n")},
    )
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "staged\n",
            DECLARATION: (
                "steps:\n  - id: sa192-shared-design\n    minimum: '0.89.0'\n    note: clarified\n"
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


def test_staged_declaration_deletion_with_template_change_fails(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    (repo / DECLARATION).unlink()
    template_path = repo / SETTINGS_TEMPLATE
    template_path.parent.mkdir(parents=True, exist_ok=True)
    template_path.write_text("staged\n", encoding="utf-8")
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "staged for deletion" in result.stderr


def test_deleting_declaration_with_template_change_fails(
    repository: tuple[Path, str],
) -> None:
    """Removing the declaration alongside a template change is a violation."""
    repo, base = repository
    (repo / DECLARATION).unlink()
    template_path = repo / SETTINGS_TEMPLATE
    template_path.parent.mkdir(parents=True, exist_ok=True)
    template_path.write_text("changed\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "drop the declaration")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert DECLARATION in result.stderr


def test_deleting_declaration_alone_does_not_disable_enforcement(
    repository: tuple[Path, str],
) -> None:
    """The introduction is a monotonic baseline, not the immediate parent."""
    repo, base = repository
    (repo / DECLARATION).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the declaration")
    _commit(repo, "later template change", {SETTINGS_TEMPLATE: "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_declaration_only_change_passes(repository: tuple[Path, str]) -> None:
    repo, base = repository
    _commit(
        repo,
        "clarify adoption prose",
        {DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n"},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_unrelated_change_passes(repository: tuple[Path, str]) -> None:
    repo, base = repository
    _commit(repo, "docs tweak", {"docs/readme.md": "hello\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_merged_in_template_change_is_still_checked(
    repository: tuple[Path, str],
) -> None:
    """The net endpoint diff still contains the merged-in template change."""
    repo, base = repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature template change", {SETTINGS_TEMPLATE: "feature\n"})
    _git(repo, "checkout", "-q", "-")
    _git(repo, "merge", "-q", "--no-ff", "feature", "-m", "merge feature")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_staged_template_change_without_declaration_fails(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    _stage(repo, {SETTINGS_TEMPLATE: "staged\n"})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "staged changes" in result.stderr
    assert SETTINGS_TEMPLATE in result.stderr


def test_staged_template_change_with_declaration_passes(
    repository: tuple[Path, str],
) -> None:
    repo, _ = repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "staged\n",
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_change_before_declaration_exists_is_exempt(
    pre_declaration_repository: tuple[Path, str],
) -> None:
    repo, _ = pre_declaration_repository
    _stage(repo, {SETTINGS_TEMPLATE: "staged\n"})

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def _conflicted_merge(repo: Path, base: str) -> None:
    """Leave the repository mid-merge with a conflicted template file."""
    _commit(repo, "main template change", {SETTINGS_TEMPLATE: "main\n"})
    _git(repo, "checkout", "-q", "-b", "feature", base)
    _commit(repo, "feature template change", {SETTINGS_TEMPLATE: "feature\n"})
    _git(repo, "checkout", "-q", "-")
    subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_merge_resolution_template_change_requires_new_step(
    repository: tuple[Path, str],
) -> None:
    """A conflict resolution that rewrites a template must declare a step."""
    repo, base = repository
    _conflicted_merge(repo, base)
    template_path = repo / SETTINGS_TEMPLATE
    template_path.write_text("resolved\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge feature with a resolution")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_staged_merge_resolution_requires_new_step(
    repository: tuple[Path, str],
) -> None:
    repo, base = repository
    _conflicted_merge(repo, base)
    template_path = repo / SETTINGS_TEMPLATE
    template_path.write_text("resolved\n", encoding="utf-8")
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


def test_staged_merge_inherited_change_is_skipped(
    repository: tuple[Path, str],
) -> None:
    """Taking one side's template is not a resolution edit to declare."""
    repo, base = repository
    _conflicted_merge(repo, base)
    template_path = repo / SETTINGS_TEMPLATE
    template_path.write_text("main\n", encoding="utf-8")
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_merged_branch_reintroduction_is_checked(
    repository: tuple[Path, str],
) -> None:
    """An id declared and removed on a merged branch is not new again."""
    repo, base = repository
    main_branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    _commit(
        repo,
        "main declaration keeps the step",
        {DECLARATION: "steps:\n  - id: sa-keep\n    minimum: '0.89.0'\n"},
    )
    _git(repo, "checkout", "-q", "-b", "feature", base)
    _commit(
        repo,
        "feature declares the old step",
        {DECLARATION: "steps:\n  - id: sa-old\n    minimum: '0.89.0'\n"},
    )
    _commit(
        repo,
        "feature drops the old step",
        {DECLARATION: "steps:\n  - id: sa-keep\n    minimum: '0.89.0'\n"},
    )
    _git(repo, "checkout", "-q", main_branch)
    _git(repo, "merge", "-q", "--no-ff", "feature", "-m", "merge feature")
    merged = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _commit(
        repo,
        "template change reusing the id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION: (
                "steps:\n  - id: sa-keep\n    minimum: '0.89.0'\n"
                "  - id: sa-old\n    minimum: '0.89.0'\n"
            ),
        },
    )

    result = _run(repo, "--base-ref", merged)

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


def test_unresolvable_base_ref_fails_closed(repository: tuple[Path, str]) -> None:
    repo, _ = repository

    result = _run(repo, "--base-ref", "does-not-exist")

    assert result.returncode == 2
    assert "ERROR: [PROJECT_CONTRACT_VINTAGE]" in result.stderr
    assert "Traceback" not in result.stderr


def test_environment_base_ref_override_is_honoured(
    repository: tuple[Path, str],
) -> None:
    repo, base = repository
    _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})

    result = _run(repo, environment={"PROJECT_VINTAGE_BASE_REF": base})

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_last_release_tag_is_the_default_base_ref(
    repository: tuple[Path, str],
) -> None:
    """With no explicit base, the range starts at the last release tag."""
    repo, _base = repository
    _git(repo, "tag", "0.9.0")
    _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _commit(repo, "notes", {"README.md": "notes\n"})

    result = _run(repo)

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_highest_release_tag_is_the_default_base_ref(
    repository: tuple[Path, str],
) -> None:
    """A newer release tag supersedes an older one as the default base."""
    repo, _base = repository
    _git(repo, "tag", "0.9.0")
    _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _git(repo, "tag", "0.10.0")
    _commit(repo, "notes", {"README.md": "notes\n"})

    result = _run(repo)

    assert result.returncode == 0, result.stderr


def test_release_tag_at_head_is_not_the_default_base(
    repository: tuple[Path, str],
) -> None:
    """A release tag on HEAD is not its own baseline; the root commit is."""
    repo, _base = repository
    _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _commit(repo, "notes", {"README.md": "notes\n"})
    _git(repo, "tag", "0.9.0")

    result = _run(repo)

    assert result.returncode == 1
    assert SETTINGS_TEMPLATE in result.stderr


def test_candidate_tag_is_the_default_base_for_later_commits(
    repository: tuple[Path, str],
) -> None:
    """The range starts at the newest release tag, candidate stamp included."""
    repo, _base = repository
    _git(repo, "tag", "0.9.0")
    before_stamp = _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _git(repo, "tag", "0.10.0")
    _commit(repo, "tweak start script", {START_TEMPLATE: "changed\n"})
    _commit(repo, "notes", {"README.md": "notes\n"})

    result = _run(repo)

    assert result.returncode == 1
    assert START_TEMPLATE in result.stderr
    assert before_stamp[:12] not in result.stderr


def test_tagged_head_ref_is_not_its_own_default_base(
    repository: tuple[Path, str],
) -> None:
    """A tagged ``--head-ref`` distinct from checkout HEAD cannot select itself."""
    repo, _base = repository
    _git(repo, "tag", "0.8.0")
    commit = _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _git(repo, "tag", "0.9.0")
    _commit(repo, "notes", {"README.md": "notes\n"})

    result = _run(repo, "--head-ref", "0.9.0")

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert SETTINGS_TEMPLATE in result.stderr


def test_newer_descendant_tag_cannot_hide_the_requested_head_range(
    repository: tuple[Path, str],
) -> None:
    """A release tag after the requested head cannot empty its checked range."""
    repo, _base = repository
    _git(repo, "tag", "0.8.0")
    commit = _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _git(repo, "tag", "0.9.0")
    _commit(repo, "notes", {"README.md": "notes\n"})
    _git(repo, "tag", "0.10.0")
    _commit(repo, "more notes", {"README.md": "more\n"})

    result = _run(repo, "--head-ref", commit)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert SETTINGS_TEMPLATE in result.stderr


def test_checkout_tag_does_not_discard_the_requested_head_baseline(
    repository: tuple[Path, str],
) -> None:
    """A tag at checkout HEAD still bases a later requested head it precedes."""
    repo, _base = repository
    _git(repo, "tag", "0.8.0")
    before = _commit(repo, "tweak generated settings", {SETTINGS_TEMPLATE: "changed\n"})
    _git(repo, "tag", "0.9.0")
    after = _commit(repo, "tweak start script", {START_TEMPLATE: "changed\n"})
    _git(repo, "checkout", "-q", before)

    result = _run(repo, "--head-ref", after)

    assert result.returncode == 1
    assert after[:12] in result.stderr
    assert START_TEMPLATE in result.stderr
    assert before[:12] not in result.stderr


def test_repository_090_range_is_clean() -> None:
    """The checked-in tree satisfies the gate over the 0.90.0..HEAD diff."""
    tag = subprocess.run(
        ["git", "rev-parse", "--verify", "--quiet", "0.90.0^{commit}"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if tag.returncode != 0:
        # Shallow or tagless checkouts cannot name the floor release; the
        # gate's own invocation in its owning lane covers this range.
        pytest.skip("the 0.90.0 tag is unavailable in this checkout")
    result = subprocess.run(
        [sys.executable, str(CHECKER), "--base-ref", "0.90.0"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode == 0, result.stderr


# ---------------------------------------------------------------------------
# Step classes and the manual content/hash check
# ---------------------------------------------------------------------------

LOCK_TEMPLATE = (
    "quickscale_core/src/quickscale_core/generator/templates/themes/showcase_react/pnpm-lock.yaml"
)
COMPOSE_TEMPLATE = "quickscale_core/src/quickscale_core/generator/templates/docker-compose.yml.j2"
#: The shipped Compose template carries a real marker region; the control uses
#: it so the outside-region line and the region body stay authoritative.
_COMPOSE_TEMPLATE_TEXT = (REPO_ROOT / COMPOSE_TEMPLATE).read_text(encoding="utf-8")
# An outside-region frontend service line: the install command itself now
# lives in the core-owned frontend-install region body, not the template.
_COMPOSE_OUTSIDE_BEFORE = "image: node:24.22.1-slim"
_COMPOSE_OUTSIDE_AFTER = "image: node:24.22.1-alpine"
_COMPOSE_INSIDE_BEFORE = '{{ module_compose_environment | default("") | indent(6, true) }}'
_COMPOSE_INSIDE_AFTER = '{{ module_compose_environment | default("cache") | indent(6, true) }}'
_DOCKERFILE_TEMPLATE_TEXT = (REPO_ROOT / DOCKERFILE_TEMPLATE).read_text(encoding="utf-8")
_PROJECT_BLOCKS_PATH = "quickscale_core/src/quickscale_core/generator/project_blocks.py"
_PROJECT_BLOCKS_V1 = (
    '_DOCKERFILE_FRONTEND_INSTALL_BODY = "install v1\\n"\n'
    '_DOCKERFILE_FRONTEND_BUILD_OUTPUT_BODY = "output v1\\n"\n'
    '_COMPOSE_FRONTEND_INSTALL_BODY = "compose install v1\\n"\n'
)
_PROJECT_BLOCKS_V2 = (
    '_DOCKERFILE_FRONTEND_INSTALL_BODY = "install v2\\n"\n'
    '_DOCKERFILE_FRONTEND_BUILD_OUTPUT_BODY = "output v1\\n"\n'
    '_COMPOSE_FRONTEND_INSTALL_BODY = "compose install v1\\n"\n'
)
_PROJECT_BLOCKS_COMPOSE_V2 = (
    '_DOCKERFILE_FRONTEND_INSTALL_BODY = "install v1\\n"\n'
    '_DOCKERFILE_FRONTEND_BUILD_OUTPUT_BODY = "output v1\\n"\n'
    '_COMPOSE_FRONTEND_INSTALL_BODY = "compose install v2\\n"\n'
)

_CLASSIFIED_DECLARATION = (
    "runtime_watch_since: '0.90.0'\n"
    "step_classes_since: '0.90.0'\n"
    "runtime_adoption_since: '0.90.0'\n"
    "steps: []\n"
)
_RUNTIME_PUBLIC_MODULE = "quickscale_core/src/quickscale_core/runtime/urls.py"
_MODULE_RUNTIME = "quickscale_modules/forms/src/quickscale_modules_forms/views.py"
_MODULE_RUNTIME_OTHER = "quickscale_modules/analytics/src/quickscale_modules_analytics/views.py"
_MODULE_VERSION_STAMP = "quickscale_modules/forms/src/quickscale_modules_forms/__init__.py"
_CLASSIFIED_GENERATOR = {
    "quickscale_core/src/quickscale_core/__init__.py": "",
    "quickscale_core/src/quickscale_core/generator/__init__.py": (
        "from quickscale_core.generator.generator import get_generator_emission_mapping\n"
    ),
    "quickscale_core/src/quickscale_core/generator/generator.py": (
        "from pathlib import Path\n"
        "\n"
        "\n"
        "def get_generator_emission_mapping(template_root: Path) -> dict[str, str]:\n"
        "    mapping = {}\n"
        "    for path in sorted(template_root.rglob('*.j2')):\n"
        "        rel = str(path.relative_to(template_root))\n"
        "        mapping[rel[:-3]] = rel\n"
        "    mapping['frontend/pnpm-lock.yaml'] = 'themes/showcase_react/pnpm-lock.yaml'\n"
        "    return mapping\n"
    ),
}


def _classed_step(
    *,
    step_id: str,
    step_class: str,
    content_check: str = "",
    package_minimum: str = "",
) -> str:
    return (
        f"  - id: {step_id}\n"
        f"    class: {step_class}\n"
        f"{package_minimum}"
        "    minimum: '0.90.0'\n"
        "    title: Adopt the classified change\n"
        "    adoption_steps:\n"
        "      - Follow the adoption step.\n"
        f"{content_check}"
    )


def _check_block(*, contains: str = "REST_FRAMEWORK") -> str:
    return (
        "    content_check:\n"
        '      path: "<package>/settings/base.py"\n'
        f'      contains: "{contains}"\n'
    )


def _module_check_block(*modules: str) -> str:
    lines = [
        "    content_check:",
        f"      requires_modules: [{modules[0]}]",
        "      targets:",
    ]
    for module in modules:
        lines.extend(
            (
                f'        - path: "modules/{module}/module.yml"',
                f'          contains: "QS_{module.upper()}_ENABLED"',
            )
        )
    return "\n".join(lines) + "\n"


@pytest.fixture
def classed_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration activates the step-class rule."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            **_CLASSIFIED_GENERATOR,
            SETTINGS_TEMPLATE: "settings v1\n",
            LOCK_TEMPLATE: "lock v1\n",
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT,
            DOCKERFILE_TEMPLATE: _DOCKERFILE_TEMPLATE_TEXT,
            _PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_V1,
            DECLARATION: _CLASSIFIED_DECLARATION,
        },
    )
    return repo, base


def test_classed_change_without_a_step_still_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The class rule narrows nothing: a missing step still fails."""
    repo, base = classed_repository
    commit = _commit(repo, "settings change without a step", {SETTINGS_TEMPLATE: "settings v2\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert SETTINGS_TEMPLATE in result.stderr


def test_new_manual_step_without_a_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A manual step cannot pass without a verifiable content/hash check."""
    repo, base = classed_repository
    commit = _commit(
        repo,
        "declare an unchecked manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-new-manual", step_class="manual"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert "example-new-manual" in result.stderr
    assert "declares no content/hash check" in result.stderr


def test_new_manual_step_with_a_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A declared content check satisfies the manual-step rule."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a checked manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_multi_target_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A check may declare one target per file a lane spans (the step-class rule)."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a multi-target manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      targets:\n"
                    '        - path: "<package>/settings/base.py"\n'
                    '          contains: "REST_FRAMEWORK"\n'
                    '        - path: "Makefile"\n'
                    '          contains: "test-tenant-isolation:"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_contains_any_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """Alternatives are a well-shaped check for an equivalent hand-written form."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an alternatives manual step",
        {
            DOCKERFILE_TEMPLATE: "dockerfile v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "Dockerfile"\n'
                    "      contains_any:\n"
                    '        - "whole-output copy"\n'
                    '        - "hand-added copy"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_logging_handler_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A handler-coverage check is a well-shaped content check."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a logging handler manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      targets:\n"
                    '        - path: "<package>/settings/production.py"\n'
                    "          logging_handlers_require_filter: redaction\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_mixed_logging_handler_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """One target cannot declare both text and a handler-coverage rule."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an ambiguous logging handler target",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      targets:\n"
                    '        - path: "<package>/settings/production.py"\n'
                    '          contains: "RedactingAdminEmailHandler"\n'
                    "          logging_handlers_require_filter: redaction\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "exactly one of contains/contains_any/sha256" in result.stderr


def test_new_manual_step_with_a_mixed_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A single path and a targets list cannot be mixed in one check."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a mixed manual check",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "<package>/settings/base.py"\n'
                    '      contains: "REST_FRAMEWORK"\n'
                    "      targets:\n"
                    '        - path: "Makefile"\n'
                    '          contains: "test-tenant-isolation:"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "mixes one target with a targets list" in result.stderr


def test_new_manual_step_with_a_malformed_requires_modules_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The gate refuses a check whose module applicability is malformed."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a malformed module-scoped check",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: ".github/workflows/ci.yml"\n'
                    '      contains: "tenant-isolation:"\n'
                    "      requires_modules: orgs\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "requires_modules" in result.stderr


def test_lock_only_step_is_informational(
    classed_repository: tuple[Path, str],
) -> None:
    """A change to only a lockfile derives the informational class."""
    repo, base = classed_repository
    _commit(
        repo,
        "refresh the lockfile",
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-lock-only", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_informational_class_cannot_carry_a_user_owned_change(
    classed_repository: tuple[Path, str],
) -> None:
    """A settings change is user-owned, so it cannot be declared informational."""
    repo, base = classed_repository
    _commit(
        repo,
        "misclassify a settings change",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-wrong-class", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_runtime_package_step_with_a_lockfile_refresh_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """An informational lockfile beside a runtime change needs no manual step."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package step beside a lockfile refresh",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_runtime_only_package_step_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A runtime-only change may declare the package-only class (the step-class rule)."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package-only runtime step",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_runtime_only_informational_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The old the earlier shape: a runtime change cannot claim no runtime behavior."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an informational runtime step",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-runtime-informational", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual or package" in result.stderr


def test_runtime_only_manual_step_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A core runtime change may also be adopted by a verified manual edit."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a manual runtime step",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-runtime-manual",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_runtime_informational_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A shipped module runtime change cannot be informational."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an informational module runtime step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-module-informational", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_module_runtime_package_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The core pin cannot prove an embedded module's runtime change."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package-only module runtime step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_module_runtime_manual_step_without_module_evidence_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A manual step must bind the changed module's embedded evidence."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a manual step without module evidence",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-unbound",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new manual step binds the embedded forms module evidence" in result.stderr


def test_module_runtime_manual_step_with_optional_evidence_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """Only a non-optional target proves an installed module's update."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare optional-only module evidence",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-optional",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      requires_modules: [forms]\n"
                    '      path: "modules/forms/src/quickscale_modules_forms/services.py"\n'
                    '      contains: "settings.QS_FORMS_ENABLED"\n'
                    "      optional: true\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new manual step binds the embedded forms module evidence" in result.stderr


def test_module_runtime_manual_step_with_extra_module_scope_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A check naming extra modules does not apply on a module-only checkout."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a check that needs another module",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-extra-scope",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      requires_modules: [forms, analytics]\n"
                    '      path: "modules/forms/src/quickscale_modules_forms/services.py"\n'
                    '      contains: "settings.QS_FORMS_ENABLED"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "must declare exactly one module in requires_modules" in result.stderr


def test_module_runtime_manual_step_must_apply_to_the_module(
    classed_repository: tuple[Path, str],
) -> None:
    """A check scoped to another module does not prove the changed module."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a check scoped to another module",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-scoped",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      requires_modules: [analytics]\n"
                    '      path: "modules/forms/src/quickscale_modules_forms/services.py"\n'
                    '      contains: "settings.QS_FORMS_ENABLED"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "must bind the embedded analytics module evidence" in result.stderr


def _module_python_repository(tmp_path: Path, content: str) -> tuple[Path, str]:
    """Build a repository whose module runtime Python file is versioned."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: _CLASSIFIED_DECLARATION,
            _MODULE_RUNTIME: content,
            "README.md": "initial\n",
        },
    )
    return repo, base


def _core_runtime_repository(tmp_path: Path, content: str) -> tuple[Path, str]:
    """Build a repository whose public core runtime module is versioned."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: _CLASSIFIED_DECLARATION,
            RUNTIME_SETTINGS: content,
            "README.md": "initial\n",
        },
    )
    return repo, base


def test_core_runtime_comment_only_change_with_informational_passes(
    tmp_path: Path,
) -> None:
    """A prose-only public runtime edit keeps the informational control."""
    repo, base = _core_runtime_repository(
        tmp_path,
        '"""Old docstring."""\n\n# old comment\ndef view():\n    return None\n',
    )
    _commit(
        repo,
        "clarify the runtime prose",
        {
            RUNTIME_SETTINGS: (
                '"""New docstring."""\n\n# new comment\ndef view():\n    return None\n'
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-core-prose", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_core_runtime_executable_change_with_informational_fails(
    tmp_path: Path,
) -> None:
    """An executable public runtime edit still cannot be informational."""
    repo, base = _core_runtime_repository(tmp_path, "def view():\n    return None\n")
    _commit(
        repo,
        "change the runtime behavior",
        {
            RUNTIME_SETTINGS: "def view():\n    return 1\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-core-executable", step_class="informational"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual or package" in result.stderr


def test_staged_core_runtime_prose_change_with_informational_passes(
    tmp_path: Path,
) -> None:
    """The staged path applies the same prose exemption."""
    repo, _ = _core_runtime_repository(tmp_path, "# old comment\ndef view():\n    return None\n")
    _stage(
        repo,
        {
            RUNTIME_SETTINGS: "# new comment\ndef view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-core-prose", step_class="informational"),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_module_comment_or_docstring_only_change_passes(tmp_path: Path) -> None:
    """A prose-only Python edit changes no runtime behavior."""
    repo, base = _module_python_repository(
        tmp_path,
        '"""Old module docstring."""\n\n# old comment\ndef view():\n    return None\n',
    )
    _commit(
        repo,
        "clarify the module prose",
        {
            _MODULE_RUNTIME: (
                '"""New module docstring."""\n\n# new comment\ndef view():\n    return None\n'
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_executable_change_stays_watched(tmp_path: Path) -> None:
    """A changed function body is not a prose edit."""
    repo, base = _module_python_repository(
        tmp_path,
        '"""Old module docstring."""\n\ndef view():\n    return None\n',
    )
    _commit(
        repo,
        "change the function body",
        {_MODULE_RUNTIME: ('"""New module docstring."""\n\ndef view():\n    return 1\n')},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_RUNTIME in result.stderr
    assert "without a new adoption step id" in result.stderr


def test_docstring_only_module_file_passes(tmp_path: Path) -> None:
    """Removing a sole docstring leaves an equivalent module."""
    repo, base = _module_python_repository(tmp_path, '"""Only a docstring."""\n')
    _commit(repo, "remove the module docstring", {_MODULE_RUNTIME: ""})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_local_version_assignment_stays_watched(tmp_path: Path) -> None:
    """A local ``__version__`` is not the top-level release stamp."""
    repo, base = _version_stamp_repository(tmp_path)
    _commit(
        repo,
        "add a local version assignment",
        {
            _MODULE_VERSION_STAMP: (
                '__version__ = "0.89.0"\n\n\n'
                "def local_version():\n"
                '    __version__ = "0.89.0"\n'
                "    return __version__\n"
            )
        },
    )
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _commit(
        repo,
        "change only the local assignment",
        {
            _MODULE_VERSION_STAMP: (
                '__version__ = "0.89.0"\n\n\n'
                "def local_version():\n"
                '    __version__ = "0.90.0"\n'
                "    return __version__\n"
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_VERSION_STAMP in result.stderr


def test_comment_on_an_empty_tracked_file_passes(tmp_path: Path) -> None:
    """An empty retained file is not an absent one."""
    repo, base = _module_python_repository(tmp_path, "")
    _commit(repo, "add a comment to the empty file", {_MODULE_RUNTIME: "# prose\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_chained_version_assignment_stays_watched(tmp_path: Path) -> None:
    """A chained assignment changes a second name and stays watched."""
    repo, base = _version_stamp_repository(tmp_path)
    _commit(
        repo,
        "chain the mode with the version",
        {_MODULE_VERSION_STAMP: '__version__ = API_MODE = "legacy"\n'},
    )
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    _commit(
        repo,
        "change the chained mode",
        {_MODULE_VERSION_STAMP: '__version__ = API_MODE = "current"\n'},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_VERSION_STAMP in result.stderr


def test_computed_version_assignment_stays_watched(tmp_path: Path) -> None:
    """Only a standalone literal stamp is mechanical."""
    repo, base = _version_stamp_repository(tmp_path)
    _commit(
        repo,
        "compute the version at import time",
        {_MODULE_VERSION_STAMP: "__version__ = compute_version()\n"},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_VERSION_STAMP in result.stderr


def test_version_like_assignment_outside_the_package_file_is_watched(
    tmp_path: Path,
) -> None:
    """Only the module package's own ``__init__.py`` stamp is mechanical."""
    repo, base = _module_python_repository(
        tmp_path,
        '__version__ = "0.89.0"\n\ndef view():\n    return None\n',
    )
    _commit(
        repo,
        "change a version-like selector",
        {_MODULE_RUNTIME: ('__version__ = "0.90.0"\n\ndef view():\n    return None\n')},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_RUNTIME in result.stderr


def test_merge_delete_modify_region_resolution_does_not_crash(
    classed_repository: tuple[Path, str],
) -> None:
    """The deleted parent is projected after a matching first parent."""
    repo, base = classed_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    (repo / COMPOSE_TEMPLATE).unlink()
    (repo / DECLARATION).write_text(
        _CLASSIFIED_DECLARATION
        + "steps:\n"
        + _classed_step(
            step_id="example-feature-delete",
            step_class="manual",
            content_check=_check_block(),
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the Compose template with a step")
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "modify the Compose region body",
        {
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT.replace(
                _COMPOSE_INSIDE_BEFORE, _COMPOSE_INSIDE_AFTER
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-main-inside",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    third_inside = '{{ module_compose_environment | default("cache2") | indent(6, true) }}'
    (repo / COMPOSE_TEMPLATE).write_text(
        _COMPOSE_TEMPLATE_TEXT.replace(_COMPOSE_INSIDE_BEFORE, third_inside),
        encoding="utf-8",
    )
    (repo / DECLARATION).write_text(
        _CLASSIFIED_DECLARATION
        + "steps:\n"
        + _classed_step(
            step_id="example-merge-region",
            step_class="manual",
            content_check=_check_block(),
        ),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a region resolution and a new step")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr


def test_staged_runtime_file_moved_out_of_src_fails(tmp_path: Path) -> None:
    """A staged rename keeps its source side and is still watched."""
    repo, _ = _module_python_repository(tmp_path, "def view():\n    return None\n")
    _git(repo, "mv", _MODULE_RUNTIME, "quickscale_modules/forms/views.py")
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert _MODULE_RUNTIME in result.stderr


def test_single_target_manifest_enabled_setting_step_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """The single-target projection accepts the manifest-enabled mode."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a single-target manifest step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-single-target",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      requires_modules: [forms]\n"
                    '      path: "modules/forms/module.yml"\n'
                    "      manifest_enabled_setting: QS_FORMS_ENABLED\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_mixed_manifest_enabled_setting_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The single-target mode cannot sit beside a targets list."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a mixed manifest check",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-mixed-target",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      targets:\n"
                    '        - path: "modules/forms/module.yml"\n'
                    "          manifest_enabled_setting: QS_FORMS_ENABLED\n"
                    "      manifest_enabled_setting: QS_FORMS_ENABLED\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "mixes one target with a targets list" in result.stderr


def test_new_behavior_check_modes_pass_the_gate(
    classed_repository: tuple[Path, str],
) -> None:
    """The gate accepts the structured Python, TOML and manifest modes."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare structured behavior checks",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-behavior-modes",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      targets:\n"
                    '        - path: "pyproject.toml"\n'
                    "          toml_dependency: quickscale-ui\n"
                    '        - path: "<package>/settings/base.py"\n'
                    "          python_ast_contains: |\n"
                    "            INSTALLED_APPS = [*KIT_APPS]\n"
                    '        - path: "modules/forms/module.yml"\n'
                    "          manifest_dependency: quickscale-ui\n"
                    '        - path: "pyproject.toml"\n'
                    "          toml_lockstep_dependency: quickscale-ui\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_mixed_behavior_check_mode_fails_the_gate(
    classed_repository: tuple[Path, str],
) -> None:
    """A target cannot declare both a behavior mode and text containment."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an ambiguous behavior check",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-mixed-behavior",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "pyproject.toml"\n'
                    '      contains: "quickscale-ui"\n'
                    "      toml_dependency: quickscale-ui\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "exactly one of contains/contains_any/sha256" in result.stderr


def test_malformed_python_ast_declaration_fails_the_gate(
    classed_repository: tuple[Path, str],
) -> None:
    """The gate rejects the malformed Python snippet the loader refuses."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a malformed Python AST check",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-bad-python",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "pyproject.toml"\n'
                    "      python_ast_contains: 'def broken('\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "python_ast_contains is not valid Python" in result.stderr


def test_malformed_lockstep_toml_declaration_fails_the_gate(
    classed_repository: tuple[Path, str],
) -> None:
    """The gate rejects an empty lockstep TOML dependency the loader refuses."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an empty lockstep TOML dependency",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-empty-lockstep",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "pyproject.toml"\n'
                    "      toml_lockstep_dependency: ''\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "empty TOML lockstep dependency" in result.stderr


def test_module_runtime_manual_step_with_module_evidence_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """The embedded module manifest check is the accepting control."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a manual step binding the module evidence",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-bound",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_runtime_manual_step_binds_every_changed_module(
    classed_repository: tuple[Path, str],
) -> None:
    """One target per changed module; a partial binding is refused."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a partial module binding",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            _MODULE_RUNTIME_OTHER: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-partial",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new manual step binds the embedded analytics module evidence" in result.stderr


def test_module_runtime_change_allows_an_independent_project_step(
    classed_repository: tuple[Path, str],
) -> None:
    """A project-wide manual step is not forced into a module scope."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a module step and an independent project step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-project-step",
                step_class="manual",
                content_check=_check_block(),
            )
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_mixed_core_and_module_change_package_plus_manual_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A mixed commit can prove core with the pin and the module manually."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a mixed core and module change",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-core-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            )
            + _classed_step(
                step_id="example-forms-manual",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_mixed_core_and_module_change_package_only_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The pin does not prove the embedded module in a mixed commit."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare only the core package proof",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-core-only",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new manual step binds the embedded forms module evidence" in result.stderr


def test_manual_step_covers_a_mixed_lockfile_change(
    classed_repository: tuple[Path, str],
) -> None:
    """An accompanying lockfile update needs no redundant informational step."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a manual step beside a lockfile refresh",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_scoped_step_does_not_cover_a_project_template_change(
    classed_repository: tuple[Path, str],
) -> None:
    """A Forms-scoped step is not applicable to a project-wide settings change."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare only a module-scoped step for a mixed change",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_scoped_step_with_a_project_target_does_not_cover_the_template_change(
    classed_repository: tuple[Path, str],
) -> None:
    """A scoped step is skipped without its module, target or not."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a scoped step that also binds the settings file",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-scoped-project-target",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    "      requires_modules: [forms]\n"
                    "      targets:\n"
                    '        - path: "<package>/settings/base.py"\n'
                    '          contains: "REST_FRAMEWORK"\n'
                    '        - path: "modules/forms/module.yml"\n'
                    '          contains: "QS_FORMS_ENABLED"\n'
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_module_scoped_step_plus_project_step_covers_a_mixed_change(
    classed_repository: tuple[Path, str],
) -> None:
    """An independently scoped project step covers the project-wide surface."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare scoped and project steps for a mixed change",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-project-step",
                step_class="manual",
                content_check=_check_block(),
            )
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_runtime_step_covers_an_accompanying_lockfile_refresh(
    classed_repository: tuple[Path, str],
) -> None:
    """A covered module obligation makes informational coverage redundant."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare module evidence beside a lockfile refresh",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_module_runtime_step_covers_an_accompanying_lockfile_refresh(
    classed_repository: tuple[Path, str],
) -> None:
    """The staged path applies the same informational redundancy rule."""
    repo, _ = classed_repository
    _stage(
        repo,
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_two_module_change_with_two_scoped_steps_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """Each changed module may carry its own scoped manual step."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare one scoped step per changed module",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            _MODULE_RUNTIME_OTHER: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-forms-step",
                step_class="manual",
                content_check=_module_check_block("forms"),
            )
            + _classed_step(
                step_id="example-analytics-step",
                step_class="manual",
                content_check=_module_check_block("analytics"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_module_runtime_package_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The pre-commit path applies the module-runtime rule too."""
    repo, _ = classed_repository
    _stage(
        repo,
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-module-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def _version_stamp_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose module stamp is versioned at the base."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: _CLASSIFIED_DECLARATION,
            _MODULE_VERSION_STAMP: '__version__ = "0.89.0"\n',
            "README.md": "initial\n",
        },
    )
    return repo, base


def test_module_version_stamp_only_change_passes(tmp_path: Path) -> None:
    """A mechanical release stamp is metadata, not a runtime change."""
    repo, base = _version_stamp_repository(tmp_path)
    _commit(
        repo,
        "bump the module version",
        {_MODULE_VERSION_STAMP: '__version__ = "0.90.0"\n'},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_version_stamp_with_a_behavior_change_fails(tmp_path: Path) -> None:
    """A behavior edit in the same file stays watched."""
    repo, base = _version_stamp_repository(tmp_path)
    _commit(
        repo,
        "bump the version and change behavior",
        {_MODULE_VERSION_STAMP: ('__version__ = "0.90.0"\n\n\ndef view():\n    return None\n')},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_VERSION_STAMP in result.stderr
    assert "without a new adoption step id" in result.stderr


def test_runtime_adoption_activation_commit_is_checked(tmp_path: Path) -> None:
    """A commit cannot introduce the rule and a watched module change together."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: "step_classes_since: '0.90.0'\nsteps: []\n",
            "README.md": "initial\n",
        },
    )
    _commit(
        repo,
        "activate the rule with an unclassified module change",
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\n"
                "step_classes_since: '0.90.0'\n"
                "steps:\n"
                + _classed_step(
                    step_id="example-activation",
                    step_class="package",
                    package_minimum="    package_minimum: '0.90.0'\n",
                )
            ),
            _MODULE_RUNTIME: "def view():\n    return None\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_runtime_adoption_at_head_checks_an_earlier_sibling_commit(tmp_path: Path) -> None:
    """Endpoint semantics: a net module change is checked when the lines join."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: "step_classes_since: '0.90.0'\nsteps: []\n",
            "README.md": "initial\n",
        },
        date=1_700_000_000,
    )
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "pre-rule module change",
        {_MODULE_RUNTIME: "def view():\n    return None\n"},
        date=1_700_000_100,
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "activate the runtime-adoption rule",
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\nstep_classes_since: '0.90.0'\nsteps: []\n"
            )
        },
        date=1_700_000_200,
    )
    _git(repo, "merge", "-q", "--no-ff", "feature", "-m", "merge feature")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_RUNTIME in result.stderr


def test_runtime_adoption_checks_a_later_sibling_commit(tmp_path: Path) -> None:
    """A module change authored after the rule is checked when it joins."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            DECLARATION: "step_classes_since: '0.90.0'\nsteps: []\n",
            "README.md": "initial\n",
        },
        date=1_700_000_300,
    )
    _git(repo, "checkout", "-q", "-b", "feature", base)
    _commit(
        repo,
        "post-rule module change",
        {_MODULE_RUNTIME: "def view():\n    return None\n"},
        date=1_700_000_500,
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "activate the runtime-adoption rule",
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\nstep_classes_since: '0.90.0'\nsteps: []\n"
            )
        },
        date=1_700_000_400,
    )
    _git(repo, "merge", "-q", "--no-ff", "feature", "-m", "merge feature")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert _MODULE_RUNTIME in result.stderr
    assert "without a new adoption step id" in result.stderr


def test_staged_activation_commit_is_checked(tmp_path: Path) -> None:
    """The index can introduce the rule and a watched module change together."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    _commit(
        repo,
        "initial",
        {
            DECLARATION: "step_classes_since: '0.90.0'\nsteps: []\n",
            "README.md": "initial\n",
        },
    )
    _stage(
        repo,
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\n"
                "step_classes_since: '0.90.0'\n"
                "steps:\n"
                + _classed_step(
                    step_id="example-staged-activation",
                    step_class="package",
                    package_minimum="    package_minimum: '0.90.0'\n",
                )
            ),
            _MODULE_RUNTIME: "def view():\n    return None\n",
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_staged_merge_checks_the_boundary_from_the_other_parent(
    tmp_path: Path,
) -> None:
    """A staged resolution is checked when only MERGE_HEAD carries the boundary."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    _commit(
        repo,
        "initial",
        {
            DECLARATION: "step_classes_since: '0.90.0'\nsteps: []\n",
            "README.md": "initial\n",
        },
    )
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "activate in feature",
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\nstep_classes_since: '0.90.0'\nsteps: []\n"
            )
        },
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main declaration edit",
        {DECLARATION: ("runtime_watch_since: '0.90.0'\nstep_classes_since: '0.90.0'\nsteps: []\n")},
    )
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    _stage(
        repo,
        {
            DECLARATION: (
                "runtime_adoption_since: '0.90.0'\n"
                "step_classes_since: '0.90.0'\n"
                "steps:\n"
                + _classed_step(
                    step_id="example-staged-merge",
                    step_class="package",
                    package_minimum="    package_minimum: '0.90.0'\n",
                )
            ),
            _MODULE_RUNTIME: "def view():\n    return None\n",
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_runtime_adoption_rule_is_not_retroactive(
    tmp_path: Path,
) -> None:
    """A declaration without ``runtime_adoption_since`` keeps the prior class rule."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            **_CLASSIFIED_GENERATOR,
            SETTINGS_TEMPLATE: "settings v1\n",
            DECLARATION: (
                "runtime_watch_since: '0.90.0'\nstep_classes_since: '0.90.0'\nsteps: []\n"
            ),
        },
    )
    _commit(
        repo,
        "historical informational runtime step",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: (
                "runtime_watch_since: '0.90.0'\n"
                "step_classes_since: '0.90.0'\n"
                "steps:\n"
                + _classed_step(step_id="example-legacy-runtime", step_class="informational")
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_package_step_without_package_minimum_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A package-only step names the core release that carries it."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package step with no release",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-package", step_class="package"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "declares no package_minimum" in result.stderr


def test_project_file_change_cannot_declare_package(
    classed_repository: tuple[Path, str],
) -> None:
    """The pin cannot prove a project-file change, so it is not package-only."""
    repo, base = classed_repository
    _commit(
        repo,
        "misclassify a lockfile change as package-only",
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require informational" in result.stderr


def test_package_step_with_a_content_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A package step's proof is the installed pin, not a project file."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package step with a content check",
        {
            _RUNTIME_PUBLIC_MODULE: "URLPATTERNS = []\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-package",
                step_class="package",
                package_minimum="    package_minimum: '0.90.0'\n",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "declares a content/hash check" in result.stderr


def test_non_package_step_with_package_minimum_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A project-file step cannot borrow the package proof."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a lockfile step with a package minimum",
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-lock-only",
                step_class="informational",
                package_minimum="    package_minimum: '0.90.0'\n",
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "declares package_minimum on a informational step" in result.stderr


def test_new_step_without_a_class_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """Every new step must declare one of the declared classes."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a classless step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + "  - id: example-no-class\n"
            + "    minimum: '0.90.0'\n"
            + "    title: t\n"
            + "    adoption_steps: [s]\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-no-class" in result.stderr
    assert "declares no valid class" in result.stderr


def test_step_class_rule_is_not_retroactive(
    repository: tuple[Path, str],
) -> None:
    """A declaration without ``step_classes_since`` keeps the id-only rule."""
    repo, base = repository
    _commit(
        repo,
        "declare a classless step before the boundary",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: "steps:\n  - id: example-new-step\n    minimum: '0.89.0'\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_staged_manual_step_without_a_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The pre-commit path applies the class rule too."""
    repo, _ = classed_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-new-manual", step_class="manual"),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "declares no content/hash check" in result.stderr


def test_staged_manual_step_with_a_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    repo, _ = classed_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_check_block(),
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_lock_only_step_is_informational(
    classed_repository: tuple[Path, str],
) -> None:
    repo, _ = classed_repository
    _stage(
        repo,
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-lock-only", step_class="informational"),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_step_class_destination_copies_match_quickscale_core() -> None:
    """The gate's literal destination classes stay pinned to their owners."""
    import _vintage_classes as vintage_classes

    from quickscale_core.generator.project_blocks import managed_region_paths
    from quickscale_core.manifest.schema import CONTRACT_STEP_CLASSES
    from quickscale_core.project_state_hashes import (
        DEFAULT_MANAGED_PROJECT_PATHS,
        DEFAULT_MANAGED_WIRING_PATHS,
        MANAGED_OUTPUT_DIRECTORY,
    )

    managed = {f"{{package}}/{path}" for path in DEFAULT_MANAGED_WIRING_PATHS} | set(
        DEFAULT_MANAGED_PROJECT_PATHS
    )
    assert vintage_classes.STEP_CLASSES == CONTRACT_STEP_CLASSES
    assert vintage_classes.MANAGED_DESTINATIONS == managed
    assert vintage_classes.MANAGED_OUTPUT_PREFIX == f"{{package}}/{MANAGED_OUTPUT_DIRECTORY}/"
    assert vintage_classes.REGION_DESTINATIONS == set(managed_region_paths())


@pytest.mark.parametrize(
    ("destination", "expected"),
    [
        ("{package}/settings/modules.py", "managed"),
        ("{package}/quickscale_managed/forms.py", "managed"),
        ("Makefile", "region"),
        (".github/workflows/ci.yml", "region"),
        ("frontend/pnpm-lock.yaml", "informational"),
        ("frontend/src/test/App.test.tsx", "informational"),
        ("tests/test_example.py", "informational"),
        ("README.md", "informational"),
        ("{package}/settings/base.py", "manual"),
        ("frontend/src/pages/Dashboard.tsx", "manual"),
    ],
)
def test_destination_step_class(destination: str, expected: str) -> None:
    import _vintage_classes as vintage_classes

    assert vintage_classes.destination_step_class(destination) == expected


def test_dockerfile_region_body_change_without_a_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A body-only Dockerfile region edit is a contract change needing a step."""
    repo, base = classed_repository
    commit = _commit(
        repo,
        "change the dockerfile region body only",
        {_PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_V2},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert DOCKERFILE_TEMPLATE in result.stderr


def test_dockerfile_region_body_change_with_manual_region_step_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A marked manual region step covers a body-only Dockerfile region edit."""
    repo, base = classed_repository
    _commit(
        repo,
        "change the dockerfile region body with its step",
        {
            _PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_V2,
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-dockerfile-region",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "Dockerfile"\n'
                    '      managed_region: "frontend install"\n'
                    "      managed_region_contains: |\n"
                    "        install v2\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_dockerfile_region_body_change_staged_without_a_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The staged derivation watches Dockerfile region body edits too."""
    repo, _base = classed_repository
    _stage(repo, {_PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_V2})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert DOCKERFILE_TEMPLATE in result.stderr


def test_compose_region_body_change_without_a_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A body-only Compose region edit is a contract change needing a step."""
    repo, base = classed_repository
    commit = _commit(
        repo,
        "change the compose region body only",
        {_PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_COMPOSE_V2},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert COMPOSE_TEMPLATE in result.stderr


def test_compose_region_body_change_with_manual_region_step_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A marked manual region step covers a body-only Compose region edit."""
    repo, base = classed_repository
    _commit(
        repo,
        "change the compose region body with its step",
        {
            _PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_COMPOSE_V2,
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-compose-region",
                step_class="manual",
                content_check=(
                    "    content_check:\n"
                    '      path: "docker-compose.yml"\n'
                    '      managed_region: "frontend install"\n'
                    "      managed_region_contains: |\n"
                    "        compose install v2\n"
                ),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_compose_region_body_change_staged_without_a_step_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The staged derivation watches Compose region body edits too."""
    repo, _base = classed_repository
    _stage(repo, {_PROJECT_BLOCKS_PATH: _PROJECT_BLOCKS_COMPOSE_V2})

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert COMPOSE_TEMPLATE in result.stderr


def test_region_class_requires_a_marker_confined_change(
    classed_repository: tuple[Path, str],
) -> None:
    """A user-owned Compose line cannot claim the marker-region class."""
    repo, base = classed_repository
    _commit(
        repo,
        "change a Compose line outside the region",
        {
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT.replace(
                _COMPOSE_OUTSIDE_BEFORE, _COMPOSE_OUTSIDE_AFTER
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-compose", step_class="region"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_user_owned_region_file_change_with_a_manual_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """An outside-region Compose edit is manual and verifies its target."""
    repo, base = classed_repository
    _commit(
        repo,
        "change a Compose line outside the region with a check",
        {
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT.replace(
                _COMPOSE_OUTSIDE_BEFORE, _COMPOSE_OUTSIDE_AFTER
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + "  - id: example-compose\n"
            + "    class: manual\n"
            + "    minimum: '0.90.0'\n"
            + "    title: Adopt the Compose frontend command\n"
            + "    adoption_steps:\n"
            + "      - Update the Compose frontend command.\n"
            + "    content_check:\n"
            + '      path: "docker-compose.yml"\n'
            + f'      contains: "{_COMPOSE_OUTSIDE_AFTER}"\n',
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_marker_confined_change_may_declare_region(
    classed_repository: tuple[Path, str],
) -> None:
    """A change inside the marker pair is applied by the region sync."""
    repo, base = classed_repository
    _commit(
        repo,
        "change only the Compose region body",
        {
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT.replace(
                _COMPOSE_INSIDE_BEFORE, _COMPOSE_INSIDE_AFTER
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-compose-region", step_class="region"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_lock_only_step_cannot_declare_managed(
    classed_repository: tuple[Path, str],
) -> None:
    """A lock-only change is informational, never a managed write."""
    repo, base = classed_repository
    _commit(
        repo,
        "misclassify the lockfile change",
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-lock-only", step_class="managed"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require informational" in result.stderr


def test_informational_step_with_a_malformed_check_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A supplied check must be well shaped even when the class needs none."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare an informational step with a broken check",
        {
            LOCK_TEMPLATE: "lock v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + "  - id: example-lock-only\n"
            + "    class: informational\n"
            + "    minimum: '0.90.0'\n"
            + "    title: Refresh the lockfile\n"
            + "    adoption_steps: [s]\n"
            + "    content_check: text\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "malformed content/hash check" in result.stderr


def test_staged_outside_region_change_with_region_class_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """The pre-commit path also distinguishes marker regions from user lines."""
    repo, _ = classed_repository
    _stage(
        repo,
        {
            COMPOSE_TEMPLATE: _COMPOSE_TEMPLATE_TEXT.replace(
                _COMPOSE_OUTSIDE_BEFORE, _COMPOSE_OUTSIDE_AFTER
            ),
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-compose", step_class="region"),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


def test_renamed_region_markers_require_manual_ownership(
    classed_repository: tuple[Path, str],
) -> None:
    """A renamed marker pair is no longer a region the sync can apply."""
    repo, base = classed_repository
    renamed = _COMPOSE_TEMPLATE_TEXT.replace(
        "# QuickScale module environment (managed)",
        "# QuickScale module env (managed)",
    ).replace(
        "# End QuickScale module environment",
        "# End QuickScale module env",
    )
    _commit(
        repo,
        "rename the Compose region markers",
        {
            COMPOSE_TEMPLATE: renamed,
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(step_id="example-compose-markers", step_class="region"),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "the changed files require manual" in result.stderr


# ---------------------------------------------------------------------------
# per-step identity for the project declaration
# ---------------------------------------------------------------------------

_IDENTITY_STEP = (
    "  - id: example-existing\n"
    "    class: manual\n"
    "    content_check:\n"
    '      path: "<package>/settings/base.py"\n'
    '      contains: "REST_FRAMEWORK"\n'
    "    minimum: '0.90.0'\n"
    "    title: Adopt the existing change\n"
    "    adoption_steps:\n"
    "      - Follow the existing adoption step.\n"
)


_IDENTITY_LOCKSTEP_STEP = (
    "  - id: example-lockstep\n"
    "    class: manual\n"
    "    content_check:\n"
    '      path: "pyproject.toml"\n'
    "      toml_lockstep_dependency: quickscale-ui\n"
    "    minimum: '0.91.0'\n"
    "    title: Adopt the lockstep witness\n"
    "    adoption_steps:\n"
    "      - Follow the lockstep adoption step.\n"
)


def _identity_declaration(step: str = _IDENTITY_STEP) -> str:
    return "step_identity_since: '0.90.0'\nsteps:\n" + step


def _identity_rewrite(step: str, contains: str) -> str:
    return step.replace('contains: "REST_FRAMEWORK"', f'contains: "{contains}"')


_SPLIT_INDEX = "step_identity_since: '0.90.0'\n"

_IDENTITY_NEW_STEP = (
    "  - id: example-new-step\n"
    "    class: manual\n"
    "    content_check:\n"
    '      path: "<package>/settings/base.py"\n'
    '      contains: "NEW_MARKER"\n'
    "    minimum: '0.90.0'\n"
    "    title: Adopt the new change\n"
    "    adoption_steps:\n"
    "      - Follow the new adoption step.\n"
)


def _split_step(step: str = _IDENTITY_STEP, *, order: int = 0) -> str:
    """Return one step as a split-layout release-file entry with its order."""
    lines = step.splitlines(keepends=True)
    id_index = next(index for index, line in enumerate(lines) if line.startswith("  - id:"))
    lines.insert(id_index + 1, f"    order: {order}\n")
    return "".join(lines)


def _split_declaration_files(step: str = _IDENTITY_STEP) -> dict[str, str]:
    """Return the split-layout declaration files carrying one step."""
    return {
        DECLARATION: _SPLIT_INDEX,
        DECLARATION_RELEASE: "steps:\n" + _split_step(step),
    }


@pytest.fixture
def split_identity_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration already uses the split layout."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", **_split_declaration_files()},
    )
    return repo, base


@pytest.fixture
def identity_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration activates the identity rule."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: _identity_declaration()},
    )
    return repo, base


@pytest.fixture
def lockstep_identity_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration includes a lockstep witness step."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            "README.md": "initial\n",
            DECLARATION: _identity_declaration(_IDENTITY_STEP + _IDENTITY_LOCKSTEP_STEP),
        },
    )
    return repo, base


@pytest.fixture
def pre_identity_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a repository whose declaration predates the identity rule."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {"README.md": "initial\n", DECLARATION: "steps:\n" + _IDENTITY_STEP},
    )
    return repo, base


def test_declaration_only_semantic_rewrite_fails(
    identity_repository: tuple[Path, str],
) -> None:
    """Rewriting an adopted check under its old id is the step-identity rule defect."""
    repo, base = identity_repository
    commit = _commit(
        repo,
        "rewrite the adopted check",
        {
            DECLARATION: _identity_declaration(
                _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert "example-existing" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_prose_only_edit_with_the_marker_passes(
    identity_repository: tuple[Path, str],
) -> None:
    """A reviewed prose edit keeps its id with the explicit marker."""
    repo, base = identity_repository
    _commit(
        repo,
        "clarify the adoption prose",
        {
            DECLARATION: _identity_declaration(
                _IDENTITY_STEP.replace(
                    "    title: Adopt the existing change\n",
                    "    prose_only: true\n    title: Adopt the existing change clearly\n",
                )
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_prose_only_edit_without_the_marker_fails(
    identity_repository: tuple[Path, str],
) -> None:
    """A prose edit needs the explicit reviewed marker on the changed step."""
    repo, base = identity_repository
    _commit(
        repo,
        "clarify the adoption prose without the marker",
        {
            DECLARATION: _identity_declaration(
                _IDENTITY_STEP.replace(
                    "    title: Adopt the existing change\n",
                    "    title: Adopt the existing change clearly\n",
                )
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "prose_only marker" in result.stderr


def test_prose_only_marker_does_not_excuse_a_semantic_rewrite(
    identity_repository: tuple[Path, str],
) -> None:
    """The marker certifies prose; changed evidence still needs a new id."""
    repo, base = identity_repository
    step = _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(").replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the existing change\n",
    )
    _commit(repo, "mark a rewritten check as prose", {DECLARATION: _identity_declaration(step)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_prose_only_marker_does_not_excuse_a_lockstep_release_change(
    lockstep_identity_repository: tuple[Path, str],
) -> None:
    """Raising a lockstep witness's minimum threshold needs a new id."""
    repo, base = lockstep_identity_repository
    step = _IDENTITY_LOCKSTEP_STEP.replace("minimum: '0.91.0'", "minimum: '0.92.0'").replace(
        "    title: Adopt the lockstep witness\n",
        "    prose_only: true\n    title: Adopt the lockstep witness\n",
    )
    commit = _commit(
        repo,
        "raise the lockstep threshold under the same id",
        {DECLARATION: _identity_declaration(_IDENTITY_STEP + step)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert "example-lockstep" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_prose_only_title_edit_on_lockstep_step_passes(
    lockstep_identity_repository: tuple[Path, str],
) -> None:
    """A title-only edit on a lockstep step keeps its id with the marker."""
    repo, base = lockstep_identity_repository
    step = _IDENTITY_LOCKSTEP_STEP.replace(
        "title: Adopt the lockstep witness",
        "title: Adopt the lockstep witness clearly",
    ).replace(
        "    minimum: '0.91.0'\n",
        "    prose_only: true\n    minimum: '0.91.0'\n",
    )
    _commit(
        repo,
        "clarify the lockstep adoption title",
        {DECLARATION: _identity_declaration(_IDENTITY_STEP + step)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_reissuing_a_step_id_passes(identity_repository: tuple[Path, str]) -> None:
    """A new id is the identity a changed step's evidence needs."""
    repo, base = identity_repository
    _commit(
        repo,
        "reissue the changed step",
        {
            DECLARATION: _identity_declaration(
                _IDENTITY_STEP.replace("example-existing", "example-existing-v2")
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_identity_rule_at_head_governs_the_net_diff(
    pre_identity_repository: tuple[Path, str],
) -> None:
    """Endpoint semantics: the head declaration's identity rule governs the diff."""
    repo, base = pre_identity_repository
    _commit(
        repo,
        "historical rewrite",
        {DECLARATION: "steps:\n" + _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")},
    )
    _commit(
        repo,
        "activate the identity rule",
        {
            DECLARATION: _identity_declaration(
                _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_post_boundary_step_rewrite_fails(
    pre_identity_repository: tuple[Path, str],
) -> None:
    """After the boundary lands, the same rewrite needs a new id."""
    repo, base = pre_identity_repository
    _commit(repo, "activate the identity rule", {DECLARATION: _identity_declaration()})
    commit = _commit(
        repo,
        "rewrite after the boundary",
        {
            DECLARATION: _identity_declaration(
                _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert commit[:12] in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_staged_semantic_rewrite_fails(identity_repository: tuple[Path, str]) -> None:
    """The pre-commit path also refuses an id whose evidence changed."""
    repo, _ = identity_repository
    _stage(
        repo,
        {
            DECLARATION: _identity_declaration(
                _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")
            )
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_staged_merge_identity_boundary_from_merge_head_fails(
    pre_identity_repository: tuple[Path, str],
) -> None:
    """A staged merge carries the boundary when only MERGE_HEAD has it."""
    repo, _ = pre_identity_repository
    feature_declaration = _identity_declaration(
        _IDENTITY_STEP.replace(
            "    title: Adopt the existing change\n",
            "    title: Adopt the feature wording\n",
        )
    )
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "activate the identity rule", {DECLARATION: feature_declaration})
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main edits the prose before the boundary",
        {
            DECLARATION: "steps:\n"
            + _IDENTITY_STEP.replace(
                "    title: Adopt the existing change\n",
                "    title: Adopt the main wording\n",
            )
        },
    )
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / DECLARATION).write_text(
        _identity_declaration(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_merge_resolution_semantic_rewrite_fails(
    identity_repository: tuple[Path, str],
) -> None:
    """A merge resolution that rewrites an adopted check needs a new id."""
    repo, base = identity_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature edits the prose",
        {
            DECLARATION: _identity_declaration(
                _IDENTITY_STEP.replace(
                    "    title: Adopt the existing change\n",
                    "    prose_only: true\n    title: Adopt the feature wording\n",
                )
            )
        },
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main edits the prose",
        {
            DECLARATION: _identity_declaration(
                _IDENTITY_STEP.replace(
                    "    title: Adopt the existing change\n",
                    "    prose_only: true\n    title: Adopt the main wording\n",
                )
            )
        },
    )
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / DECLARATION).write_text(
        _identity_declaration(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a rewritten adopted step")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_split_move_only_passes_identity_rule(
    identity_repository: tuple[Path, str],
) -> None:
    """Relocating a step into its release file is not an adopted-step edit."""
    repo, base = identity_repository
    _commit(repo, "move the step into its release file", _split_declaration_files())

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_split_move_with_body_edit_fails_identity_rule(
    identity_repository: tuple[Path, str],
) -> None:
    """A move that also rewrites the adopted check still needs a new id."""
    repo, base = identity_repository
    _commit(
        repo,
        "move and rewrite the adopted step",
        _split_declaration_files(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")),
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_staged_split_move_only_passes(identity_repository: tuple[Path, str]) -> None:
    """The staged path also reads a move-only split as no edit."""
    repo, _ = identity_repository
    _stage(repo, _split_declaration_files())

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_release_file_only_new_step_satisfies_template_change(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A new step confined to a release file declares a template change."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and add a release-file step",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_release_file_body_edit_without_new_step_fails_template_change(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A release-file rewrite without a fresh id leaves a template change undeclared."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and rewrite a release-file step",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no new adoption step id" in result.stderr


def test_split_template_rejection_directs_to_the_release_file(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A split revision's remediation names the release file, never the index."""
    repo, base = split_identity_repository
    _commit(repo, "change a template without a step", {SETTINGS_TEMPLATE: "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "contract_steps/<release>.yml" in result.stderr
    assert "matching the new step's minimum" in result.stderr
    assert f"Declare the change in {DECLARATION} under" not in result.stderr


def test_staged_release_file_semantic_rewrite_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path refuses a release-file rewrite under the old id."""
    repo, _ = split_identity_repository
    _stage(
        repo,
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework("))
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "changed its class, check, targets, or optionality" in result.stderr


def test_staged_release_file_new_step_satisfies_template_change(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A staged release-file-only new step declares a staged template change."""
    repo, _ = split_identity_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def _declare_module_step_in_split_repo(repo: Path) -> str:
    """Commit the billing manifest vintage (source and snapshot) on a split repo."""
    return _commit(
        repo,
        "declare the module step in its manifest",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED, BUNDLED_MANIFEST: _MANIFEST_DECLARED},
    )


def test_module_vintage_move_to_release_file_passes(
    split_identity_repository: tuple[Path, str],
) -> None:
    """Folding a manifest vintage into its release file is not a step edit."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _commit(
        repo,
        "fold the module vintage into its release file",
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089,
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_module_vintage_dropped_instead_of_moved_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """Removing the block without a release entry drops the logical tuple."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _commit(
        repo,
        "drop the module vintage",
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert SOURCE_MANIFEST in result.stderr
    assert "manifest contract_vintage removed" in result.stderr


def test_module_vintage_changed_while_moving_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A move that also rewrites the text under the same id still fails."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _commit(
        repo,
        "fold and rewrite the module vintage",
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089_REWORDED,
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "step text changed without a new id" in result.stderr


def test_staged_module_vintage_move_to_release_file_passes(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path also reads a byte-equivalent fold as no edit."""
    repo, _ = split_identity_repository
    _declare_module_step_in_split_repo(repo)
    _stage(
        repo,
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089,
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_staged_module_vintage_drop_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A staged block removal with no release entry drops the logical tuple."""
    repo, _ = split_identity_repository
    _declare_module_step_in_split_repo(repo)
    _stage(
        repo,
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "manifest contract_vintage removed" in result.stderr


def test_staged_module_vintage_changed_while_moving_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A staged fold that rewrites the text under the same id fails."""
    repo, _ = split_identity_repository
    _declare_module_step_in_split_repo(repo)
    _stage(
        repo,
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089_REWORDED,
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "step text changed without a new id" in result.stderr


def _merge_feature_branch(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )


def test_merge_resolution_folding_module_vintage_passes(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A resolution that folds the vintage into its release file passes."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature folds the step into its release file",
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089,
        },
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main tweaks manifest metadata",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED + "settings:\n  A: 1\n"},
    )
    conflict = _merge_feature_branch(repo)
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / SOURCE_MANIFEST).write_text(
        _MANIFEST_WITHOUT_VINTAGE + "settings:\n  A: 1\n", encoding="utf-8"
    )
    (repo / BUNDLED_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with the folded module vintage")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_merge_resolution_rewriting_folded_module_vintage_passes(
    split_identity_repository: tuple[Path, str],
) -> None:
    """Net against the base the folded vintage is a new-id renewal, so it passes."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature renews the step",
        {SOURCE_MANIFEST: _MANIFEST_RENEWED, BUNDLED_MANIFEST: _MANIFEST_RENEWED},
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main tweaks manifest metadata",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED + "settings:\n  A: 1\n"},
    )
    conflict = _merge_feature_branch(repo)
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / SOURCE_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    (repo / BUNDLED_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    (repo / _RELEASE_089).parent.mkdir(parents=True, exist_ok=True)
    (repo / _RELEASE_089).write_text(
        _MODULE_ENTRY_089_REWORDED.replace(
            "example-stripe-webhook-version", "example-stripe-webhook-version-v2"
        ).replace("new API version", "third API version"),
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a rewritten folded vintage")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_merge_resolution_dropping_module_vintage_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A resolution that drops the vintage from every source fails."""
    repo, _ = split_identity_repository
    base = _declare_module_step_in_split_repo(repo)
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(repo, "feature renews the step", {SOURCE_MANIFEST: _MANIFEST_RENEWED})
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main tweaks manifest metadata",
        {SOURCE_MANIFEST: _MANIFEST_DECLARED + "settings:\n  A: 1\n"},
    )
    conflict = _merge_feature_branch(repo)
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / SOURCE_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    (repo / BUNDLED_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a dropped module vintage")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "manifest contract_vintage removed" in result.stderr


def test_second_release_entry_for_one_module_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """Two release entries for one module are a declaration synthesis cannot read."""
    repo, _ = split_identity_repository
    base = _commit(
        repo,
        "declare the module vintage in its release file",
        {_RELEASE_089: _MODULE_ENTRY_089},
    )
    _commit(
        repo,
        "append a second vintage for the same module",
        {
            _RELEASE_089: _MODULE_ENTRY_089
            + "  - module: billing\n"
            + "    id: example-stripe-webhook-version-v2\n"
            + "    manual_adoption_steps:\n"
            + "      - Recreate the webhook endpoint at the new API version.\n"
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "multiple module vintages for one module" in result.stderr


def _mixed_parent_drop_repo(repo: Path) -> str:
    """
    Build the mixed-parent merge whose resolution drops billing's vintage.

    One parent folds the vintage into its release file, the other renews it
    in the manifest and declares an orgs entry; the stored resolution takes
    the first parent's manifest and the second parent's release file, so no
    file differs from both parents.
    """
    base = _declare_module_step_in_split_repo(repo)
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature folds the step into its release file",
        {
            SOURCE_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: _MODULE_ENTRY_089,
        },
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main renews the step and declares an orgs entry",
        {
            SOURCE_MANIFEST: _MANIFEST_RENEWED,
            BUNDLED_MANIFEST: _MANIFEST_WITHOUT_VINTAGE,
            _RELEASE_089: (
                "module_steps:\n"
                "  - module: orgs\n"
                "    id: example-orgs-check\n"
                "    manual_adoption_steps:\n"
                "      - Classify provider-ID fields.\n"
            ),
        },
    )
    conflict = _merge_feature_branch(repo)
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / SOURCE_MANIFEST).write_text(_MANIFEST_WITHOUT_VINTAGE, encoding="utf-8")
    (repo / _RELEASE_089).write_text(
        "module_steps:\n"
        "  - module: orgs\n"
        "    id: example-orgs-check\n"
        "    manual_adoption_steps:\n"
        "      - Classify provider-ID fields.\n",
        encoding="utf-8",
    )
    _git(repo, "add", "-A")
    return base


def test_merge_combining_manifest_and_release_removals_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A merge taking each parent's removal drops the vintage both declared."""
    repo, _ = split_identity_repository
    base = _mixed_parent_drop_repo(repo)
    _git(repo, "commit", "-qm", "merge combining both removals")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "manifest contract_vintage removed" in result.stderr


def test_staged_merge_combining_manifest_and_release_removals_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged merge path sees the same whole-tree drop."""
    repo, _ = split_identity_repository
    _mixed_parent_drop_repo(repo)

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "manifest contract_vintage removed" in result.stderr


def test_merge_resolution_release_file_new_step_with_template_passes(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A merge resolution adding a release-file step declares its template change."""
    repo, base = split_identity_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature edits the release-file prose",
        _split_declaration_files(
            _IDENTITY_STEP.replace(
                "    title: Adopt the existing change\n",
                "    prose_only: true\n    title: Adopt the feature wording\n",
            )
        ),
    )
    _git(repo, "checkout", "-q", "-")
    main_prose = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the main wording\n",
    )
    _commit(repo, "main edits the release-file prose", _split_declaration_files(main_prose))
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    resolved_release = (
        "steps:\n" + _split_step(main_prose) + "\n" + _split_step(_IDENTITY_NEW_STEP, order=1)
    )
    (repo / DECLARATION_RELEASE).write_text(resolved_release, encoding="utf-8")
    (repo / SETTINGS_TEMPLATE).parent.mkdir(parents=True, exist_ok=True)
    (repo / SETTINGS_TEMPLATE).write_text("changed\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a release-file step and template change")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_deleting_every_release_file_fails_closed(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A split index with no release files left is malformed, not empty."""
    repo, base = split_identity_repository
    (repo / DECLARATION_RELEASE).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the release file")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "declares no steps" in result.stderr


def test_staged_index_deletion_with_release_step_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A staged index deletion is refused even with a fresh release-file step."""
    repo, _ = split_identity_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            ),
        },
    )
    (repo / DECLARATION).unlink()
    _git(repo, "add", "-A")

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "staged for deletion" in result.stderr


def test_committed_index_deletion_with_release_step_fails_closed(
    split_identity_repository: tuple[Path, str],
) -> None:
    """Release files without their index fail closed in a committed range."""
    repo, base = split_identity_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            ),
        },
    )
    (repo / DECLARATION).unlink()
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "delete the declaration index")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "is missing while release files" in result.stderr


def test_merge_resolution_release_file_rewrite_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A merge resolution that rewrites a release-file step needs a new id."""
    repo, base = split_identity_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature edits the release-file prose",
        _split_declaration_files(
            _IDENTITY_STEP.replace(
                "    title: Adopt the existing change\n",
                "    prose_only: true\n    title: Adopt the feature wording\n",
            )
        ),
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main edits the release-file prose",
        _split_declaration_files(
            _IDENTITY_STEP.replace(
                "    title: Adopt the existing change\n",
                "    prose_only: true\n    title: Adopt the main wording\n",
            )
        ),
    )
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    resolved = _split_declaration_files(
        _identity_rewrite(_IDENTITY_STEP, "compose_rest_framework(")
    )
    (repo / DECLARATION_RELEASE).write_text(resolved[DECLARATION_RELEASE], encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a rewritten release-file step")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "changed its class, check, targets, or optionality" in result.stderr


#: A release file named for a different release than its steps declare.
_WRONG_RELEASE = "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml"


def _eligible_credit_repository(tmp_path: Path, *, tag_floor: bool = True) -> tuple[Path, str]:
    """Build a split repo at VERSION 0.91.0 with the 0.90.0 floor declared."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            "VERSION": "0.91.0\n",
            DECLARATION: "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\n",
            DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_STEP),
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": "steps: []\n",
        },
    )
    if tag_floor:
        _git(repo, "tag", "0.90.0", base)
    return repo, base


@pytest.mark.parametrize(
    ("release_file", "minimum", "expected"),
    [
        ("quickscale_core/src/quickscale_core/data/contract_steps/0.89.0.yml", "0.89.0", 1),
        ("quickscale_core/src/quickscale_core/data/contract_steps/0.92.0.yml", "0.92.0", 1),
        ("quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml", "0.91.0", 0),
    ],
)
def test_only_an_eligible_current_release_step_credits_a_change(
    tmp_path: Path, release_file: str, minimum: str, expected: int
) -> None:
    """A below-floor or future-release step is not an applicable current step."""
    repo, base = _eligible_credit_repository(tmp_path)
    step = _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", f"minimum: '{minimum}'")
    _commit(
        repo,
        "change a template and file the step",
        {
            SETTINGS_TEMPLATE: "changed\n",
            release_file: "steps:\n" + _split_step(step, order=9),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == expected, result.stderr
    if expected == 1:
        assert "no eligible current-release adoption step id" in result.stderr


def test_backfilled_published_release_step_does_not_credit(tmp_path: Path) -> None:
    """A step appended to a tagged release file never credits a new change."""
    repo, base = _eligible_credit_repository(tmp_path)
    _commit(
        repo,
        "backfill a step into the published release file",
        {
            "VERSION": "0.90.0\n",
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_IDENTITY_NEW_STEP, order=1),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "no eligible current-release adoption step id" in result.stderr


def test_pre_stamp_candidate_step_credits_the_change(tmp_path: Path) -> None:
    """Before the stamp, the in-progress release file is the shipping one."""
    repo, base = _eligible_credit_repository(tmp_path)
    _commit(
        repo,
        "declare the candidate step before the version stamp",
        {
            "VERSION": "0.90.0\n",
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n"
                + _split_step(
                    _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'"),
                    order=1,
                )
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def _published_module_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a split repo whose 0.90.0 tag ships the billing module vintage."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    base = _commit(
        repo,
        "initial",
        {
            "VERSION": "0.91.0\n",
            DECLARATION: "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\n",
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\nmodule_steps:\n"
            + "  - module: billing\n"
            + "    id: example-stripe-webhook-version\n"
            + "    manual_adoption_steps:\n"
            + "      - Recreate the webhook endpoint at the current API version.\n",
        },
    )
    _git(repo, "tag", "0.90.0", base)
    return repo, base


def test_published_module_vintage_replaced_in_released_file_fails(tmp_path: Path) -> None:
    """Renewing a published module entry in place edits a released obligation."""
    repo, base = _published_module_repository(tmp_path)
    _commit(
        repo,
        "renew the published billing entry under a fresh id",
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\nmodule_steps:\n"
            + "  - module: billing\n"
            + "    id: example-stripe-webhook-version-v2\n"
            + "    manual_adoption_steps:\n"
            + "      - Recreate the webhook endpoint at the new API version.\n",
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "published module vintage 0.90.0/billing/example-stripe-webhook-version" in (
        result.stderr
    )


def test_staged_published_module_vintage_replaced_in_released_file_fails(
    tmp_path: Path,
) -> None:
    """The staged path protects the same published module obligation."""
    repo, _base = _published_module_repository(tmp_path)
    _stage(
        repo,
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\nmodule_steps:\n"
            + "  - module: billing\n"
            + "    id: example-stripe-webhook-version-v2\n"
            + "    manual_adoption_steps:\n"
            + "      - Recreate the webhook endpoint at the new API version.\n",
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "published module vintage 0.90.0/billing/example-stripe-webhook-version" in (
        result.stderr
    )


def test_published_step_removal_without_a_successor_fails(tmp_path: Path) -> None:
    """Removing a step from a tagged release file is a released edit."""
    repo, base = _eligible_credit_repository(tmp_path)
    _commit(
        repo,
        "remove the published step",
        {DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_NEW_STEP, order=1)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "published step 0.90.0/example-existing removed" in result.stderr


def test_published_step_moved_to_another_release_fails(tmp_path: Path) -> None:
    """Moving a published step changes its release key: a released edit."""
    repo, base = _eligible_credit_repository(tmp_path)
    moved = _IDENTITY_STEP.replace("minimum: '0.90.0'", "minimum: '0.91.0'").replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the existing change\n",
    )
    _commit(
        repo,
        "move the published step into the next release file",
        {
            DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_NEW_STEP, order=1),
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n" + _split_step(moved, order=2)
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "published step 0.90.0/example-existing moved to 0.91.0/example-existing" in (
        result.stderr
    )


def test_base_before_the_floor_tag_fails_closed(tmp_path: Path) -> None:
    """A base predating the floor tag is refused before pre-floor reads."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    declaration = "step_identity_since: '0.90.0'\ndirect_upgrade_floor: '0.90.0'\nsteps: []\n"
    pre_floor = _commit(repo, "initial", {"VERSION": "0.91.0\n", DECLARATION: declaration})
    floor_commit = _commit(repo, "floor", {"README.md": "floor\n"})
    _git(repo, "tag", "0.90.0", floor_commit)
    _commit(repo, "tweak a template", {SETTINGS_TEMPLATE: "changed\n"})

    result = _run(repo, "--base-ref", pre_floor)

    assert result.returncode == 2
    assert "predates the direct-upgrade floor" in result.stderr


def test_missing_floor_tag_fails_closed(tmp_path: Path) -> None:
    """A declared floor whose tag is absent cannot bound the comparison."""
    repo, base = _eligible_credit_repository(tmp_path, tag_floor=False)
    _commit(repo, "tweak a template", {SETTINGS_TEMPLATE: "changed\n"})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "direct-upgrade floor tag 0.90.0 is unavailable" in result.stderr


def test_release_file_step_in_wrong_release_file_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A step whose minimum names another release is not credited as declared."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and add a step to the wrong release file",
        {
            SETTINGS_TEMPLATE: "changed\n",
            _WRONG_RELEASE: "steps:\n" + _split_step(_IDENTITY_NEW_STEP, order=1),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "must equal its release file" in result.stderr
    assert "0.91.0" in result.stderr


def test_staged_release_file_step_in_wrong_release_file_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path refuses a step filed under the wrong release."""
    repo, _ = split_identity_repository
    _stage(repo, {_WRONG_RELEASE: "steps:\n" + _split_step(_IDENTITY_NEW_STEP, order=1)})

    result = _run(repo, "--staged")

    assert result.returncode == 2
    assert "must equal its release file" in result.stderr
    assert "0.91.0" in result.stderr


def test_merge_resolution_release_file_step_in_wrong_release_file_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A merge resolution filing a step under the wrong release fails closed."""
    repo, base = split_identity_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature edits the release-file prose",
        _split_declaration_files(
            _IDENTITY_STEP.replace(
                "    title: Adopt the existing change\n",
                "    prose_only: true\n    title: Adopt the feature wording\n",
            )
        ),
    )
    _git(repo, "checkout", "-q", "-")
    main_prose = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the main wording\n",
    )
    _commit(repo, "main edits the release-file prose", _split_declaration_files(main_prose))
    conflict = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert conflict.returncode != 0, "the branches must conflict for a resolution"
    (repo / DECLARATION_RELEASE).write_text("steps:\n" + _split_step(main_prose), encoding="utf-8")
    (repo / _WRONG_RELEASE).parent.mkdir(parents=True, exist_ok=True)
    (repo / _WRONG_RELEASE).write_text(
        "steps:\n" + _split_step(_IDENTITY_NEW_STEP, order=1), encoding="utf-8"
    )
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "merge with a step in the wrong release file")

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "must equal its release file" in result.stderr
    assert "0.91.0" in result.stderr


def test_staged_release_file_duplicate_order_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path refuses a split step reusing a declared order."""
    repo, _ = split_identity_repository
    _stage(
        repo,
        {
            DECLARATION_RELEASE: (
                "steps:\n" + _split_step(_IDENTITY_STEP) + "\n" + _split_step(_IDENTITY_NEW_STEP)
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 2
    assert "duplicates" in result.stderr


def test_release_file_duplicate_order_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A commit reusing a split order is not credited as declaring its step."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and add a step reusing an order",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n" + _split_step(_IDENTITY_STEP) + "\n" + _split_step(_IDENTITY_NEW_STEP)
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "duplicates" in result.stderr


def test_staged_release_file_missing_order_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path refuses a split step that declares no order."""
    repo, _ = split_identity_repository
    _stage(
        repo,
        {
            DECLARATION_RELEASE: (
                "steps:\n" + _split_step(_IDENTITY_STEP) + "\n" + _IDENTITY_NEW_STEP
            ),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 2
    assert "is required in a split contract declaration" in result.stderr


def _duplicate_id_hiding_invalid_order() -> str:
    """Return split rows whose repeated id would collapse before order checks."""
    return (
        "steps:\n"
        + _split_step(_IDENTITY_STEP)
        + "\n"
        + _split_step(_IDENTITY_NEW_STEP)
        + "\n"
        + _split_step(_IDENTITY_NEW_STEP, order=1)
    )


def test_staged_release_file_duplicate_id_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The staged path refuses a repeated split id instead of collapsing it."""
    repo, _ = split_identity_repository
    _stage(repo, {DECLARATION_RELEASE: _duplicate_id_hiding_invalid_order()})

    result = _run(repo, "--staged")

    assert result.returncode == 2
    assert "duplicates" in result.stderr


def test_release_file_duplicate_id_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A commit repeating a split id fails instead of hiding its order reuse."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and repeat a release-file step id",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: _duplicate_id_hiding_invalid_order(),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "duplicates" in result.stderr


def test_staged_clean_merge_with_colliding_orders_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A clean merge combining two next orders fails staged validation."""
    repo, _base = split_identity_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature appends a release-file step",
        {
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            )
        },
    )
    _git(repo, "checkout", "-q", "-")
    _commit(
        repo,
        "main appends a lockstep step",
        {
            "quickscale_core/src/quickscale_core/data/contract_steps/0.91.0.yml": (
                "steps:\n" + _split_step(_IDENTITY_LOCKSTEP_STEP, order=1)
            )
        },
    )
    _git(repo, "merge", "-q", "--no-commit", "feature")

    result = _run(repo, "--staged")

    assert result.returncode == 2
    assert "duplicates" in result.stderr


def test_release_file_noncanonical_stem_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A step filed under a non-canonical release stem is not credited."""
    repo, base = split_identity_repository
    noncanonical = _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.090.0'")
    _commit(
        repo,
        "change a template and add a step under a noncanonical stem",
        {
            SETTINGS_TEMPLATE: "changed\n",
            "quickscale_core/src/quickscale_core/data/contract_steps/0.090.0.yml": (
                "steps:\n" + _split_step(noncanonical)
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "canonical" in result.stderr


def test_release_file_module_entry_with_order_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A new project step is not credited beside an unloadable module entry."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template, add a step and an ordered module entry",
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
                + "\nmodule_steps:\n"
                "  - module: billing\n"
                "    id: example-module-step\n"
                "    minimum: '0.90.0'\n"
                "    order: 2\n"
                "    manual_adoption_steps:\n"
                "      - Follow the module adoption step.\n"
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "unknown key 'order'" in result.stderr


#: Child locale pinning the gate to an ASCII filesystem encoding while the
#: fixture itself is created under the parent's UTF-8 locale.
_ASCII_LOCALE_ENV = {"LC_ALL": "C", "PYTHONCOERCECLOCALE": "0", "PYTHONUTF8": "0"}

#: A release filename Git quotes by default (fullwidth digits), so naive
#: line-based path handling hides it from the gate.
_NONCANONICAL_RELEASE = (
    "quickscale_core/src/quickscale_core/data/contract_steps/0.\uff19\uff11.0.yml"
)


def _noncanonical_release_step() -> str:
    """Return one otherwise valid step declaring the non-canonical minimum."""
    step = _IDENTITY_NEW_STEP.replace("minimum: '0.90.0'", "minimum: '0.\uff19\uff11.0'")
    return "steps:\n" + _split_step(step, order=1)


def test_staged_noncanonical_release_filename_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A Git-quoted release filename is enumerated and refused when staged."""
    repo, _base = split_identity_repository
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "changed\n",
            DECLARATION_RELEASE: (
                "steps:\n"
                + _split_step(_IDENTITY_STEP)
                + "\n"
                + _split_step(_IDENTITY_NEW_STEP, order=1)
            ),
            _NONCANONICAL_RELEASE: _noncanonical_release_step(),
        },
    )

    result = _run(repo, "--staged", environment=_ASCII_LOCALE_ENV)

    assert result.returncode == 2
    assert "canonical" in result.stderr


def test_noncanonical_release_filename_fails(
    split_identity_repository: tuple[Path, str],
) -> None:
    """A Git-quoted release filename is enumerated and refused when committed."""
    repo, base = split_identity_repository
    _commit(
        repo,
        "change a template and add a step under a quoted filename",
        {
            SETTINGS_TEMPLATE: "changed\n",
            _NONCANONICAL_RELEASE: _noncanonical_release_step(),
        },
    )

    result = _run(repo, "--base-ref", base, environment=_ASCII_LOCALE_ENV)

    assert result.returncode == 2
    assert "canonical" in result.stderr


def test_configured_pre_commit_runner_rejects_release_file_rewrite(
    split_identity_repository: tuple[Path, str],
) -> None:
    """The real pre-commit runner rejects a staged release-file rewrite."""
    repo, _ = split_identity_repository
    config = yaml.safe_load((REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    configured = next(
        hook
        for repo_entry in config["repos"]
        for hook in repo_entry["hooks"]
        if hook.get("id") == "project-contract-vintage"
    )
    assert configured["entry"] == (
        "poetry run python scripts/check_project_contract_vintage.py --staged"
    )
    assert re.compile(configured["files"]).match(DECLARATION_RELEASE)
    # Replay the configured hook verbatim (stages, files, always_run) through
    # the real runner; only the interpreter/script path are made absolute so
    # the scratch repo outside this tree can execute the same entry.
    scratch_hook = dict(configured)
    scratch_hook["entry"] = (
        configured["entry"]
        .replace("poetry run python", sys.executable)
        .replace("scripts/check_project_contract_vintage.py", str(CHECKER))
    )
    (repo / ".pre-commit-config.yaml").write_text(
        yaml.safe_dump({"repos": [{"repo": "local", "hooks": [scratch_hook]}]}, sort_keys=False),
        encoding="utf-8",
    )
    _stage(
        repo,
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_identity_rewrite(_IDENTITY_STEP, "compose_rest_framework("))
        },
    )

    result = subprocess.run(
        [sys.executable, "-m", "pre_commit", "run", "project-contract-vintage"],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )

    assert result.returncode != 0
    assert "changed its class, check, targets, or optionality" in (result.stdout + result.stderr)


# ---------------------------------------------------------------------------
# Malformed check targets under existing ids
# ---------------------------------------------------------------------------

_TWO_MODE_CHECK = (
    "    content_check:\n"
    '      path: "<package>/settings/base.py"\n'
    '      contains: "REST_FRAMEWORK"\n'
    '      sha256: "' + "a" * 64 + '"\n'
)
_ZERO_MODE_CHECK = '    content_check:\n      path: "<package>/settings/base.py"\n'
_EMPTY_MODE_CHECK = (
    '    content_check:\n      path: "<package>/settings/base.py"\n      contains: ""\n'
)


def _existing_step_declaration(content_check: str) -> str:
    return (
        _CLASSIFIED_DECLARATION
        + "steps:\n"
        + _classed_step(
            step_id="example-existing",
            step_class="manual",
            content_check=content_check,
        )
    )


def _existing_plus_new_declaration(existing_check: str) -> str:
    return (
        _CLASSIFIED_DECLARATION
        + "steps:\n"
        + _classed_step(
            step_id="example-existing",
            step_class="manual",
            content_check=existing_check,
        )
        + _classed_step(
            step_id="example-new-manual",
            step_class="manual",
            content_check=_check_block(),
        )
    )


@pytest.mark.parametrize(
    ("existing_check", "diagnostic"),
    [
        (_TWO_MODE_CHECK, "exactly one of contains/contains_any/sha256"),
        (_ZERO_MODE_CHECK, "exactly one of contains/contains_any/sha256"),
        (_EMPTY_MODE_CHECK, "empty contains value"),
    ],
)
def test_existing_malformed_check_target_fails_the_range_gate(
    classed_repository: tuple[Path, str],
    existing_check: str,
    diagnostic: str,
) -> None:
    """A malformed target under an existing id refuses even beside a valid new step."""
    repo, _base = classed_repository
    base = _commit(
        repo,
        "declare the existing step",
        {DECLARATION: _existing_step_declaration(existing_check)},
    )
    _commit(
        repo,
        "change settings and declare a new step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _existing_plus_new_declaration(existing_check),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert diagnostic in result.stderr


def test_existing_well_shaped_check_target_passes_the_range_gate(
    classed_repository: tuple[Path, str],
) -> None:
    """An existing id with a well-shaped target keeps its reading in range mode."""
    repo, _base = classed_repository
    base = _commit(
        repo,
        "declare the existing step",
        {DECLARATION: _existing_step_declaration(_check_block())},
    )
    _commit(
        repo,
        "change settings and declare a new step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _existing_plus_new_declaration(_check_block()),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_existing_malformed_check_target_fails_staged(
    classed_repository: tuple[Path, str],
) -> None:
    """The staged gate refuses a malformed target under an existing id."""
    repo, _base = classed_repository
    _commit(
        repo,
        "declare the existing step",
        {DECLARATION: _existing_step_declaration(_TWO_MODE_CHECK)},
    )
    _stage(
        repo,
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _existing_plus_new_declaration(_TWO_MODE_CHECK),
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "exactly one of contains/contains_any/sha256" in result.stderr


def test_staged_merge_inherited_malformed_check_target_fails(
    classed_repository: tuple[Path, str],
) -> None:
    """A staged merge refuses a malformed target inherited from the merge head."""
    repo, _base = classed_repository
    _git(repo, "checkout", "-q", "-b", "feature")
    _commit(
        repo,
        "feature declares the existing step",
        {DECLARATION: _existing_step_declaration(_TWO_MODE_CHECK)},
    )
    _git(repo, "checkout", "-q", "-")
    _commit(repo, "main notes", {"docs/main.md": "main\n"})
    merge = subprocess.run(
        [
            "git",
            "-c",
            f"core.hooksPath={_empty_hooks(repo)}",
            "-c",
            "commit.gpgsign=false",
            "merge",
            "--no-commit",
            "feature",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert merge.returncode == 0, merge.stderr

    result = _run(repo, "--staged")

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "exactly one of contains/contains_any/sha256" in result.stderr


# ---------------------------------------------------------------------------
# Structural invariants and exact diagnostics owned by this gate
# ---------------------------------------------------------------------------

#: ``(module, facade module name)`` for every private sibling; a sibling must
#: never import its own facade back.
SPLIT_SIBLINGS = {
    "_vintage_declaration": "check_project_contract_vintage",
    "_vintage_emission": "check_project_contract_vintage",
    "_vintage_git": "check_project_contract_vintage",
    "_vintage_identity": "check_project_contract_vintage",
    "_vintage_manifest": "check_project_contract_vintage",
    "_vintage_module_runtime": "check_project_contract_vintage",
    "_vintage_module_vintages": "check_project_contract_vintage",
    "_vintage_staged": "check_project_contract_vintage",
    "_vintage_classes": "check_project_contract_vintage",
    "_vintage_check_modes": "check_project_contract_vintage",
}


def test_every_private_sibling_is_covered() -> None:
    """A new ``_vintage_*`` sibling joins the structural control automatically."""
    scripts = Path(vintage.__file__).parent
    siblings = {path.stem for path in scripts.glob("_vintage_*.py")}
    assert siblings == set(SPLIT_SIBLINGS)


def test_split_siblings_never_import_their_facade() -> None:
    """Siblings reach collaborators through defining siblings, never the facade."""
    for module_name, facade in SPLIT_SIBLINGS.items():
        module = __import__(module_name)
        tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[-1] != facade, (module_name, node.lineno)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[-1] != facade, (module_name, node.lineno)


def test_unsafe_ref_message_is_exact() -> None:
    """An unsafe or empty ref keeps its fail-closed wording."""
    with pytest.raises(vintage.VintageError) as excinfo:
        vintage._resolve_commit("")
    assert str(excinfo.value) == "unsafe or empty Git ref: ''"


def test_declaration_malformed_message_is_exact() -> None:
    """A declaration without a steps list keeps its exact wording."""
    with pytest.raises(vintage.VintageError) as excinfo:
        vintage._declared_step_ids("steps: notalist\n", "at deadbeef")
    assert str(excinfo.value) == (
        f"{vintage.DECLARATION_PATH} at deadbeef must declare a 'steps' list"
    )


def test_module_only_release_content_has_no_project_steps() -> None:
    """A module-only release file declares no project steps, not a malformed list."""
    assert vintage._declared_step_ids("module_steps: []\n", "at deadbeef") == set()


def test_module_vintage_malformed_message_is_exact() -> None:
    """A manifest that is not valid YAML keeps its exact wording."""
    with pytest.raises(vintage.VintageError) as excinfo:
        vintage._module_vintage("not: [valid", "probe")
    assert str(excinfo.value).startswith("cannot parse module manifest probe:")


def test_module_vintage_first_diagnostic_is_minimum() -> None:
    """A manifest with several invalid fields reports the minimum defect first."""
    with pytest.raises(vintage.VintageError) as excinfo:
        vintage._module_vintage(
            "contract_vintage:\n  id: ''\n  minimum: 90\n  manual_adoption_steps: 123\n",
            "probe",
        )
    assert str(excinfo.value) == "module manifest probe contract_vintage.minimum must be a string"


def test_release_module_vintage_first_diagnostic_is_minimum() -> None:
    """A release entry with several invalid fields reports the minimum defect first."""
    module_vintages = __import__("_vintage_module_vintages")
    with pytest.raises(vintage.VintageError) as excinfo:
        module_vintages._release_module_vintages(
            "module_steps:\n  - module: blog\n    id: ''\n    minimum: 90\n",
            "0.91.0.yml",
        )
    assert str(excinfo.value) == "0.91.0.yml module_steps.minimum must be a string"


def test_generator_paths_classification_is_exact() -> None:
    """The generator-path filter keeps its classification."""
    assert vintage._generator_paths(
        (
            "quickscale_core/src/quickscale_core/generator/x.py",
            "quickscale_core/src/quickscale_core/generator/templates/y.j2",
            "other.py",
        )
    ) == ("quickscale_core/src/quickscale_core/generator/x.py",)


def test_manifest_path_classification_is_exact() -> None:
    """The manifest-path predicate keeps its classification."""
    assert vintage._is_module_manifest_path("quickscale_modules/auth/module.yml") is True
    assert (
        vintage._is_module_manifest_path(
            "quickscale_core/src/quickscale_core/data/manifests/auth/module.yml"
        )
        is True
    )
    assert vintage._is_module_manifest_path("scripts/module.yml") is False


def test_declaration_path_classification_is_exact() -> None:
    """The declaration predicate covers the index and its flat release files only."""
    assert vintage._is_declaration_path(DECLARATION) is True
    assert vintage._is_declaration_path(DECLARATION_RELEASE) is True
    assert vintage.DECLARATION_RELEASES_PATH.endswith("data/contract_steps")
    assert "DECLARATION_RELEASES_PATH" in vintage.__all__
    assert vintage._is_declaration_path(DECLARATION_RELEASE.replace(".yml", ".yaml")) is False
    nested = DECLARATION_RELEASE.replace("0.90.0.yml", "nested/x.yml")
    assert vintage._is_declaration_path(nested) is False
    assert vintage._is_declaration_path("scripts/project_contract.yml") is False
    assert vintage._any_declaration_path((DECLARATION_RELEASE,)) is True
    assert vintage._any_declaration_path(("README.md",)) is False


def test_report_output_is_byte_identical(capsys: pytest.CaptureFixture[str]) -> None:
    """The failure report pins the current diagnostic exactly."""
    violation = vintage.Violation(
        "a" * 40,
        "subject line",
        ("quickscale_core/src/quickscale_core/generator/templates/x.j2",),
        reason="no new adoption step id",
    )
    vintage._report((violation,))
    assert capsys.readouterr().err == (
        "ERROR: [PROJECT_CONTRACT_VINTAGE] generated-project contract changes "
        "without a new adoption step id:\n"
        "  aaaaaaaaaaaa subject line (no new adoption step id)\n"
        "    quickscale_core/src/quickscale_core/generator/templates/x.j2\n"
        "\n"
        "Declare the change in the matching contract_steps/<release>.yml "
        "release file for a split declaration, or in "
        f"{vintage.DECLARATION_PATH} for a legacy inline declaration, "
        "under a new adoption step id "
        "in the same change, give the changed module step a new id, or "
        "bind a shipped-module runtime change to its embedded module evidence "
        "(see an existing manual step with a content-check target under "
        "modules/<module>/ for an example).\n"
    )


# ---------------------------------------------------------------------------
# Structured-evidence gate shapes, marker identity and manifest boundary
# ---------------------------------------------------------------------------

_PACKAGE_CALL_CHECK = (
    "    content_check:\n"
    '      path: "<package>/settings/base.py"\n'
    "      package_call: quickscale_core.runtime.settings.JsonFormatter\n"
)
_MANAGED_REGION_CHECK = (
    "    content_check:\n"
    '      path: "docker-compose.yml"\n'
    "      managed_region: module environment\n"
    "      managed_region_contains: |\n"
    "        FOO=bar\n"
)
_SEALED_CHECK = (
    "    content_check:\n"
    "      requires_modules: [forms]\n"
    '      path: "modules/forms/src/quickscale_modules_forms/views.py"\n'
)
_SEALED_TARGETS_CHECK = (
    "    content_check:\n"
    "      requires_modules: [forms]\n"
    "      targets:\n"
    '        - path: "modules/forms/src/quickscale_modules_forms/views.py"\n'
)


def test_new_manual_step_with_a_package_call_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A verified package-call target is a well-shaped manual check."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a package-call manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_PACKAGE_CALL_CHECK,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_managed_region_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A managed-region pair target is a well-shaped manual check."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a managed-region manual step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_MANAGED_REGION_CHECK,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_a_sealed_module_check_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A modaless sealed-module target counts as the check's one mode."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a sealed-module manual step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_SEALED_CHECK,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_new_manual_step_with_sealed_module_targets_passes(
    classed_repository: tuple[Path, str],
) -> None:
    """A sealed target inside a targets list reads the check-level scope."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a sealed-module targets manual step",
        {
            _MODULE_RUNTIME: "def view():\n    return None\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=_SEALED_TARGETS_CHECK,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("check", "diagnostic"),
    [
        (
            "    content_check:\n"
            '      path: "<package>/settings/base.py"\n'
            '      contains: "REST_FRAMEWORK"\n'
            "      package_call: quickscale_core.runtime.settings.JsonFormatter\n",
            "exactly one of contains/contains_any/sha256",
        ),
        (
            "    content_check:\n"
            '      path: "docker-compose.yml"\n'
            "      managed_region: module environment\n",
            "managed_region",
        ),
        (
            "    content_check:\n"
            '      path: "docker-compose.yml"\n'
            "      managed_region: module environment\n"
            "      managed_region_contains: |\n"
            "        # just a comment\n",
            "comment",
        ),
        (
            "    content_check:\n"
            '      path: "<package>/settings/base.py"\n'
            "      package_call: JsonFormatter\n",
            "package_call",
        ),
        (
            "    content_check:\n"
            "      requires_modules: [analytics]\n"
            '      path: "modules/forms/src/quickscale_modules_forms/views.py"\n',
            "sealed-module",
        ),
        (
            "    content_check:\n"
            "      requires_modules: [forms]\n"
            '      path: "modules/forms/src/quickscale_modules_forms/views.py"\n'
            "      optional: true\n",
            "sealed-module",
        ),
    ],
)
def test_new_manual_step_with_a_malformed_structured_check_fails(
    classed_repository: tuple[Path, str],
    check: str,
    diagnostic: str,
) -> None:
    """New modes keep the one-mode and value-shape rules at the gate."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a malformed structured-evidence check",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _CLASSIFIED_DECLARATION
            + "steps:\n"
            + _classed_step(
                step_id="example-new-manual",
                step_class="manual",
                content_check=check,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-new-manual" in result.stderr
    assert diagnostic in result.stderr


@pytest.mark.parametrize(
    ("existing_check", "diagnostic"),
    [
        (
            "    content_check:\n"
            '      path: "<package>/settings/base.py"\n'
            '      contains: "REST_FRAMEWORK"\n'
            "      package_call: quickscale_core.runtime.settings.JsonFormatter\n",
            "exactly one of contains/contains_any/sha256",
        ),
        (
            "    content_check:\n"
            '      path: "docker-compose.yml"\n'
            "      managed_region: module environment\n",
            "managed_region",
        ),
    ],
)
def test_existing_structured_malformed_check_fails_the_range_gate(
    classed_repository: tuple[Path, str],
    existing_check: str,
    diagnostic: str,
) -> None:
    """The universal shape rule covers the new modes under existing ids."""
    repo, _base = classed_repository
    base = _commit(
        repo,
        "declare the existing step",
        {DECLARATION: _existing_step_declaration(existing_check)},
    )
    _commit(
        repo,
        "change settings and declare a new step",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _existing_plus_new_declaration(existing_check),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert diagnostic in result.stderr


def _marked_identity_step() -> str:
    """Return the identity step carrying the structured-evidence marker."""
    return _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    structured_evidence: true\n    title: Adopt the existing change\n",
    )


def _marked_identity_declaration(step: str) -> str:
    """Return an identity declaration carrying the structured-evidence introduction."""
    return "step_identity_since: '0.90.0'\nstructured_evidence_since: '0.91.0'\nsteps:\n" + step


def test_marker_addition_with_prose_only_fails_identity(
    identity_repository: tuple[Path, str],
) -> None:
    """Adding the marker under an existing id is a semantic change."""
    repo, base = identity_repository
    step = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n"
        "    structured_evidence: true\n"
        "    title: Adopt the existing change clearly\n",
    )
    _commit(repo, "mark the adopted step", {DECLARATION: _marked_identity_declaration(step)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "structured-evidence marker" in result.stderr


def test_marker_removal_with_prose_only_fails_identity(
    identity_repository: tuple[Path, str],
) -> None:
    """Removing the marker under an existing id is a semantic change."""
    repo, _base = identity_repository
    marked_base = _commit(
        repo, "mark the step", {DECLARATION: _marked_identity_declaration(_marked_identity_step())}
    )
    step = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the existing change clearly\n",
    )
    _commit(repo, "unmark the adopted step", {DECLARATION: _identity_declaration(step)})

    result = _run(repo, "--base-ref", marked_base)

    assert result.returncode == 1
    assert "example-existing" in result.stderr
    assert "structured-evidence marker" in result.stderr


def test_title_edit_on_a_marked_step_with_prose_only_passes(
    identity_repository: tuple[Path, str],
) -> None:
    """A prose edit that keeps the marker keeps the adopted id."""
    repo, _base = identity_repository
    marked_base = _commit(
        repo, "mark the step", {DECLARATION: _marked_identity_declaration(_marked_identity_step())}
    )
    step = _marked_identity_step().replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n    title: Adopt the existing change clearly\n",
    )
    _commit(repo, "clarify the marked step", {DECLARATION: _marked_identity_declaration(step)})

    result = _run(repo, "--base-ref", marked_base)

    assert result.returncode == 0, result.stderr


def test_false_marker_matches_the_absent_reading(
    identity_repository: tuple[Path, str],
) -> None:
    """An explicit false marker reads exactly like the historical absent one."""
    repo, base = identity_repository
    step = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n"
        "    structured_evidence: false\n"
        "    title: Adopt the existing change clearly\n",
    )
    _commit(repo, "clarify with a false marker", {DECLARATION: _identity_declaration(step)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_non_boolean_marker_fails_closed(identity_repository: tuple[Path, str]) -> None:
    """A truthy string cannot claim the structured-evidence marker."""
    repo, base = identity_repository
    step = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    structured_evidence: 'yes'\n    title: Adopt the existing change\n",
    )
    _commit(repo, "misdeclare the marker", {DECLARATION: _identity_declaration(step)})

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "structured_evidence must be a boolean" in result.stderr
    assert "Traceback" not in result.stderr


def _marked_classed_step(step_id: str) -> str:
    """Return one classed manual step carrying the structured-evidence marker."""
    return _classed_step(
        step_id=step_id, step_class="manual", content_check=_check_block()
    ).replace(
        "    title: Adopt the classified change\n",
        "    structured_evidence: true\n    title: Adopt the classified change\n",
    )


def _boundary_declaration(*, boundary: str, steps: str) -> str:
    """Return one inline declaration carrying the structured-evidence boundary."""
    return (
        "runtime_watch_since: '0.90.0'\n"
        "step_classes_since: '0.90.0'\n"
        "runtime_adoption_since: '0.90.0'\n" + boundary + "steps:\n" + steps
    )


def test_structured_boundary_accepts_marked_and_grandfathered_steps(
    classed_repository: tuple[Path, str],
) -> None:
    """A marked new step and a grandfathered unmarked step both read."""
    repo, base = classed_repository
    steps = _classed_step(
        step_id="example-existing", step_class="manual", content_check=_check_block()
    ) + _marked_classed_step("example-new-manual")
    _commit(
        repo,
        "declare the structured-evidence boundary",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _boundary_declaration(
                boundary=(
                    "structured_evidence_since: '0.91.0'\n"
                    "structured_evidence_grandfathered_ids: [example-existing]\n"
                ),
                steps=steps,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_structured_boundary_without_a_set_grandfathers_nothing(
    classed_repository: tuple[Path, str],
) -> None:
    """An introduction with no declared set admits only marked steps."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare the introduction without a set",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _boundary_declaration(
                boundary="structured_evidence_since: '0.91.0'\n",
                steps=_marked_classed_step("example-new-manual"),
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("boundary", "steps", "diagnostic"),
    [
        (
            "structured_evidence_grandfathered_ids: [example-existing]\n",
            _classed_step(
                step_id="example-existing", step_class="manual", content_check=_check_block()
            ),
            "requires 'structured_evidence_since'",
        ),
        (
            "structured_evidence_since: '0.91.0'\n"
            "structured_evidence_grandfathered_ids: [missing-step]\n",
            _marked_classed_step("example-new-manual"),
            "names unknown step 'missing-step'",
        ),
        (
            "structured_evidence_since: '0.91.0'\n"
            "structured_evidence_grandfathered_ids: [example-new-manual]\n",
            _marked_classed_step("example-new-manual"),
            "names marked step 'example-new-manual'",
        ),
        (
            "structured_evidence_since: '0.91.0'\n"
            "structured_evidence_grandfathered_ids: [example-existing, example-existing]\n",
            _classed_step(
                step_id="example-existing", step_class="manual", content_check=_check_block()
            ),
            "repeats 'example-existing'",
        ),
        (
            "structured_evidence_since: 'not-a-version'\n",
            _marked_classed_step("example-new-manual"),
            "structured_evidence_since",
        ),
        (
            "",
            _marked_classed_step("example-new-manual"),
            "declares no 'structured_evidence_since'",
        ),
        (
            "structured_evidence_since: '0.91.0'\n"
            "structured_evidence_grandfathered_ids: [example-existing]\n",
            _classed_step(
                step_id="example-existing", step_class="manual", content_check=_check_block()
            )
            + _classed_step(
                step_id="example-new-manual", step_class="manual", content_check=_check_block()
            ),
            "neither marked 'structured_evidence' nor in 'structured_evidence_grandfathered_ids'",
        ),
    ],
)
def test_malformed_structured_boundary_fails_closed(
    classed_repository: tuple[Path, str],
    boundary: str,
    steps: str,
    diagnostic: str,
) -> None:
    """A malformed boundary refuses at manifest parsing, never a guess."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a malformed structured-evidence boundary",
        {DECLARATION: _boundary_declaration(boundary=boundary, steps=steps)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert diagnostic in result.stderr
    assert "Traceback" not in result.stderr


def test_boundary_accepts_a_hyphenated_introduction_release(
    classed_repository: tuple[Path, str],
) -> None:
    """The gate accepts the loader's hyphenated introduction-release spelling."""
    repo, base = classed_repository
    steps = _classed_step(
        step_id="example-existing", step_class="manual", content_check=_check_block()
    ) + _marked_classed_step("example-new-manual")
    _commit(
        repo,
        "declare a hyphenated structured-evidence boundary",
        {
            SETTINGS_TEMPLATE: "settings v2\n",
            DECLARATION: _boundary_declaration(
                boundary=(
                    "structured_evidence_since: '0.91.0-rc1'\n"
                    "structured_evidence_grandfathered_ids: [example-existing]\n"
                ),
                steps=steps,
            ),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_boundary_rejects_a_non_decimal_introduction_release(
    classed_repository: tuple[Path, str],
) -> None:
    """A non-decimal version segment fails closed, never a traceback."""
    repo, base = classed_repository
    _commit(
        repo,
        "declare a malformed structured-evidence boundary",
        {
            DECLARATION: _boundary_declaration(
                boundary="structured_evidence_since: '²'\n",
                steps=_marked_classed_step("example-new-manual"),
            )
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "structured_evidence_since" in result.stderr
    assert "Traceback" not in result.stderr


def test_package_call_vocabulary_matches_the_packaged_loader() -> None:
    """The gate's deliberate copy stays pinned to the loader's vocabulary."""
    import _vintage_check_modes as check_modes

    from quickscale_core.manifest._package_call import (
        PACKAGE_CALL_MODULES,
        PACKAGE_CALL_TEMPLATE_LIBRARY,
    )

    assert check_modes._PACKAGE_CALL_MODULES == PACKAGE_CALL_MODULES
    assert check_modes._PACKAGE_CALL_TEMPLATE_LIBRARY == PACKAGE_CALL_TEMPLATE_LIBRARY


def _split_boundary_repository(tmp_path: Path) -> tuple[Path, str]:
    """Build a split repo declaring the structured-evidence introduction."""
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Test User")
    _git(repo, "config", "user.email", "test@example.invalid")
    index = (
        "step_identity_since: '0.90.0'\n"
        "structured_evidence_since: '0.91.0'\n"
        "structured_evidence_grandfathered_ids: [example-existing]\n"
    )
    base = _commit(
        repo,
        "initial",
        {
            "README.md": "initial\n",
            DECLARATION: index,
            DECLARATION_RELEASE: "steps:\n" + _split_step(_IDENTITY_STEP),
        },
    )
    return repo, base


def _marked_new_split_step() -> str:
    """Return the new identity step carrying the structured-evidence marker."""
    return _IDENTITY_NEW_STEP.replace(
        "    title: Adopt the new change\n",
        "    structured_evidence: true\n    title: Adopt the new change\n",
    )


def test_split_marked_step_passes_the_range_gate(tmp_path: Path) -> None:
    """A marked release-file step reads against the index boundary, not its file."""
    repo, base = _split_boundary_repository(tmp_path)
    _commit(
        repo,
        "declare a marked split step",
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_marked_new_split_step(), order=1)
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 0, result.stderr


def test_split_unmarked_step_outside_the_set_fails_the_range_gate(tmp_path: Path) -> None:
    """A split step neither marked nor grandfathered refuses in range mode."""
    repo, base = _split_boundary_repository(tmp_path)
    _commit(
        repo,
        "declare an unmarked split step",
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_IDENTITY_NEW_STEP, order=1)
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "neither marked 'structured_evidence'" in result.stderr
    assert "Traceback" not in result.stderr


def test_split_marked_step_passes_staged(tmp_path: Path) -> None:
    """The staged split path accepts a marked release-file step."""
    repo, _base = _split_boundary_repository(tmp_path)
    _stage(
        repo,
        {
            DECLARATION_RELEASE: "steps:\n"
            + _split_step(_IDENTITY_STEP)
            + "\n"
            + _split_step(_marked_new_split_step(), order=1)
        },
    )

    result = _run(repo, "--staged")

    assert result.returncode == 0, result.stderr


def test_split_marker_addition_fails_closed(tmp_path: Path) -> None:
    """Marking a grandfathered split step refuses at the assembled boundary."""
    repo, base = _split_boundary_repository(tmp_path)
    marked_step = _IDENTITY_STEP.replace(
        "    title: Adopt the existing change\n",
        "    prose_only: true\n"
        "    structured_evidence: true\n"
        "    title: Adopt the existing change clearly\n",
    )
    _commit(
        repo,
        "mark the grandfathered split step",
        {DECLARATION_RELEASE: "steps:\n" + _split_step(marked_step)},
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "names marked step 'example-existing'" in result.stderr
    assert "Traceback" not in result.stderr


def test_split_boundary_without_since_fails_closed(tmp_path: Path) -> None:
    """A split grandfathered set without an introduction release refuses."""
    repo, base = _split_boundary_repository(tmp_path)
    _commit(
        repo,
        "drop the introduction release",
        {
            DECLARATION: (
                "step_identity_since: '0.90.0'\n"
                "structured_evidence_grandfathered_ids: [example-existing]\n"
            ),
            DECLARATION_RELEASE: "steps:\n" + _split_step(_marked_identity_step()),
        },
    )

    result = _run(repo, "--base-ref", base)

    assert result.returncode == 2
    assert "requires 'structured_evidence_since'" in result.stderr
    assert "Traceback" not in result.stderr
