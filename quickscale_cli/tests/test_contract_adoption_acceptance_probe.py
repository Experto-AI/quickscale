"""Acceptance probe for package-only contract adoption.

The architecture finding ``generated-contract-adoption-unverified`` says the
per-step mechanism is verified but no end-to-end probe proves a runtime-only
change reaches an existing project.  This module runs that probe against the
shipped package step at the direct-upgrade floor
(``quality-refactor-core-runtime``), in two fixtures:

* a baseline fixture (recorded ``project_contract`` 0.90.0) updates with
  no ``--confirm-contract-adoption`` flag and records the step from its
  effective lockstep pin state; separately, as a runtime
  regression control, the project's managed URLconf serves ``/social/``
  and ``/social/embeds/`` through a request-only view, because the
  patterns come from the installed package and no project file changed
  (this asserts the installed runtime's routing, not the recorded step's
  own behavior);
* a pre-floor fixture (recorded 0.90.0's predecessor, 0.89.0) is refused
  before any pull with the intermediate-path instruction; the documented
  intermediate route then runs for real over synthetic split remotes:
  the canonical split branches have advanced past the sealed 0.90.0
  tags, so the historical seal refuses there, and updating through a
  mirror whose branches are reset to the sealed tags pulls the baseline
  modules and records the baseline ledger through the shipped update
  path (release identity substituted from the tagged tree, transport
  real). The shipped plain candidate preflight then accepts that ledger
  (refusing only the candidate package gap until the candidate pin and
  witnesses satisfy it) — this fixture ends at preflight, not at a
  completed candidate update;
* the retired 0.89.0 capturing pattern is the control: it passes the matched
  segment as a positional argument, so the same request-only view raises
  ``TypeError``;
* a manual step whose target file is unchanged still blocks a plain update
  and stays unrecorded, so the probe also pins the alternative branch the
  finding accepts;
* a synthetic sealed embed on a real bare remote (annotated split tag,
  committed project tree, ``ModuleState`` receipt) records through the
  CLI recording routes only while intact at or above the step minimum;
  edited, stale, older-sealed and unsealed variants stay pending under
  the same provider the routes supply.

In the baseline and control fixtures the module pull, lock refresh, and
managed-wiring regeneration are stubbed: those are about the adoption
record and the runtime seam, not git subtree transport.  The pre-floor
fixture's intermediate route instead pulls for real over synthetic split
remotes through a project git URL rewrite (dependency sync, managed-
wiring regeneration, and lockfile refresh remain stubbed seams).  The
contract preflight, seal verification, adoption recording, state write,
and project URLconf import are the real shipped paths throughout.
"""

from __future__ import annotations

import importlib
import subprocess
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import patch

import click
import pytest
import yaml
from click.testing import CliRunner
from django.conf import settings as django_settings
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory
from django.urls import clear_url_caches, re_path, resolve, set_urlconf

from quickscale_cli.commands import _module_update, _module_update_guard
from quickscale_cli.commands import _module_update_seal as _seal_module
from quickscale_cli.commands._context import _context_needs_adoption_refresh
from quickscale_cli.commands._contract_vintage_tokens import project_step_version_key
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands.contract_vintage import (
    check_contract_vintage,
    enforce_adoption_content,
    enforce_contract_vintage,
    pending_automatic_step_ids,
    record_automatic_contract_adoption,
    record_contract_adoption,
    recorded_step_content_failures,
)
from quickscale_core.contracts.adoption_verification import (
    derive_contract_version,
    effective_contract_version,
    pending_contract_steps,
    recordable_manual_step_ids,
    step_applies_to_installed_modules,
)
from quickscale_core.project_state_manager import ProjectStateManager
from quickscale_core.project_state_hashes import record_managed_file_hashes
from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.manifest import (
    ContractContentCheck,
    ContractVintage,
    ContentCheckTarget,
    ModuleManifest,
    ProjectContractStep,
    load_project_contract_vintage,
)
from quickscale_core.manifest.loader_sections import _parse_project_contract_vintage
from quickscale_core.utils import git_tags as _git_tags
from quickscale_core.utils.git_subtree import run_git_subtree_add

from test_contract_vintage_enforcement import (
    _prove_fixture_seals,
    _write_declared_content_checks,
    _write_effective_pin_state,
)
from test_contract_vintage_recorder_retries import (
    _full_absent_floor_setup,
    _partial_absent_floor_setup,
)
from quickscale_core.schema.state_schema import (
    ModuleState,
    ProjectState,
    QuickScaleState,
    StateManager,
)

# Captured at import time, before suite fixtures stub the seal seams; the
# pre-floor route below restores the real checks (as the sealed-update
# probe in commands/ does) so its synthetic remotes are actually verified.
_REAL_PREFLIGHT = _seal_module._preflight_update_seals
_REAL_REMOTE_TREES = _seal_module._remote_trees
_REAL_RESOLVE_REMOTE_TAG = _git_tags.resolve_remote_tag
_REAL_MISSING_REQUIRED = _module_update._missing_required_module_error
_REAL_DRIFT = _module_update_guard._collect_module_content_drift

_MODULES = ("backups", "notifications")
_PREFIX = "modules"
_PACKAGE = "probeapp"
_PACKAGE_STEP = "quality-refactor-core-runtime"
_MANUAL_STEP = "deploy-serving-preflight-launcher"
_MODULE_VINTAGES = ("sa282-backups-pg18-tooling",)
_PRE_FIX_PRODUCTION_SETTINGS = '''\
"""Probe project production settings (pre-0.90 email block)."""

DEFAULT_FROM_EMAIL = "noreply@probeapp.com"
SERVER_EMAIL = "server@probeapp.com"
ADMINS = [("Admin", "admin@probeapp.com")]
'''

_SHELL_PATHS = (
    "/social/",
    "/social/embeds/",
)


def _request_only_view(request: HttpRequest) -> HttpResponse:
    """The project-owned view shape the shell routes must accept."""
    return HttpResponse("request-only shell")


_MANAGED_URLCONF = """\
\"\"\"QuickScale managed module URL wiring.

DO NOT EDIT MANUALLY. This file is regenerated by QuickScale.
\"\"\"

from django.urls import URLPattern, URLResolver
from quickscale_core.runtime.urls import compose_managed_urlpatterns

ManagedURLPattern = URLPattern | URLResolver

PRE_HOME_MODULE_URLPATTERNS: list[ManagedURLPattern] = []

POST_HOME_MODULE_URLPATTERNS: list[ManagedURLPattern] = []

MODULE_URLPATTERNS: list[ManagedURLPattern] = (
    PRE_HOME_MODULE_URLPATTERNS + POST_HOME_MODULE_URLPATTERNS
)

urlpatterns: list[ManagedURLPattern] = compose_managed_urlpatterns(
    pre_home=PRE_HOME_MODULE_URLPATTERNS,
    post_home=POST_HOME_MODULE_URLPATTERNS,
)
"""

_USER_VIEWS = '''\
"""Project-owned shell views (user code)."""

from django.http import HttpRequest, HttpResponse


def react_shell_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("request-only shell")


def orgs_react_shell_view(request: HttpRequest) -> HttpResponse:
    return HttpResponse("request-only orgs shell")
'''


@pytest.fixture(autouse=True)
def _configured_django() -> None:
    """Configure the minimum Django settings the URLconf import needs."""
    if not django_settings.configured:
        django_settings.configure(
            DEBUG=False,
            SECRET_KEY="quickscale-acceptance-probe",
            USE_I18N=False,
            USE_TZ=False,
            ALLOWED_HOSTS=["testserver"],
        )
    set_urlconf(None)
    clear_url_caches()
    yield
    set_urlconf(None)
    clear_url_caches()
    for name in list(sys.modules):
        if name == _PACKAGE or name.startswith(f"{_PACKAGE}."):
            sys.modules.pop(name)


@pytest.fixture(autouse=True)
def _stub_module_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """The fixtures embed modules without a real subtree history."""
    monkeypatch.setattr(
        _module_update_guard,
        "_collect_module_content_drift",
        lambda state, project_path: [],
    )


def _git(project: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _write_existing_project(
    tmp_path: Path,
    *,
    core_pin: str = ">=0.90.0,<0.91.0",
    adopted_steps: tuple[str, ...] = _MODULE_VINTAGES,
    project_contract: str = "0.89.0",
) -> Path:
    """Create a two-module generated project as a real git repository."""
    project = tmp_path / "project"
    project.mkdir()
    package = project / _PACKAGE
    package.mkdir()
    settings_dir = package / "settings"
    settings_dir.mkdir()
    (package / "__init__.py").write_text("")
    (settings_dir / "__init__.py").write_text("")
    (settings_dir / "production.py").write_text(_PRE_FIX_PRODUCTION_SETTINGS)
    (package / "views.py").write_text(_USER_VIEWS)
    (package / "urls_modules.py").write_text(_MANAGED_URLCONF)
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        f'quickscale-core = "{core_pin}"\n'
        f'quickscale-ui = "{core_pin}"\n'
    )
    # The resolved lock and installed distributions the effective-pin
    # proof adjudicates, at the declared pin floor.
    _write_effective_pin_state(project)
    (project / ".gitignore").write_text(".quickscale/*.lock\n")
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: probeapp",
                "  package: probeapp",
                "  theme: showcase_react",
                "modules:",
                *[f"  {name}: {{}}" for name in _MODULES],
                "docker:",
                "  start: false",
                "",
            ]
        )
    )
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "probeapp",
                    "package": _PACKAGE,
                    "theme": "showcase_react",
                    "project_contract": project_contract,
                    "adopted_contract_steps": list(adopted_steps),
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "name": name,
                        "version": "0.88.0",
                        "commit_sha": "c" * 40,
                        "embedded_at": "2025-01-01T00:00:00",
                        "prefix": f"{_PREFIX}/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_at": "2025-01-01",
                        "options": {},
                    }
                    for name in _MODULES
                },
                "managed_files": {},
            },
            sort_keys=False,
        )
    )
    for name in _MODULES:
        module_dir = project / _PREFIX / name
        module_dir.mkdir(parents=True)
        (module_dir / "module.yml").write_text(
            f'name: {name}\nversion: "{CORE_VERSION}"\n'
        )
        (module_dir / "pulled.py").write_text("# old content\n")
    for command in (
        ["init", "-q"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.invalid"],
        ["add", "-A"],
        ["commit", "-qm", "baseline"],
    ):
        _git(project, *command)
    return project


def _pull_side_effect(project: Path, version: str = CORE_VERSION):
    def _pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        module_name = prefix.rsplit("/", 1)[-1]
        (project / prefix / "module.yml").write_text(
            f'name: {module_name}\nversion: "{version}"\n'
        )
        (project / prefix / "pulled.py").write_text("# updated content\n")
        _git(project, "add", "-A")
        try:
            _git(project, "commit", "-qm", f"subtree pull {module_name}")
        except subprocess.CalledProcessError:
            pass  # a repeat pull of the same candidate changes nothing
        return "updated"

    return _pull


def _invoke_update(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    extra_args: tuple[str, ...] = (),
):
    monkeypatch.chdir(project)
    return CliRunner().invoke(update, ["--no-preview", "--yes", *extra_args])


def _declared_steps(*step_ids: str) -> tuple[Any, ...]:
    """Return the named real shipped steps, in declaration order."""
    declared = load_project_contract_vintage().steps
    by_id = {step.id: step for step in declared}
    return tuple(by_id[step_id] for step_id in step_ids)


def _run_update_with_steps(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    steps: tuple[Any, ...],
    *,
    extra_args: tuple[str, ...] = (),
    pull_version: str = CORE_VERSION,
):
    """Drive the real update path with the named shipped steps under test.

    Narrowing the declared set keeps the fixture focused on the step under
    test; the full declaration and every other class are covered by the
    contract-vintage suite.
    """
    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project, pull_version),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            return_value=(True, "regenerated"),
        ),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
            return_value=steps,
        ),
        patch(
            "quickscale_cli.commands._module_update_finalize.load_declared_project_steps",
            return_value=steps,
        ),
    ):
        return _invoke_update(project, monkeypatch, extra_args)


def _run_update_with_declared_steps(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    *step_ids: str,
    extra_args: tuple[str, ...] = (),
):
    return _run_update_with_steps(
        project,
        monkeypatch,
        _declared_steps(*step_ids),
        extra_args=extra_args,
    )


def _import_project_urlconf(project: Path) -> types.ModuleType:
    sys.path.insert(0, str(project))
    try:
        return importlib.import_module(f"{_PACKAGE}.urls_modules")
    finally:
        sys.path.remove(str(project))


def test_existing_project_records_the_package_step_and_serves_request_only_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Acceptance: no flag, no hand edit, step recorded, routes request-only."""
    # The migrated 0.90.0 baseline: the intermediate path has been taken.
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    urls_path = project / _PACKAGE / "urls_modules.py"
    user_views_path = project / _PACKAGE / "views.py"
    managed_before = urls_path.read_text()
    user_views_before = user_views_path.read_text()
    before = StateManager(project).load()
    assert before is not None
    package_key = project_step_version_key(_declared_steps(_PACKAGE_STEP)[0])
    assert package_key not in (before.project.adopted_contract_steps or ())
    assert _PACKAGE_STEP not in (before.project.adopted_contract_steps or ())

    result = _run_update_with_declared_steps(project, monkeypatch, _PACKAGE_STEP)
    assert result.exit_code == 0, result.output

    state = StateManager(project).load()
    assert state is not None
    assert package_key in (state.project.adopted_contract_steps or ())

    # The package step carries no project edit: the managed URLconf and the
    # user-owned views are byte-identical, and the managed file delegates the
    # shell table to the installed package.
    assert urls_path.read_text() == managed_before
    assert user_views_path.read_text() == user_views_before
    assert "compose_managed_urlpatterns" in managed_before
    assert "react_shell_view" not in managed_before
    assert "SPA_MODULE_URLPATTERNS" not in managed_before

    urlconf = _import_project_urlconf(project)
    for shell_path in _SHELL_PATHS:
        match = resolve(shell_path, urlconf=urlconf)
        request = RequestFactory().get(shell_path)
        assert match.args == (), shell_path
        response = match.func(request, *match.args, **match.kwargs)
        assert response.status_code == 200, shell_path


def _release_steps(tag: str = "0.90.0") -> tuple[Any, ...]:
    """Return the tagged release's own declared steps, parsed from its tree."""
    repo_root = Path(__file__).parents[2]
    text = subprocess.run(
        [
            "git",
            "-C",
            str(repo_root),
            "show",
            f"{tag}:quickscale_core/src/quickscale_core/data/project_contract.yml",
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return tuple(_parse_project_contract_vintage(yaml.safe_load(text)).steps)


def _write_split_remotes(
    tmp_path: Path, *, floor: str
) -> tuple[Path, Path, dict[str, str], dict[str, str]]:
    """Bare canonical and mirror remotes for the intermediate route.

    Each module carries an initial 0.89.0 commit, a sealed floor commit
    (annotated ``splits/<module>-module/<floor>`` tag), and an advanced
    commit on top.  The canonical bare's branch is the advanced tip;
    the mirror bare's branch is reset to the sealed floor commit — the
    operator mirror the documented route updates through once the
    canonical splits have advanced past the floor seal.
    """
    canonical = tmp_path / "canonical.git"
    mirror = tmp_path / "mirror.git"
    for remote in (canonical, mirror):
        subprocess.run(
            ["git", "init", "-q", "--bare", str(remote)],
            check=True,
            capture_output=True,
        )
    initials: dict[str, str] = {}
    targets: dict[str, str] = {}
    for name in _MODULES:
        work = tmp_path / f"work-{name}"
        work.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=work, check=True, capture_output=True)
        _git(work, "config", "user.name", "Test User")
        _git(work, "config", "user.email", "test@example.invalid")
        _git(work, "checkout", "-b", f"splits/{name}-module")
        for version, content in (
            ("0.89.0", "# old content\n"),
            (floor, "# baseline content\n"),
            (CORE_VERSION, "# advanced content\n"),
        ):
            (work / "module.yml").write_text(f'name: {name}\nversion: "{version}"\n')
            (work / "pulled.py").write_text(content)
            if version == floor:
                # Manual targets inside this module's own source arrive
                # with the pull, not as pre-update local edits: stage
                # the tagged declaration's required fragments into the
                # sealed target tree (only src/**/*.py; the manifest and
                # project files stay the fixture's own above).
                staging = tmp_path / f"staging-{name}" / _PREFIX / name
                staging.mkdir(parents=True)
                (staging / "module.yml").write_text(
                    f'name: {name}\nversion: "{version}"\n'
                )
                (staging / "pulled.py").write_text(content)
                _write_declared_content_checks(
                    tmp_path / f"staging-{name}",
                    package=_PACKAGE,
                    modules=_MODULES,
                    steps=_release_steps(floor),
                )
                for path in sorted(staging.rglob("*.py")):
                    relative = path.relative_to(staging)
                    if relative.parts[0] != "src":
                        continue
                    target = work / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(path.read_text())
            (work / "pyproject.toml").write_text(
                f'[project]\nname = "quickscale-module-{name}"\nversion = "{version}"\n'
                'requires-python = ">=3.14,<3.15"\n\n'
                '[tool.poetry.dependencies]\npython = ">=3.14,<3.15"\n'
            )
            migrations = work / "src" / f"quickscale_modules_{name}" / "migrations"
            migrations.mkdir(parents=True, exist_ok=True)
            (migrations / "__init__.py").write_text("")
            (migrations / "0001_initial.py").write_text(
                f"# applied migration content for {name}\n"
            )
            _git(work, "add", "-A")
            _git(work, "commit", "-qm", f"{name} {version} content")
            if version == "0.89.0":
                initials[name] = _git(work, "rev-parse", "HEAD")
            elif version == floor:
                targets[name] = _git(work, "rev-parse", "HEAD")
                _git(
                    work,
                    "tag",
                    "-a",
                    f"splits/{name}-module/{floor}",
                    "-m",
                    f"seal {name} {floor}",
                )
        advanced = _git(work, "rev-parse", "HEAD")
        _git(
            work,
            "push",
            "-q",
            str(canonical),
            f"refs/tags/splits/{name}-module/{floor}",
        )
        _git(
            work,
            "push",
            "-q",
            str(canonical),
            f"{advanced}:refs/heads/splits/{name}-module",
        )
        _git(
            work,
            "push",
            "-q",
            str(mirror),
            f"{advanced}:refs/heads/splits/{name}-module",
            f"refs/tags/splits/{name}-module/{floor}",
        )
        # Reset the mirror branch with the documented operator command:
        # the seal tags are annotated, so the branch must be pointed at
        # the peeled tag commit, never the tag object itself.
        _git(
            mirror,
            "update-ref",
            f"refs/heads/splits/{name}-module",
            f"refs/tags/splits/{name}-module/{floor}^{{commit}}",
        )
    return canonical, mirror, initials, targets


def _write_pre_floor_route_project(
    tmp_path: Path,
    *,
    remote: Path,
    initials: dict[str, str],
    floor: str,
) -> Path:
    """A 0.89.0 project with modules embedded by real subtree adds."""
    project = tmp_path / "project-route"
    project.mkdir()
    package = project / _PACKAGE
    settings_dir = package / "settings"
    settings_dir.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (settings_dir / "__init__.py").write_text("")
    (settings_dir / "production.py").write_text(_PRE_FIX_PRODUCTION_SETTINGS)
    (package / "views.py").write_text(_USER_VIEWS)
    (package / "urls_modules.py").write_text(_MANAGED_URLCONF)
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        f'quickscale-core = ">={floor},<0.91.0"\n'
    )
    (project / ".gitignore").write_text(".quickscale/*.lock\n")
    (project / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: probeapp",
                "  package: probeapp",
                "  theme: showcase_react",
                "modules:",
                *[f"  {name}: {{}}" for name in _MODULES],
                "docker:",
                "  start: false",
                "",
            ]
        )
    )
    adopted = [step.id for step in _release_steps(floor) if step.minimum == "0.89.0"]
    state_dir = project / ".quickscale"
    state_dir.mkdir()
    (state_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "probeapp",
                    "package": _PACKAGE,
                    "theme": "showcase_react",
                    "project_contract": "0.89.0",
                    "adopted_contract_steps": [*adopted, *_MODULE_VINTAGES],
                    "created_at": "2025-01-01T00:00:00",
                    "last_applied": "2025-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "name": name,
                        "version": "0.89.0",
                        "commit_sha": "c" * 40,
                        "embedded_at": "2025-01-01T00:00:00",
                        "prefix": f"{_PREFIX}/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_at": "2025-01-01",
                        "options": {},
                    }
                    for name in _MODULES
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
        ["commit", "-qm", "baseline"],
    ):
        _git(project, *command)
    state_path = project / ".quickscale" / "state.yml"
    state_document = yaml.safe_load(state_path.read_text())
    for name in _MODULES:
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
    return project


def test_pre_floor_project_is_refused_then_passes_candidate_preflight_at_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Floor: a 0.89.0 project is refused; at the recorded baseline it passes candidate preflight."""
    project = _write_existing_project(tmp_path)
    pulled_path = project / _PREFIX / "backups" / "pulled.py"

    result = _run_update_with_declared_steps(project, monkeypatch, _PACKAGE_STEP)
    assert result.exit_code != 0
    assert "below the direct-upgrade floor 0.90.0" in result.output
    assert "Reach that baseline first" in result.output
    assert pulled_path.read_text() == "# old content\n"
    state = StateManager(project).load()
    assert state is not None
    assert state.project.project_contract == "0.89.0"
    package_key = project_step_version_key(_declared_steps(_PACKAGE_STEP)[0])
    assert package_key not in (state.project.adopted_contract_steps or ())
    assert _PACKAGE_STEP not in (state.project.adopted_contract_steps or ())

    # The documented intermediate route, exercised through the shipped
    # update command against real synthetic split remotes: modules are
    # embedded by real subtree adds at 0.89.0, every applicable manual
    # target of the tagged 0.90.0 declaration is materialized and
    # committed as an operator adopting that release would, and the
    # update runs its real seal preflight, subtree pull, and state
    # write.  The release identity is substituted from the tagged tree
    # (running version and declared steps, no floor) because this
    # candidate tree's update rightly refuses non-candidate module
    # versions; transport, seal verification, pull, and recording are
    # the shipped paths, not rewrites of module or ledger state.  The
    # canonical split branches have advanced past the sealed floor
    # tags, so the historical seal refuses there; the mirror whose
    # branches are reset to the sealed tags is the documented route
    # that still works, and the same command succeeds through it.
    floor = load_project_contract_vintage().direct_upgrade_floor
    assert floor is not None
    tagged_steps = _release_steps(floor)
    canonical, mirror, initials, targets = _write_split_remotes(tmp_path, floor=floor)
    project = _write_pre_floor_route_project(
        tmp_path, remote=canonical, initials=initials, floor=floor
    )
    pulled_path = project / _PREFIX / "backups" / "pulled.py"
    assert pulled_path.read_text() == "# old content\n"
    # Only project-owned targets are adopted by hand before the update;
    # targets inside embedded module source arrive with the pull (the
    # sealed target trees above already carry them), so materializing
    # them here would be the local module edit the drift guard refuses.
    project_steps = tuple(
        step
        for step in tagged_steps
        if step.content_check is None
        or all(
            not target.path.startswith("modules/")
            for target in step.content_check.targets
        )
    )
    _write_declared_content_checks(
        project, package=_PACKAGE, modules=_MODULES, steps=project_steps
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "materialize 0.90 adoption targets")

    monkeypatch.chdir(project)
    monkeypatch.setattr(_seal_module, "_preflight_update_seals", _REAL_PREFLIGHT)
    monkeypatch.setattr(_seal_module, "_remote_trees", _REAL_REMOTE_TREES)
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        _REAL_RESOLVE_REMOTE_TAG,
    )
    monkeypatch.setattr(
        _module_update, "_missing_required_module_error", _REAL_MISSING_REQUIRED
    )
    monkeypatch.setattr(
        _module_update_guard, "_collect_module_content_drift", _REAL_DRIFT
    )

    def _invoke_historical_update(remote: Path):
        # Route the hardcoded remote URL at this fixture remote through
        # project-scoped git configuration — the operator mechanism the
        # guides document — never by patching the CLI's remote constant.
        existing = subprocess.run(
            ["git", "config", "--get-regexp", r"^url\..*\.insteadof$"],
            cwd=project,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        for line in existing.splitlines():
            _git(project, "config", "--unset", line.split("=", 1)[0].split(" ", 1)[0])
        _git(
            project,
            "config",
            f"url.{remote}.insteadOf",
            _module_update._MODULE_UPDATE_REMOTE,
        )
        with (
            patch(
                "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
                return_value=tagged_steps,
            ),
            patch(
                "quickscale_cli.commands.contract_vintage.load_direct_upgrade_floor",
                return_value=None,
            ),
            patch(
                "quickscale_cli.commands._contract_vintage_support.load_direct_upgrade_floor",
                return_value=None,
            ),
            patch("quickscale_core.__version__", floor),
            patch("quickscale_core.manifest.loader._core_version", floor),
            patch(
                "quickscale_cli.commands._module_embed._sync_module_dependencies",
                return_value=True,
            ),
            patch(
                "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
                return_value=(True, "regenerated"),
            ),
            patch(
                "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
                return_value=True,
            ),
            patch("click.confirm", return_value=True),
        ):
            return CliRunner().invoke(update, ["--no-preview", "--yes"])

    result = _invoke_historical_update(canonical)
    assert result.exit_code != 0, result.output
    assert "moved away from sealed tag" in result.output
    assert pulled_path.read_text() == "# old content\n"
    if _git(project, "status", "--porcelain"):
        _git(project, "add", "-A")
        _git(project, "commit", "-qm", "record verified 0.90 steps")

    result = _invoke_historical_update(mirror)
    assert result.exit_code == 0, result.output
    assert pulled_path.read_text() == "# baseline content\n"
    state = StateManager(project).load()
    assert state is not None
    assert state.project.project_contract == floor
    assert state.modules["backups"].version == floor
    assert state.modules["notifications"].version == floor
    assert state.modules["backups"].commit_sha == targets["backups"]
    assert state.modules["notifications"].commit_sha == targets["notifications"]

    # The baseline the route recorded joins the direct path. Negative
    # control first: the shipped plain update preflight (current
    # declaration, actual module names and update options, no flag)
    # judges this ledger as at-floor — it refuses only for the
    # current-release package step the 0.90 pin cannot prove, never with
    # the floor instruction.
    with pytest.raises(click.Abort):
        _module_update._validate_update_preconditions(
            state, project, acknowledged=False, confirming=False
        )
    err = capsys.readouterr().err
    assert "below the direct-upgrade floor" not in err
    assert "requires quickscale-core and quickscale-ui >= 0.91.0" in err

    # Satisfy the candidate gaps (core pin at the candidate release and
    # every running-declaration manual target materialized), commit the
    # edits clean as an operator would, and the same shipped plain
    # preflight passes on the same route-produced ledger.
    pin_path = project / "pyproject.toml"
    pin_path.write_text(
        pin_path.read_text().replace(">=0.90.0,<0.91.0", ">=0.91.0,<0.92.0")
    )
    _write_declared_content_checks(project, package=_PACKAGE, modules=_MODULES)
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "satisfy candidate adoption targets")
    state = StateManager(project).load()
    assert state is not None
    _module_update._validate_update_preconditions(
        state, project, acknowledged=False, confirming=False
    )


def test_retired_capturing_shell_pattern_is_the_control() -> None:
    """Control: the 0.89.0 pattern passes a positional argument and fails."""
    retired = types.ModuleType("fixture_retired_shell_pattern")
    retired.urlpatterns = [  # type: ignore[attr-defined]
        re_path(r"^(profile|settings)/?$", _request_only_view)
    ]
    sys.modules[retired.__name__] = retired
    try:
        match = resolve("/settings/", urlconf=retired)
        request = RequestFactory().get("/settings/")
        assert match.args == ("settings",)
        with pytest.raises(TypeError):
            match.func(request, *match.args)
    finally:
        sys.modules.pop(retired.__name__, None)


def test_unchanged_manual_target_blocks_a_plain_update_and_stays_unrecorded(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Control: an unchanged manual file still fails the plain run."""
    # The migrated 0.90.0 baseline: the intermediate path has been taken.
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    production_path = project / _PACKAGE / "settings" / "production.py"
    unchanged = production_path.read_text()
    assert "noreply@probeapp.com" in unchanged

    result = _run_update_with_declared_steps(project, monkeypatch, _MANUAL_STEP)
    assert result.exit_code != 0
    assert _MANUAL_STEP in result.output

    state = StateManager(project).load()
    assert state is not None
    manual_key = project_step_version_key(_declared_steps(_MANUAL_STEP)[0])
    assert manual_key not in (state.project.adopted_contract_steps or ())
    assert _MANUAL_STEP not in (state.project.adopted_contract_steps or ())
    assert production_path.read_text() == unchanged


def _adoption_predicate_ctx(state: Any, project: Path) -> types.SimpleNamespace:
    """Return the plain-apply context the adoption predicates judge."""
    return types.SimpleNamespace(
        existing_state=state,
        output_path=project,
        confirm_contract_adoption=False,
        acknowledge_contract_vintage=False,
    )


def _record_with_both_writers(project: Path) -> tuple[Any, Any, tuple[str, ...]]:
    """Record from the disk state with each writer; the outcomes must agree.

    Each writer starts from the same persisted bytes, records, and then
    retries byte-identically.  Returns the agreed
    ``(project_contract, contract_version, adopted_tokens)`` outcome.
    """
    state_path = project / ".quickscale" / "state.yml"
    starting_bytes = state_path.read_bytes()
    outcomes: dict[str, tuple[Any, Any, tuple[str, ...]]] = {}
    for label, recorder in (
        ("automatic", record_automatic_contract_adoption),
        ("confirmed", record_contract_adoption),
    ):
        state_path.write_bytes(starting_bytes)
        loaded = ProjectStateManager(project).load_state()
        assert loaded is not None
        recorder(loaded, project)
        outcomes[label] = (
            loaded.project.project_contract,
            loaded.project.contract_version,
            tuple(loaded.project.adopted_contract_steps or ()),
        )
        recorded_bytes = state_path.read_bytes()
        retry = ProjectStateManager(project).load_state()
        assert retry is not None
        recorder(retry, project)
        assert state_path.read_bytes() == recorded_bytes, label
    assert outcomes["automatic"] == outcomes["confirmed"]
    return outcomes["automatic"]


def test_apply_predicates_agree_with_full_and_partial_records_around_a_patch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Apply predicates and both recorders agree before/after a resolved patch.

    Partial ledger (absent marker, scalar at the floor, one pre-floor
    witness failing): the plain-apply predicate claims the recordable
    informational step, both writers record it while holding the scalar
    at the floor and leaving the blocked witness unrecorded, and the
    predicates then claim nothing more.  Resolving the witness by
    writing its declared content makes the predicate claim the record
    again and both writers advance together.  Full ledger (every step
    credited except one informational): predicate, writers, marker and
    scalar all land on the same completion.
    """
    _prove_fixture_seals(monkeypatch)
    project = tmp_path / "partial"
    project.mkdir()
    missing, blocked, state = _partial_absent_floor_setup(project)
    # Isolate ledger refresh: the fixture materializes shipped witnesses,
    # and a project with those managed bytes captured needs no wiring refresh.
    record_managed_file_hashes(state.managed_files, project, "example")
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert _context_needs_adoption_refresh(_adoption_predicate_ctx(loaded, project))

    marker, scalar, adopted = _record_with_both_writers(project)
    assert marker is None
    assert scalar == "0.90.0"
    assert project_step_version_key(missing) in adopted
    assert project_step_version_key(blocked) not in adopted
    assert blocked.id not in adopted

    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert not _context_needs_adoption_refresh(_adoption_predicate_ctx(loaded, project))

    _write_declared_content_checks(project, package="example", modules=("orgs",))
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert _context_needs_adoption_refresh(_adoption_predicate_ctx(loaded, project))

    _marker, scalar, adopted = _record_with_both_writers(project)
    assert scalar == "0.91.0"
    assert project_step_version_key(blocked) in adopted

    full_project = tmp_path / "full"
    full_project.mkdir()
    full_missing, base_tokens, full_state = _full_absent_floor_setup(full_project)
    record_managed_file_hashes(full_state.managed_files, full_project, "example")
    StateManager(full_project).save(full_state)
    loaded = ProjectStateManager(full_project).load_state()
    assert loaded is not None
    assert _context_needs_adoption_refresh(
        _adoption_predicate_ctx(loaded, full_project)
    )

    marker, scalar, adopted = _record_with_both_writers(full_project)
    assert marker == "0.91.0"
    assert scalar == "0.91.0"
    assert list(adopted) == [*base_tokens, project_step_version_key(full_missing)]

    loaded = ProjectStateManager(full_project).load_state()
    assert loaded is not None
    assert not _context_needs_adoption_refresh(
        _adoption_predicate_ctx(loaded, full_project)
    )


_SEALED_HOST_ID = "synthetic-host-adoption"
_SEALED_STEP_ID = "synthetic-sealed-adoption"
_SEALED_HOST_KEY = f"0.91.0/{_SEALED_HOST_ID}"
_SEALED_STEP_KEY = f"0.91.0/{_SEALED_STEP_ID}"


def _sealed_applicability_steps() -> tuple[ProjectContractStep, ...]:
    """Return one host-target step and one sealed-module step."""
    host = ProjectContractStep(
        id=_SEALED_HOST_ID,
        minimum="0.91.0",
        title="Adopt the synthetic host marker",
        step_class="manual",
        manual_adoption_steps=["Write the host marker."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="{package}/settings/production.py",
                    contains="adopted-host-marker",
                ),
            ),
        ),
    )
    sealed = ProjectContractStep(
        id=_SEALED_STEP_ID,
        minimum="0.91.0",
        title="Adopt the synthetic sealed module",
        step_class="manual",
        manual_adoption_steps=["Embed the synthetic module."],
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="modules/synthetic/pyproject.toml"),),
            requires_modules=("synthetic",),
        ),
    )
    return (host, sealed)


def _sealed_applicability_state(
    *,
    modules: tuple[str, ...] = ("orgs",),
    adopted_steps: tuple[str, ...] = (),
    contract_version: str | None = None,
) -> QuickScaleState:
    """Return a state whose only installed modules are *modules*."""
    return QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
            contract_version=contract_version,
            adopted_contract_steps=list(adopted_steps),
        ),
        modules={
            name: ModuleState(
                name=name,
                version="0.90.0",
                prefix=f"modules/{name}",
                branch=f"splits/{name}-module",
                installed_at="2026-09-16T00:00:00",
            )
            for name in modules
        },
    )


def _sealed_applicability_project(tmp_path: Path) -> Path:
    """Return a project carrying the host marker, with pin state written."""
    project = tmp_path / "sealed-applicability"
    project.mkdir()
    settings_dir = project / "example" / "settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "production.py").write_text(
        'ADOPTED_HOST_MARKER = "adopted-host-marker"\n'
    )
    _write_effective_pin_state(project)
    return project


def _load_sealed_state(project: Path, state: QuickScaleState) -> QuickScaleState:
    """Persist *state* under *project* and reload it through the manager."""
    StateManager(project).save(state)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    return loaded


_SEALED_SERVICES = "def typed_value(value):\n    return value\n"
_SEALED_PATH_PIN = '{path = "../../quickscale_core"}'


def _init_git_repo(path: Path) -> None:
    """Initialize *path* as a quiescent fixture git repository."""
    path.mkdir(parents=True, exist_ok=True)
    for command in (
        ["init", "-q"],
        ["config", "user.name", "Test User"],
        ["config", "user.email", "test@example.invalid"],
        ["config", "gc.auto", "0"],
        ["config", "maintenance.auto", "false"],
    ):
        _git(path, *command)


def _write_sealed_synthetic_tree(
    root: Path,
    *,
    core_pin: str,
    version: str,
    legacy: bool = False,
) -> None:
    """Write one synthetic module tree at *root*."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.yml").write_text(f'name: synthetic\nversion: "{version}"\n')
    (root / "services.py").write_text(_SEALED_SERVICES)
    (root / "pyproject.toml").write_text(
        "[project]\n"
        'name = "quickscale-module-synthetic"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {core_pin}\n"
    )
    if legacy:
        (root / "legacy.py").write_text("# stale local remnant\n")


def _sealed_synthetic_remote(
    tmp_path: Path,
    *,
    seal_version: str = "0.91.0",
    push_tag: bool = True,
) -> tuple[Path, str]:
    """Build a bare synthetic split remote; return (remote, candidate sha)."""
    split = tmp_path / "split-synthetic"
    _init_git_repo(split)
    _git(split, "checkout", "-b", "splits/synthetic-module")
    _write_sealed_synthetic_tree(split, core_pin=_SEALED_PATH_PIN, version=seal_version)
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "sealed candidate")
    candidate = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / "synthetic-remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(
        split,
        "tag",
        "-a",
        f"splits/synthetic-module/{seal_version}",
        "-m",
        "seal synthetic",
        candidate,
    )
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{candidate}:refs/heads/splits/synthetic-module",
    )
    if push_tag:
        _git(
            split,
            "push",
            "-q",
            str(bare),
            f"refs/tags/splits/synthetic-module/{seal_version}",
        )
    return bare, candidate


def _sealed_embed_project(
    tmp_path: Path,
    bare: Path,
    candidate: str,
    *,
    receipt_version: str = "0.91.0",
    legacy: bool = False,
    edited: bool = False,
) -> Path:
    """Build a clean committed project carrying the synthetic sealed receipt.

    The module tree is the sealed candidate with its core pin rewritten
    to the installed range form, the host marker sits outside the tree,
    and ``ModuleState`` records version/commit/branch.  No update
    journal exists at any point, and the hardcoded module remote is
    routed at the fixture bare through project-scoped git config.
    """
    project = tmp_path / "sealed-embed"
    _init_git_repo(project)
    settings_dir = project / "example" / "settings"
    settings_dir.mkdir(parents=True)
    (settings_dir / "production.py").write_text(
        'ADOPTED_HOST_MARKER = "adopted-host-marker"\n'
    )
    major, minor = receipt_version.split(".")[:2]
    _write_sealed_synthetic_tree(
        project / "modules" / "synthetic",
        core_pin=f'">={receipt_version},<{major}.{int(minor) + 1}.0"',
        version=receipt_version,
        legacy=legacy,
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "installed sealed synthetic")
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
        ),
        modules={
            "synthetic": ModuleState(
                name="synthetic",
                version=receipt_version,
                commit_sha=candidate,
                prefix="modules/synthetic",
                branch="splits/synthetic-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "record seal receipt")
    _git(project, "fetch", "-q", str(bare), candidate)
    _git(
        project,
        "config",
        f"url.{bare}.insteadOf",
        _module_update._MODULE_UPDATE_REMOTE,
    )
    if edited:
        (project / "modules" / "synthetic" / "services.py").write_text(
            _SEALED_SERVICES + "# post-install edit\n"
        )
    return project


def _restore_real_sealed_tag_resolution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Undo the suite seal stub so tag lookup reaches the fixture remote."""
    monkeypatch.setattr(
        "quickscale_core.utils.git_tags.resolve_remote_tag",
        _REAL_RESOLVE_REMOTE_TAG,
    )


def test_absent_sealed_module_is_not_recordable_pending_or_admission_blocking(
    tmp_path: Path,
) -> None:
    """Absent sealed module: not recordable, not pending, admission passes."""
    project = _sealed_applicability_project(tmp_path)
    steps = _sealed_applicability_steps()
    state = _sealed_applicability_state()

    pending = pending_contract_steps(
        steps,
        recorded_steps=(),
        installed_modules=state.modules,
        direct_upgrade_floor="0.90.0",
        installed_version="0.91.0",
    )
    assert [step.id for step in pending] == [_SEALED_HOST_ID]
    derived = derive_contract_version(
        steps,
        recorded_steps=(_SEALED_HOST_KEY,),
        installed_modules=state.modules,
        direct_upgrade_floor="0.90.0",
    )
    assert derived == "0.91.0"
    assert recordable_manual_step_ids(
        state, steps, project, writes_managed_files=False
    ) == (_SEALED_HOST_ID,)
    assert pending_automatic_step_ids(state, project, project_steps=steps) == (
        _SEALED_HOST_ID,
    )

    behind = check_contract_vintage(
        "0.90.0",
        {},
        project_steps=steps,
        adopted_steps=(),
        direct_upgrade_floor="0.90.0",
        installed_modules=state.modules,
    )
    assert [entry["id"] for entry in behind["project_steps_behind"]] == [
        _SEALED_HOST_ID
    ]

    credited = _sealed_applicability_state(adopted_steps=(_SEALED_HOST_ID,))
    enforce_contract_vintage(
        credited,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        direct_upgrade_floor="0.90.0",
        project_path=project,
    )


def test_absent_sealed_module_never_mints_but_installed_vintage_records(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Automatic and confirmed recording skip the absent sealed step only."""
    project = _sealed_applicability_project(tmp_path)
    steps = _sealed_applicability_steps()
    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    orgs_vintage = next(
        entry
        for entry in load_project_contract_vintage().module_vintages
        if entry.module == "orgs"
    )
    orgs_key = orgs_vintage.version_key or (
        f"{orgs_vintage.minimum}/orgs/{orgs_vintage.id}"
    )

    # Automatic recording: the verified host step records, the absent
    # sealed step never mints its id or its version key.
    loaded = _load_sealed_state(project, _sealed_applicability_state())
    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_ID not in adopted
    assert _SEALED_STEP_KEY not in adopted

    # Confirmed recording from the same starting bytes: the host step
    # and the eligible installed orgs vintage record; the absent
    # sealed step is neither minted nor held against completion.
    loaded = _load_sealed_state(project, _sealed_applicability_state())
    record_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert orgs_key in adopted
    assert _SEALED_STEP_ID not in adopted
    assert _SEALED_STEP_KEY not in adopted


def test_later_unproved_embed_becomes_pending_without_lowering_scalar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Embedded-but-unproved sealed module pends; the scalar never drops."""
    project = _sealed_applicability_project(tmp_path)
    steps = _sealed_applicability_steps()
    state = _sealed_applicability_state(
        modules=("orgs", "synthetic"),
        adopted_steps=(_SEALED_HOST_KEY,),
        contract_version="0.91.0",
    )

    pending = pending_contract_steps(
        steps,
        recorded_steps=state.project.adopted_contract_steps or (),
        installed_modules=state.modules,
        direct_upgrade_floor="0.90.0",
        installed_version="0.91.0",
    )
    assert [step.id for step in pending] == [_SEALED_STEP_ID]
    assert (
        effective_contract_version(
            state,
            steps,
            load_project_contract_vintage().module_vintages,
            direct_upgrade_floor="0.90.0",
        )
        == "0.91.0"
    )
    with pytest.raises(click.Abort):
        enforce_contract_vintage(
            state,
            {},
            operation="'quickscale apply'",
            acknowledged=False,
            project_steps=steps,
            direct_upgrade_floor="0.90.0",
            project_path=project,
        )

    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    loaded = _load_sealed_state(project, state)
    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_STEP_ID not in adopted
    assert _SEALED_STEP_KEY not in adopted
    assert reloaded.project.contract_version == "0.91.0"


def test_absent_module_manifest_does_not_make_sealed_step_behind(
    tmp_path: Path,
) -> None:
    """Admission membership comes from state, not declaration mappings."""
    project = _sealed_applicability_project(tmp_path)
    steps = _sealed_applicability_steps()
    credited = _sealed_applicability_state(adopted_steps=(_SEALED_HOST_ID,))
    manifests = {
        "synthetic": ModuleManifest(
            name="synthetic",
            version="0.91.0",
            contract_vintage=ContractVintage(
                id="synthetic-vintage",
                minimum="0.91.0",
                manual_adoption_steps=["Embed the synthetic module."],
            ),
        )
    }

    behind = check_contract_vintage(
        "0.90.0",
        manifests,
        project_steps=steps,
        adopted_steps=credited.project.adopted_contract_steps,
        direct_upgrade_floor="0.90.0",
        installed_modules=credited.modules,
    )
    assert behind["project_steps_behind"] == []
    assert behind["modules_behind"] == []

    enforce_contract_vintage(
        credited,
        manifests,
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        direct_upgrade_floor="0.90.0",
        project_path=project,
    )


def test_malformed_sibling_target_keeps_absent_sealed_step_applicable() -> None:
    """A malformed sealed sibling fails before applicability when absent."""
    mixed = ProjectContractStep(
        id="synthetic-mixed-sealed",
        minimum="0.91.0",
        title="Adopt the synthetic sealed module",
        step_class="manual",
        manual_adoption_steps=["Embed the synthetic module."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(path="modules/synthetic/pyproject.toml"),
                ContentCheckTarget(path="modules/synthetic/other.py", optional=True),
            ),
            requires_modules=("synthetic",),
        ),
    )

    assert step_applies_to_installed_modules(mixed, ("orgs",)) is True
    pending = pending_contract_steps(
        (mixed,),
        recorded_steps=(),
        installed_modules=("orgs",),
        direct_upgrade_floor="0.90.0",
        installed_version="0.91.0",
    )
    assert [step.id for step in pending] == ["synthetic-mixed-sealed"]


def test_absent_higher_sealed_step_cannot_unlock_module_mint(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Mint preflight judges completion over applicable steps only."""
    project = tmp_path / "mint-preflight"
    project.mkdir()
    _write_effective_pin_state(project)
    host = ProjectContractStep(
        id=_SEALED_HOST_ID,
        minimum="0.90.0",
        title="Adopt the synthetic host marker",
        step_class="manual",
        manual_adoption_steps=["Write the host marker."],
        content_check=ContractContentCheck(
            targets=(
                ContentCheckTarget(
                    path="{package}/settings/production.py",
                    contains="adopted-host-marker",
                ),
            ),
        ),
    )
    sealed = ProjectContractStep(
        id=_SEALED_STEP_ID,
        minimum="0.91.0",
        title="Adopt the synthetic sealed module",
        step_class="manual",
        manual_adoption_steps=["Embed the synthetic module."],
        content_check=ContractContentCheck(
            targets=(ContentCheckTarget(path="modules/synthetic/pyproject.toml"),),
            requires_modules=("synthetic",),
        ),
    )
    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: (host, sealed),
    )
    state = _sealed_applicability_state(
        adopted_steps=(_SEALED_HOST_ID,),
        contract_version="0.90.0",
    )
    state.project.project_contract = None
    loaded = _load_sealed_state(project, state)

    with pytest.raises(click.ClickException):
        record_contract_adoption(loaded, project)

    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    orgs_vintage = next(
        entry
        for entry in load_project_contract_vintage().module_vintages
        if entry.module == "orgs"
    )
    orgs_key = orgs_vintage.version_key or (
        f"{orgs_vintage.minimum}/orgs/{orgs_vintage.id}"
    )
    assert orgs_key not in adopted
    assert _SEALED_STEP_KEY not in adopted


def _sealed_recording_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    seal_version: str = "0.91.0",
    push_tag: bool = True,
    legacy: bool = False,
    edited: bool = False,
) -> tuple[Path, tuple[ProjectContractStep, ...]]:
    """Build the sealed project and point the recording facade at its steps."""
    _restore_real_sealed_tag_resolution(monkeypatch)
    bare, candidate = _sealed_synthetic_remote(
        tmp_path, seal_version=seal_version, push_tag=push_tag
    )
    project = _sealed_embed_project(
        tmp_path,
        bare,
        candidate,
        receipt_version=seal_version,
        legacy=legacy,
        edited=edited,
    )
    steps = _sealed_applicability_steps()
    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    return project, steps


def test_intact_sealed_embed_records_through_cli_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Intact sealed embed: recordable, records, and re-verifies as adopted."""
    project, steps = _sealed_recording_fixture(tmp_path, monkeypatch)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None
    assert pending_automatic_step_ids(loaded, project, project_steps=steps) == (
        _SEALED_HOST_ID,
        _SEALED_STEP_ID,
    )

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY in adopted
    assert recorded_step_content_failures(reloaded, project) == ()
    enforce_contract_vintage(
        reloaded,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        direct_upgrade_floor="0.90.0",
        project_path=project,
    )


def test_edited_sealed_embed_stays_pending_through_cli_routes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Edited sealed embed: never records, and re-verifies as failed."""
    project, _steps = _sealed_recording_fixture(tmp_path, monkeypatch, edited=True)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_ID not in adopted
    assert _SEALED_STEP_KEY not in adopted

    reloaded.project.adopted_contract_steps = [_SEALED_HOST_KEY, _SEALED_STEP_KEY]
    StateManager(project).save(reloaded)
    failures = recorded_step_content_failures(reloaded, project)
    assert {failure.step_id for failure in failures} == {_SEALED_STEP_ID}


def test_stale_sealed_embed_stays_pending_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stale remnant in the sealed tree: the sealed step stays pending."""
    project, _steps = _sealed_recording_fixture(tmp_path, monkeypatch, legacy=True)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY not in adopted


def test_older_sealed_embed_stays_pending_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Intact but older seal: below the step minimum it stays pending."""
    project, _steps = _sealed_recording_fixture(
        tmp_path, monkeypatch, seal_version="0.90.0"
    )
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY not in adopted


def test_unsealed_embed_stays_pending_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No sealed tag on the remote: the embed stays pending, never proved."""
    project, _steps = _sealed_recording_fixture(tmp_path, monkeypatch, push_tag=False)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY not in adopted


def test_intact_sealed_embed_records_through_confirmed_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Above-minimum intact seal: confirmed recording and post-write gate pass."""
    project, _steps = _sealed_recording_fixture(
        tmp_path, monkeypatch, seal_version="0.92.0"
    )
    # The synthetic fixture module has no shipped manifest for the
    # confirmed mint path to load; a real module's manifest declares no
    # vintage id beyond the steps under test here.
    monkeypatch.setattr(
        "quickscale_cli.commands._contract_vintage_support"
        ".load_shipped_contract_manifests",
        lambda module_names: {},
    )
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY in adopted
    enforce_adoption_content(reloaded, project)


def test_edited_sealed_embed_stays_pending_through_confirmed_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Edited seal: confirmed recording skips it and the post-write gate refuses."""
    project, _steps = _sealed_recording_fixture(tmp_path, monkeypatch, edited=True)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _SEALED_HOST_KEY in adopted
    assert _SEALED_STEP_KEY not in adopted

    reloaded.project.adopted_contract_steps = [_SEALED_HOST_KEY, _SEALED_STEP_KEY]
    StateManager(project).save(reloaded)
    with pytest.raises(click.ClickException):
        enforce_adoption_content(reloaded, project)


_BLOG_ROUTABLE_MODELS = '_ROUTABLE_SLUG_PATTERN = r"^[-a-zA-Z0-9_]+$"\n'
_BLOG_ROUTABLE_VIEWS = (
    "def get_queryset(self):\n"
    "    return (\n"
    '        Post.objects.filter(status="published", slug__regex=_ROUTABLE_SLUG_PATTERN)\n'
    '        .select_related("author", "category")\n'
    '        .prefetch_related("tags")\n'
    "    )\n"
)
_BLOG_ROUTABLE_TEMPLATE = "{% url 'blog:category' slug as category_url %}\n"
_BLOG_SUCCESSOR_ID = "blog-routable-slugs-sealed"
_BLOG_SUCCESSOR_KEY = f"0.91.0/{_BLOG_SUCCESSOR_ID}"
_BLOG_PREDECESSOR_KEY = "0.91.0/blog-routable-slugs"


def _write_blog_sealed_tree(root: Path, *, core_pin: str, version: str) -> None:
    """Write one sealed Blog module tree at *root* with the shipped targets."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.yml").write_text(f'name: blog\nversion: "{version}"\n')
    source = root / "src" / "quickscale_modules_blog"
    source.mkdir(parents=True, exist_ok=True)
    (source / "models.py").write_text(_BLOG_ROUTABLE_MODELS)
    (source / "views.py").write_text(_BLOG_ROUTABLE_VIEWS)
    template = source / "templates" / "quickscale_blog"
    template.mkdir(parents=True, exist_ok=True)
    (template / "post_detail.html").write_text(_BLOG_ROUTABLE_TEMPLATE)
    (root / "pyproject.toml").write_text(
        "[project]\n"
        'name = "quickscale-module-blog"\n'
        f'version = "{version}"\n'
        'requires-python = ">=3.14,<3.15"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = ">=3.14,<3.15"\n'
        f"quickscale-core = {core_pin}\n"
    )


def _blog_sealed_remote(
    tmp_path: Path, *, seal_version: str = "0.91.0"
) -> tuple[Path, str]:
    """Build a bare Blog split remote; return (remote, candidate sha)."""
    split = tmp_path / "split-blog"
    _init_git_repo(split)
    _git(split, "checkout", "-b", "splits/blog-module")
    _write_blog_sealed_tree(split, core_pin=_SEALED_PATH_PIN, version=seal_version)
    _git(split, "add", "-A")
    _git(split, "commit", "-qm", "sealed candidate")
    candidate = _git(split, "rev-parse", "HEAD")
    bare = tmp_path / "blog-remote.git"
    _git(tmp_path, "init", "--bare", "-q", str(bare))
    _git(
        split,
        "tag",
        "-a",
        f"splits/blog-module/{seal_version}",
        "-m",
        "seal blog",
        candidate,
    )
    _git(
        split,
        "push",
        "-q",
        str(bare),
        f"{candidate}:refs/heads/splits/blog-module",
        f"refs/tags/splits/blog-module/{seal_version}",
    )
    return bare, candidate


def _blog_sealed_embed_project(
    tmp_path: Path,
    bare: Path,
    candidate: str,
    *,
    receipt_version: str = "0.91.0",
    edited: bool = False,
) -> Path:
    """Build a committed project carrying the Blog seal receipt.

    The predecessor step is already recorded, as a project that adopted the
    historical AST witness holds it; recording must retain that token while
    minting only the successor the seal proves.
    """
    project = tmp_path / "blog-sealed-embed"
    _init_git_repo(project)
    major, minor = receipt_version.split(".")[:2]
    _write_blog_sealed_tree(
        project / "modules" / "blog",
        core_pin=f'">={receipt_version},<{major}.{int(minor) + 1}.0"',
        version=receipt_version,
    )
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "installed sealed blog")
    state = QuickScaleState(
        version="1",
        project=ProjectState(
            slug="example",
            package="example",
            theme="showcase_react",
            project_contract="0.90.0",
            adopted_contract_steps=[_BLOG_PREDECESSOR_KEY],
        ),
        modules={
            "blog": ModuleState(
                name="blog",
                version=receipt_version,
                commit_sha=candidate,
                prefix="modules/blog",
                branch="splits/blog-module",
                installed_at="2026-01-01T00:00:00",
            )
        },
    )
    StateManager(project).save(state)
    _git(project, "add", "-A", "--", ".quickscale")
    _git(project, "commit", "-qm", "record seal receipt")
    _git(project, "fetch", "-q", str(bare), candidate)
    _git(
        project,
        "config",
        f"url.{bare}.insteadOf",
        _module_update._MODULE_UPDATE_REMOTE,
    )
    if edited:
        views = (
            project
            / "modules"
            / "blog"
            / "src"
            / "quickscale_modules_blog"
            / "views.py"
        )
        views.write_text(_BLOG_ROUTABLE_VIEWS + "# post-install edit\n")
    return project


def _blog_routable_recording_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    seal_version: str = "0.91.0",
    edited: bool = False,
) -> tuple[Path, tuple[ProjectContractStep, ...]]:
    """Build the Blog sealed project and point recording at the shipped pair."""
    _restore_real_sealed_tag_resolution(monkeypatch)
    bare, candidate = _blog_sealed_remote(tmp_path, seal_version=seal_version)
    project = _blog_sealed_embed_project(
        tmp_path,
        bare,
        candidate,
        receipt_version=seal_version,
        edited=edited,
    )
    steps = _declared_steps("blog-routable-slugs", _BLOG_SUCCESSOR_ID)
    monkeypatch.setattr(
        "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
        lambda: steps,
    )
    return project, steps


def test_intact_blog_seal_records_successor_and_retains_predecessor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Intact Blog seal: the successor records; the predecessor token stays."""
    project, steps = _blog_routable_recording_fixture(tmp_path, monkeypatch)
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _BLOG_SUCCESSOR_KEY in adopted
    assert _BLOG_PREDECESSOR_KEY in adopted
    failures = recorded_step_content_failures(reloaded, project)
    assert _BLOG_SUCCESSOR_ID not in {failure.step_id for failure in failures}
    enforce_contract_vintage(
        reloaded,
        {},
        operation="'quickscale apply'",
        acknowledged=False,
        project_steps=steps,
        direct_upgrade_floor="0.90.0",
        project_path=project,
    )


def test_edited_blog_seal_stays_pending_and_fails_when_credited(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Edited Blog tree: the successor never records and re-verifies as failed."""
    project, _steps = _blog_routable_recording_fixture(
        tmp_path, monkeypatch, edited=True
    )
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _BLOG_SUCCESSOR_KEY not in adopted
    assert _BLOG_PREDECESSOR_KEY in adopted

    reloaded.project.adopted_contract_steps = [
        _BLOG_PREDECESSOR_KEY,
        _BLOG_SUCCESSOR_KEY,
    ]
    StateManager(project).save(reloaded)
    failures = recorded_step_content_failures(reloaded, project)
    assert {failure.step_id for failure in failures} == {_BLOG_SUCCESSOR_ID}


def test_older_blog_seal_stays_pending_through_recording(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Intact but older Blog seal: below the successor minimum it stays pending."""
    project, _steps = _blog_routable_recording_fixture(
        tmp_path, monkeypatch, seal_version="0.90.0"
    )
    loaded = ProjectStateManager(project).load_state()
    assert loaded is not None

    record_automatic_contract_adoption(loaded, project)
    reloaded = ProjectStateManager(project).load_state()
    assert reloaded is not None
    adopted = reloaded.project.adopted_contract_steps or []
    assert _BLOG_SUCCESSOR_KEY not in adopted
    assert _BLOG_PREDECESSOR_KEY in adopted


def _run_analytics_update(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    extra_args: tuple[str, ...] = (),
):
    """Drive plain update with the analytics steps and a sync-backed regen.

    The regeneration fake runs the real analytics sync and hash funnel; the
    subtree pull and lockfile refresh keep the probe's patched seams.
    """
    from quickscale_core.generator.analytics_assets import sync_analytics_assets

    def _regen(project_path, project_package, state):
        sync_analytics_assets(project_path)
        record_managed_file_hashes(
            state.managed_files,
            project_path,
            project_package,
            managed_regions=state.managed_regions,
        )
        return True, "regenerated"

    steps = _declared_steps(
        "analytics-reader-shim-adoption", "analytics-reader-managed-assets"
    )
    with (
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_pull_side_effect(project),
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            side_effect=_regen,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._refresh_update_lockfile",
            return_value=True,
        ),
        patch.object(
            _module_update, "_missing_required_module_error", return_value=None
        ),
        patch(
            "quickscale_cli.commands.contract_vintage.load_declared_project_steps",
            return_value=steps,
        ),
        patch(
            "quickscale_cli.commands._module_update_finalize.load_declared_project_steps",
            return_value=steps,
        ),
    ):
        return _invoke_update(project, monkeypatch, extra_args)


def _analytics_frontend(project: Path, *, shim: str, declaration: str = "candidate"):
    from quickscale_core.generator.analytics_assets import (
        analytics_overrides_template,
        render_analytics_declaration,
        render_analytics_shim,
    )

    src = project / "frontend" / "src"
    src.mkdir(parents=True, exist_ok=True)
    if shim == "candidate":
        (src / "analytics.ts").write_text(render_analytics_shim())
    else:
        (src / "analytics.ts").write_text("// legacy full reader\n")
    (src / "analyticsOverrides.ts").write_text(analytics_overrides_template())
    if declaration == "candidate":
        (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
    elif declaration == "custom":
        (src / "posthog-js.d.ts").write_text("// customised declaration\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "analytics adoption fixtures")
    return src


def _analytics_keys(state) -> set[str]:
    return {
        token.rsplit("/", 1)[-1] if "/" in token else token
        for token in (state.project.adopted_contract_steps or ())
    }


def test_analytics_shim_only_refusal_update_exit0_manual_outstanding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    src = _analytics_frontend(project, shim="legacy", declaration="absent")

    result = _run_analytics_update(project, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (src / "analytics.ts").read_text() == "// legacy full reader\n"
    state = StateManager(project).load()
    assert state is not None
    keys = _analytics_keys(state)
    assert "analytics-reader-shim-adoption" not in keys
    assert "analytics-reader-managed-assets" in keys
    assert "frontend/src/quickscaleAnalytics.ts" in state.managed_files
    assert "frontend/src/posthog-js.d.ts" in state.managed_files
    assert "frontend/src/analytics.ts" not in state.managed_files

    from quickscale_core.generator.analytics_assets import render_analytics_shim

    (src / "analytics.ts").write_text(render_analytics_shim())
    # The first update recorded the frozen vintage; the stub modules need a
    # source package so the migration-identity guard can establish the
    # (empty) applied identity on the rerun.
    for _name in ("backups", "notifications"):
        _pkg = project / "modules" / _name / "src" / f"quickscale_modules_{_name}"
        _pkg.mkdir(parents=True, exist_ok=True)
        (_pkg / "__init__.py").write_text("")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "adopt shipped shim")

    rerun = _run_analytics_update(project, monkeypatch)

    assert rerun.exit_code == 0, rerun.output
    state = StateManager(project).load()
    assert state is not None
    assert "analytics-reader-shim-adoption" in _analytics_keys(state)
    assert "frontend/src/analytics.ts" in state.managed_files


def test_analytics_declaration_only_refusal_update_records_manual(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    src = _analytics_frontend(project, shim="candidate", declaration="custom")

    result = _run_analytics_update(project, monkeypatch)

    assert result.exit_code == 0, result.output
    assert (src / "posthog-js.d.ts").read_text() == "// customised declaration\n"
    state = StateManager(project).load()
    assert state is not None
    keys = _analytics_keys(state)
    assert "analytics-reader-shim-adoption" in keys
    assert "analytics-reader-managed-assets" in keys
    assert "frontend/src/posthog-js.d.ts" not in state.managed_files
    assert "frontend/src/analytics.ts" in state.managed_files

    from quickscale_core.generator.analytics_assets import (
        render_analytics_declaration,
    )

    (src / "posthog-js.d.ts").write_text(render_analytics_declaration())
    for _name in ("backups", "notifications"):
        _pkg = project / "modules" / _name / "src" / f"quickscale_modules_{_name}"
        _pkg.mkdir(parents=True, exist_ok=True)
        (_pkg / "__init__.py").write_text("")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "adopt shipped declaration")

    rerun = _run_analytics_update(project, monkeypatch)

    assert rerun.exit_code == 0, rerun.output
    state = StateManager(project).load()
    assert state is not None
    assert "frontend/src/posthog-js.d.ts" in state.managed_files
    assert _analytics_keys(state) == keys


def test_analytics_update_acknowledged_creates_missing_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    src = _analytics_frontend(project, shim="candidate")
    (src / "analyticsOverrides.ts").unlink()
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "remove overrides fixture")

    result = _run_analytics_update(
        project, monkeypatch, extra_args=("--acknowledge-contract-vintage",)
    )

    assert result.exit_code == 0, result.output
    assert (
        "export const analyticsInitOverrides"
        in (src / "analyticsOverrides.ts").read_text()
    )


def test_analytics_plain_update_refuses_missing_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    src = _analytics_frontend(project, shim="candidate")
    (src / "analyticsOverrides.ts").unlink()
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "remove overrides fixture")

    result = _run_analytics_update(project, monkeypatch)

    assert result.exit_code != 0
    assert not (src / "analyticsOverrides.ts").exists()
    assert not (src / "quickscaleAnalytics.ts").exists()
    state = StateManager(project).load()
    assert state is not None
    assert "analytics-reader-shim-adoption" not in _analytics_keys(state)


def test_analytics_plain_update_refuses_missing_overrides_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _write_existing_project(tmp_path, project_contract="0.90.0")
    src = _analytics_frontend(project, shim="candidate")
    (src / "analyticsOverrides.ts").write_text("// no shipped export here\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "overrides without export fixture")

    result = _run_analytics_update(project, monkeypatch)

    assert result.exit_code != 0
    assert (src / "analyticsOverrides.ts").read_text() == "// no shipped export here\n"
    state = StateManager(project).load()
    assert state is not None
    assert "analytics-reader-shim-adoption" not in _analytics_keys(state)
