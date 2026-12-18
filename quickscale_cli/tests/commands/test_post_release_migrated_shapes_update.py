"""Sealed update delivery on both migrated-vintage project shapes.

Each fixture reproduces one promoted site's module set on a 0.90.0
baseline: modules embedded by real subtree adds from a local bare remote,
the project pinned below the candidate release, and user-owned files
carrying the kind of site edits a sealed update must leave alone.  The
candidate side of the bare remote carries one branch tip and one annotated
seal tag per module at the installed core version, with an observable
content change in every module tree.

The update runs its real seal preflight, content-drift guard,
required-module preflight, journal, subtree-pull, finalize, and state-write
paths.  Only the transport remote is redirected to the local bare, restoring
the real seal and required-module checks the suite autouse fixture stubs.
The dependency sync, managed-wiring regeneration, and lockfile refresh are
stubbed because the synthetic module trees carry minimal manifests with no
declared required modules and no index access, so the restored preflight
runs but verifies no real site dependency declarations; those seams are
covered by their own suites.  User-owned sentinels, the recorded module
versions and commit SHAs, and the single set commit are asserted exactly.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from click.testing import CliRunner

from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.manifest import (
    load_project_contract_vintage,
    parse_version_tuple,
)
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.schema.state_schema import StateManager
from quickscale_core.utils.git_subtree import run_git_subtree_add
from quickscale_core.utils import git_tags as _git_tags
from quickscale_cli.commands import _module_update
from quickscale_cli.commands import _module_update_seal as _seal_module
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands._module_update_journal import _update_journal_path
from quickscale_cli.commands._module_update_io import (
    _regenerate_and_record_managed_wiring,
)

# Captured at import time, before the suite-wide autouse fixture stubs seal
# resolution with a placeholder SHA and the required-module check with a
# no-op.  This probe restores both real checks so the local bare's tags and
# module set are actually verified.
_REAL_PREFLIGHT = _seal_module._preflight_update_seals
_REAL_REMOTE_TREES = _seal_module._remote_trees
_REAL_RESOLVE_REMOTE_TAG = _git_tags.resolve_remote_tag
_REAL_MISSING_REQUIRED = _module_update._missing_required_module_error

_PREFIX = "modules"
_BASELINE_VERSION = "0.90.0"
_BASELINE_CONTENT = "# migrated-vintage content\n"
_CANDIDATE_CONTENT = "# updated content\n"

_LISTINGS_SHAPE = (
    "auth",
    "listings",
    "forms",
    "analytics",
    "notifications",
    "orgs",
    "storage",
)
_BLOG_SHAPE = (
    "auth",
    "forms",
    "blog",
    "analytics",
    "notifications",
    "orgs",
    "storage",
)


def _git(project: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _adopted_baseline_steps(
    *,
    baseline_version: str = _BASELINE_VERSION,
    modules: tuple[str, ...] = (),
) -> list[str]:
    """Step IDs and installed module vintages a migrated baseline has adopted."""
    declaration = load_project_contract_vintage()
    cap = parse_version_tuple(baseline_version)
    adopted = [
        step.id
        for step in declaration.steps
        if parse_version_tuple(step.minimum) <= cap
    ]
    installed = set(modules)
    for vintage in declaration.module_vintages:
        if (
            vintage.module in installed
            and vintage.id
            and parse_version_tuple(vintage.minimum) <= cap
            and vintage.id not in adopted
        ):
            adopted.append(vintage.id)
    return adopted


def _write_split_remote(
    tmp_path: Path,
    modules: tuple[str, ...],
    *,
    baseline_version: str = _BASELINE_VERSION,
) -> tuple[Path, dict[str, str], dict[str, str]]:
    """Create a bare remote with a baseline and a sealed candidate per module."""
    remote = tmp_path / "remote.git"
    subprocess.run(
        ["git", "init", "-q", "--bare", str(remote)], check=True, capture_output=True
    )
    initials: dict[str, str] = {}
    targets: dict[str, str] = {}
    for name in modules:
        work = tmp_path / f"work-{name}"
        work.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=work, check=True, capture_output=True)
        _git(work, "config", "user.name", "Test User")
        _git(work, "config", "user.email", "test@example.invalid")
        _git(work, "checkout", "-b", f"splits/{name}-module")
        (work / "module.yml").write_text(
            f'name: {name}\nversion: "{baseline_version}"\n'
        )
        (work / "pulled.py").write_text(_BASELINE_CONTENT)
        migrations_dir = work / "src" / f"quickscale_modules_{name}" / "migrations"
        migrations_dir.mkdir(parents=True)
        (migrations_dir / "__init__.py").write_text("")
        (migrations_dir / "0001_initial.py").write_text(
            f"# applied migration content for {name}\n"
        )
        (work / "pyproject.toml").write_text(
            f'[project]\nname = "quickscale-module-{name}"\n'
            f'version = "{baseline_version}"\nrequires-python = ">=3.14,<3.15"\n\n'
            '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            'quickscale-core = {path = "../../quickscale_core"}\n'
        )
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "baseline module content")
        initials[name] = _git(work, "rev-parse", "HEAD")
        _git(work, "push", "-q", str(remote), f"splits/{name}-module")
        (work / "module.yml").write_text(f'name: {name}\nversion: "{CORE_VERSION}"\n')
        (work / "pulled.py").write_text(_CANDIDATE_CONTENT)
        _git(work, "add", "-A")
        _git(work, "commit", "-qm", "candidate module content")
        targets[name] = _git(work, "rev-parse", "HEAD")
        seal_tag = f"splits/{name}-module/{CORE_VERSION}"
        _git(work, "tag", "-a", seal_tag, "-m", f"seal {name} {CORE_VERSION}")
        _git(
            work,
            "push",
            "-q",
            str(remote),
            f"splits/{name}-module",
            f"refs/tags/{seal_tag}",
        )
    return remote, initials, targets


def _sentinels(package: str, shape: str) -> dict[str, str]:
    """User-owned files a sealed update must never rewrite, per shape."""
    base_settings = (
        '"""Project-owned settings (user code)."""\n\n'
        "# Hand-kept by the site operator.\n"
    )
    dockerfile = "FROM python:3.14\n# Project-owned image.\n"
    if shape == "listings":
        dockerfile += "COPY frontend/public/images/ ./static/frontend/images/\n"
    else:
        base_settings += 'POSTHOG_CSP_ORIGINS = ("https://eu-assets.i.posthog.com",)\n'
    return {
        f"{package}/views.py": (
            '"""Project-owned views (user code)."""\n\nSITE_MARKER = True\n'
        ),
        f"{package}/settings/base.py": base_settings,
        "templates/base.html": "<!-- project-owned shell -->\n",
        "Dockerfile": dockerfile,
    }


def _write_migrated_fixture(
    tmp_path: Path,
    *,
    shape: str,
    package: str,
    modules: tuple[str, ...],
    remote: Path,
    initials: dict[str, str],
    legacy_analytics: bool = False,
    baseline_version: str = _BASELINE_VERSION,
) -> tuple[Path, dict[str, bytes]]:
    """Create one migrated-baseline project with real subtree module history."""
    project = tmp_path / shape
    project.mkdir()
    (project / package / "settings").mkdir(parents=True)
    (project / package / "__init__.py").write_text("")
    (project / package / "settings" / "__init__.py").write_text("")
    (project / package / "settings" / "modules.py").write_text("# managed\n")
    (project / package / "urls_modules.py").write_text("# managed urls\n")
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
        f'quickscale-core = ">={baseline_version},<0.91.0"\n'
    )
    (project / ".gitignore").write_text(".quickscale/*.lock\n")
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                f"  slug: {package}",
                f"  package: {package}",
                "  theme: showcase_react",
                "modules:",
                *(
                    (
                        f"  {name}:\n    posthog_host: https://eu.i.posthog.com"
                        if name == "analytics"
                        else f"  {name}: {{}}"
                    )
                    for name in modules
                ),
                "docker:",
                "  start: false",
                "",
            ]
        )
    )
    sentinels = _sentinels(package, shape)
    for relative, content in sentinels.items():
        target = project / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": package,
                    "package": package,
                    "theme": "showcase_react",
                    "project_contract": baseline_version,
                    "adopted_contract_steps": _adopted_baseline_steps(
                        baseline_version=baseline_version, modules=modules
                    ),
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "name": name,
                        "version": baseline_version,
                        "commit_sha": "c" * 40,
                        "embedded_at": "2025-01-01T00:00:00",
                        "prefix": f"{_PREFIX}/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_at": "2025-01-01",
                        "options": (
                            {
                                "posthog_host": "https://us.i.posthog.com",
                                "posthog_host_env_var": "POSTHOG_HOST",
                            }
                            if legacy_analytics
                            else {"posthog_host": "https://eu.i.posthog.com"}
                        )
                        if name == "analytics"
                        else {},
                    }
                    for name in modules
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    for command in (
        ["init", "-q"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.invalid"],
        ["add", "-A"],
        ["commit", "-qm", "migrated baseline"],
    ):
        _git(project, *command)
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in modules:
        run_git_subtree_add(
            prefix=f"{_PREFIX}/{name}",
            remote=str(remote),
            branch=initials[name],
            squash=True,
            path=project,
        )
        state_document["modules"][name]["commit_sha"] = initials[name]
    state_path.write_text(yaml.safe_dump(state_document, sort_keys=False))
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "embedded module baseline")
    snapshot = {relative: (project / relative).read_bytes() for relative in sentinels}
    return project, snapshot


@pytest.mark.parametrize(
    "shape,package,modules,legacy_analytics",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE, False),
        ("blog", "expertoapp", _BLOG_SHAPE, False),
        ("blog", "expertoapp", _BLOG_SHAPE, True),
    ],
    ids=["listings-shape", "blog-shape", "blog-shape-legacy-analytics"],
)
def test_sealed_update_delivers_candidate_to_each_migrated_shape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
    legacy_analytics: bool,
) -> None:
    """Both shapes take the sealed candidate with user-owned files intact.

    The legacy-analytics case starts from the pre-cutover applied state
    (US-default host plus the retired env-var option) against an EU
    desired host, so the sealed update itself must reconcile the
    required-host cutover.
    """
    remote, initials, targets = _write_split_remote(tmp_path, modules)
    project, sentinels_before = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=modules,
        remote=remote,
        initials=initials,
        legacy_analytics=legacy_analytics,
    )

    save_calls: list[object] = []
    real_save = ProjectStateManager.save_state

    def _save_spy(self, state, **kwargs):  # noqa: ANN001 - mirrors save_state
        save_calls.append(state)
        real_save(self, state, **kwargs)

    monkeypatch.chdir(project)
    monkeypatch.setattr(_seal_module, "_preflight_update_seals", _REAL_PREFLIGHT)
    monkeypatch.setattr(_seal_module, "_remote_trees", _REAL_REMOTE_TREES)
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        _REAL_RESOLVE_REMOTE_TAG,
    )
    monkeypatch.setattr(
        _module_update,
        "_missing_required_module_error",
        _REAL_MISSING_REQUIRED,
    )
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io."
            "_regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch("click.confirm", return_value=True),
        patch.object(ProjectStateManager, "save_state", _save_spy),
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--yes", "--acknowledge-contract-vintage"],
        )

    assert result.exit_code == 0, result.output
    assert len(save_calls) == 1

    for name in modules:
        assert (project / _PREFIX / name / "pulled.py").read_text() == (
            _CANDIDATE_CONTENT
        ), name
        assert (project / _PREFIX / name / "module.yml").read_text() == (
            f'name: {name}\nversion: "{CORE_VERSION}"\n'
        ), name
        migration = (
            project
            / _PREFIX
            / name
            / "src"
            / f"quickscale_modules_{name}"
            / "migrations"
            / "0001_initial.py"
        )
        assert migration.read_text() == (f"# applied migration content for {name}\n"), (
            name
        )

    state = StateManager(project).load()
    assert state is not None
    for name in modules:
        assert state.modules[name].version == CORE_VERSION, name
        assert state.modules[name].commit_sha == targets[name], name
        assert state.modules[name].branch == f"splits/{name}-module", name
    if legacy_analytics:
        assert state.modules["analytics"].options == {
            "posthog_host": "https://eu.i.posthog.com"
        }

    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative

    assert _update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""
    messages = _git(project, "log", "--pretty=%s").splitlines()
    assert messages.count("chore(modules): update installed modules") == 1


@pytest.mark.parametrize(
    "shape,package,modules",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE),
        ("blog", "expertoapp", _BLOG_SHAPE),
    ],
    ids=["listings-shape", "blog-shape"],
)
def test_candidate_manifest_regenerates_guard_wiring_on_each_migrated_shape(
    tmp_path: Path,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """Post-pull regeneration from the embedded candidate manifests installs the guard.

    The sealed-update fixture above stubs the wiring seam because its
    synthetic trees carry minimal manifests.  Here each migrated shape's
    embedded trees instead carry the candidate manifests (and the orgs
    candidate middleware module), and the real post-pull regeneration
    seam rebuilds the managed wiring from those embedded manifests —
    the same seam a sealed update runs after pulling the candidate
    trees.  The guard must land ahead of tenant middleware and every
    user-owned sentinel file must survive byte-identical.
    """
    remote, initials, _targets = _write_split_remote(tmp_path, modules)
    project, sentinels_before = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=modules,
        remote=remote,
        initials=initials,
    )

    repo_root = Path(__file__).resolve().parents[3]
    for name in modules:
        candidate_manifest = (
            repo_root / "quickscale_modules" / name / "module.yml"
        ).read_text()
        (project / _PREFIX / name / "module.yml").write_text(candidate_manifest)
    embedded_middleware = (
        project / _PREFIX / "orgs" / "src" / "quickscale_modules_orgs" / "middleware.py"
    )
    embedded_middleware.parent.mkdir(parents=True, exist_ok=True)
    embedded_middleware.write_text(
        (
            repo_root
            / "quickscale_modules"
            / "orgs"
            / "src"
            / "quickscale_modules_orgs"
            / "middleware.py"
        ).read_text()
    )

    state = StateManager(project).load()
    assert state is not None
    success, message = _regenerate_and_record_managed_wiring(project, package, state)
    assert success, message

    modules_py = (project / package / "settings" / "modules.py").read_text()
    guard = "quickscale_modules_orgs.middleware.RestoreMaintenanceMiddleware"
    tenant = "quickscale_modules_orgs.middleware.TenantMiddleware"
    assert guard in modules_py
    assert tenant in modules_py
    assert modules_py.index(guard) < modules_py.index(tenant)

    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative
