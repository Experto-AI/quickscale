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

import shutil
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
from quickscale_core.generator.project_blocks import (
    REGIONS,
    region_body_from_text,
    render_project_block_content,
    strip_managed_region_content,
    sync_project_block_regions,
)
from quickscale_core.utils.git_subtree import run_git_subtree_add
from quickscale_core.utils import git_tags as _git_tags
from quickscale_cli.commands import _module_update
from quickscale_cli.commands import _module_update_seal as _seal_module
from quickscale_cli.commands._module_update import update
from quickscale_cli.commands.contract_vintage import (
    pending_automatic_step_ids,
    recorded_step_content_failures,
)
from quickscale_cli.commands._module_update_journal import _update_journal_path
from quickscale_cli.commands import _module_update_io as _update_io
from quickscale_cli.commands._module_update_io import (
    _record_managed_wiring_hashes,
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

# This suite drives real git/poetry subprocess pipelines whose wall time
# scales with hosted load; its timeout budget sits above the unit lane's
# 120s hang guard.
pytestmark = pytest.mark.timeout(600)

_PREFIX = "modules"
_BASELINE_VERSION = "0.90.0"
_BASELINE_CONTENT = "# migrated-vintage content\n"
_CANDIDATE_CONTENT = "# updated content\n"
_FORMS_WITNESS = "forms-public-page-metadata"
_FORMS_SUCCESSOR_ID = "forms-public-page-metadata-sealed"
_FORMS_SUCCESSOR = f"0.91.0/{_FORMS_SUCCESSOR_ID}"
_FORMS_VIEWS = Path("src/quickscale_modules_forms/views.py")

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
        if name == "forms":
            (work / _FORMS_VIEWS).write_text(
                "class FormPageView(PublicPageMixin):\n"
                "    def metadata(self):\n"
                "        return build_seo('canonical')\n"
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
        if name == "forms":
            (work / _FORMS_VIEWS).write_text(
                "def form_page_head():\n    return 'canonical'\n"
            )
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
    state_path = project / ".quickscale" / "state.yml"
    baseline = yaml.safe_load(state_path.read_text())
    baseline["project"]["adopted_contract_steps"].append(_FORMS_WITNESS)
    state_path.write_text(yaml.safe_dump(baseline, sort_keys=False))
    _git(project, "add", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "keep the recorded historical Forms alias")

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
    tokens = state.project.adopted_contract_steps or []
    assert _FORMS_WITNESS in tokens
    assert _FORMS_SUCCESSOR in tokens
    views = project / _PREFIX / "forms" / _FORMS_VIEWS
    assert "form_page_head" in views.read_text()
    assert "PublicPageMixin" not in views.read_text()
    assert "build_seo" not in views.read_text()
    monkeypatch.setattr(_module_update, "_MODULE_UPDATE_REMOTE", str(remote))
    assert not any(
        failure.step_id == _FORMS_SUCCESSOR_ID
        for failure in recorded_step_content_failures(state, project)
    )
    views.write_text(views.read_text() + "# stale local form implementation\n")
    try:
        assert any(
            failure.step_id == _FORMS_SUCCESSOR_ID and "views.py" in failure.reason
            for failure in recorded_step_content_failures(state, project)
        )
    finally:
        _git(project, "restore", "--", str(views.relative_to(project)))
    for name in modules:
        assert state.modules[name].version == CORE_VERSION, name
        assert state.modules[name].commit_sha == targets[name], name
        assert state.modules[name].branch == f"splits/{name}-module", name
    if "blog" in modules:
        # The delivered sealed candidate proves the shipped Blog
        # ordinary-settings step through the selected local remote.
        assert "0.91.0/blog-ordinary-settings-reads" in (
            state.project.adopted_contract_steps or []
        )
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


def _regen_with_real_capture(
    project_path: Path, package: str, state
) -> tuple[bool, str]:
    """Stub regeneration itself but run the real managed-hash capture.

    The synthetic module trees carry minimal manifests regeneration
    cannot validate, so the delivery test stubs the whole seam; here the
    capture that regeneration drives — the managed-file and region hash
    records — runs for real, which is the part a repeat update must
    prove byte-identical.
    """
    _record_managed_wiring_hashes(state, project_path, package)
    return True, "regenerated"


def _invoke_sealed_update(project: Path, remote: Path, regen=None):
    """Run one sealed update with real hash capture (see the capture stub)."""
    with (
        patch.object(_module_update, "_MODULE_UPDATE_REMOTE", str(remote)),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_update_io."
            "_regenerate_and_record_managed_wiring",
            side_effect=regen or _regen_with_real_capture,
        ),
        patch("click.confirm", return_value=True),
    ):
        return CliRunner().invoke(
            update,
            ["--no-preview", "--yes", "--acknowledge-contract-vintage"],
        )


def _drop_adopted_steps(project: Path, dropped: set[str]) -> None:
    """Remove adopted tokens from the baseline state and commit the drop."""
    state_path = project / ".quickscale" / "state.yml"
    document = yaml.safe_load(state_path.read_text())
    adopted = document["project"]["adopted_contract_steps"]
    document["project"]["adopted_contract_steps"] = [
        step_id for step_id in adopted if step_id not in dropped
    ]
    state_path.write_text(yaml.safe_dump(document, sort_keys=False))
    _git(project, "add", "-A", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "drop adopted baseline steps")


@pytest.mark.parametrize(
    "shape,package,modules",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE),
        ("blog", "expertoapp", _BLOG_SHAPE),
    ],
    ids=["listings-shape", "blog-shape"],
)
def test_manual_recovery_after_real_pull_reaches_completion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """The printed manual recovery works after a real pull, guards enabled.

    A credited kit lockstep step with disjoint core/UI pins refuses at
    locked publication after the sealed pull has landed; following the
    refusal's manual sequence (reset to the journal baseline, restore
    the pulled trees, drop journal and staging before committing the
    pin fix) reaches completion on a fresh update.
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
    pyproject = project / "pyproject.toml"
    # A tracked baseline lockfile the attempt replaces, and a pre-existing
    # ignored .env the attempt must never be instructed to delete.
    (project / "poetry.lock").write_text("# baseline lock\n")
    (project / ".env").write_text("QS_SECRET=keep-me\n")
    (project / ".gitignore").write_text((project / ".gitignore").read_text() + ".env\n")
    _git(project, "add", "-A", "--", "poetry.lock", ".gitignore")
    _git(project, "commit", "-qm", "baseline lock and ignored env")
    pyproject.write_text(pyproject.read_text() + 'quickscale-ui = ">=0.92.0,<0.93.0"\n')
    _git(project, "add", "-A", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "disjoint ui pin")
    state_path = project / ".quickscale" / "state.yml"
    document = yaml.safe_load(state_path.read_text())
    document["project"]["adopted_contract_steps"].append("ui-kit-lockstep-adoption")
    state_path.write_text(yaml.safe_dump(document, sort_keys=False))
    _git(project, "add", "-A", "--", ".quickscale/state.yml")
    _git(project, "commit", "-qm", "credit kit lockstep step")
    baseline_state = state_path.read_bytes()
    baseline_forms = _git(project, "rev-parse", "HEAD:modules/forms")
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
    # The refused attempt publishes distinct lockfile bytes and rewrites
    # the pre-existing ignored .env (as real wiring publication does),
    # so recovery must restore the tracked lock and preserve the .env.
    monkeypatch.setattr(
        _update_io,
        "_prepare_update_lockfile",
        lambda *args, **kwargs: (True, b"attempt lockfile bytes\n"),
    )

    def _regen_rewriting_env(project_path: Path, package: str, state):
        env = project_path / ".env"
        env.write_text(env.read_text() + "# placeholder added by wiring\n")
        return _regen_with_real_capture(project_path, package, state)

    result = _invoke_sealed_update(project, remote, regen=_regen_rewriting_env)

    assert result.exit_code == 1, result.output
    assert "ui-kit-lockstep-adoption" in result.output
    assert (project / "poetry.lock").read_bytes() == b"attempt lockfile bytes\n"
    assert "poetry.lock" in _git(project, "status", "--porcelain")
    assert (project / ".env").read_text() == (
        "QS_SECRET=keep-me\n# placeholder added by wiring\n"
    )
    assert "--acknowledge-contract-vintage' to publish" not in result.output
    assert "same options as the refused run" in result.output
    assert "git reset --mixed <pre_update_head>" in result.output
    assert _update_journal_path(project).exists()
    assert state_path.read_bytes() == baseline_state
    # The real pull landed ahead of the unpublished baseline provenance.
    assert (project / _PREFIX / modules[0] / "pulled.py").read_text() == (
        _CANDIDATE_CONTENT
    )
    state_before_recovery = StateManager(project).load()
    assert state_before_recovery is not None
    assert state_before_recovery.modules[modules[0]].version == _BASELINE_VERSION
    assert "preserve pre-existing ignored files such as .env" in result.output
    # Operator sequence from the refusal: reset to the journal baseline,
    # restore every tracked file, drop journal and staging, then commit
    # only the overlapping pin fix and re-run with the original options.
    journal_doc = yaml.safe_load(
        (project / ".quickscale" / "update-journal.yml").read_text()
    )
    pre = journal_doc["pre_update_head"]
    _git(project, "reset", "--mixed", pre)
    _git(project, "restore", "--staged", "--worktree", "--", ".")
    assert state_path.read_bytes() == baseline_state
    assert _git(project, "rev-parse", "HEAD:modules/forms") == baseline_forms
    (project / ".quickscale" / "update-journal.yml").unlink()
    shutil.rmtree(project / ".quickscale" / "update-staging", ignore_errors=True)
    pyproject.write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
        'quickscale-core = ">=0.91.0,<0.92.0"\n'
        'quickscale-ui = ">=0.91.0,<0.92.0"\n'
    )
    _git(project, "add", "-A", "--", "pyproject.toml")
    _git(project, "commit", "-qm", "operator recovery")
    assert (project / "poetry.lock").read_text() == "# baseline lock\n"
    assert (project / ".env").read_text() == (
        "QS_SECRET=keep-me\n# placeholder added by wiring\n"
    )
    assert _git(project, "status", "--porcelain") == ""

    recovered = _invoke_sealed_update(project, remote)

    assert recovered.exit_code == 0, recovered.output
    final_state = StateManager(project).load()
    assert final_state is not None
    assert _FORMS_SUCCESSOR in (final_state.project.adopted_contract_steps or [])
    for name in modules:
        assert final_state.modules[name].version == CORE_VERSION, name
        assert (project / _PREFIX / name / "pulled.py").read_text() == (
            _CANDIDATE_CONTENT
        ), name
    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative
    assert (project / ".env").read_text() == (
        "QS_SECRET=keep-me\n# placeholder added by wiring\n"
    )
    assert (project / "poetry.lock").read_bytes() == b"attempt lockfile bytes\n"
    assert _update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    "shape,package,modules",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE),
        ("blog", "expertoapp", _BLOG_SHAPE),
    ],
    ids=["listings-shape", "blog-shape"],
)
@pytest.mark.parametrize(
    "variant",
    ["contiguous-gap", "new-membership"],
    ids=["contiguous-gap", "new-membership"],
)
def test_repeat_update_converges_byte_identical_on_each_migrated_shape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
    variant: str,
) -> None:
    """A repeat sealed update leaves both shapes byte-identical.

    The contiguous-gap fixture drops one middle adopted step and the
    new-membership fixture drops one installed module's vintage credit;
    the first update re-derives the applicable installed set at locked
    publication, and the second must change no state byte, sentinel or
    commit.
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
    # Seed one marker-paired managed region so the real capture records a
    # region record whose timestamp a repeat must also preserve.
    (project / "Makefile").write_text(
        "# QuickScale module make targets (managed)\n"
        "QS := seeded\n"
        "# End QuickScale module make targets\n"
    )
    _git(project, "add", "-A", "--", "Makefile")
    _git(project, "commit", "-qm", "seed managed region")
    baseline = yaml.safe_load((project / ".quickscale" / "state.yml").read_text())
    adopted = baseline["project"]["adopted_contract_steps"]
    if variant == "contiguous-gap":
        dropped = {adopted[len(adopted) // 2]}
    else:
        declaration = load_project_contract_vintage()
        cap = parse_version_tuple(_BASELINE_VERSION)
        dropped = {
            vintage.id
            for vintage in declaration.module_vintages
            if vintage.module == "orgs"
            and vintage.id
            and parse_version_tuple(vintage.minimum) <= cap
            and vintage.id in adopted
        }
        assert dropped
        # Seed the scalar completed for the prior membership: dropping the
        # vintage credit makes the derivation incomplete, and the stored
        # scalar must survive that membership change, never lower.
        membership_path = project / ".quickscale" / "state.yml"
        membership_doc = yaml.safe_load(membership_path.read_text())
        membership_doc["project"]["contract_version"] = _BASELINE_VERSION
        membership_path.write_text(yaml.safe_dump(membership_doc, sort_keys=False))
    _drop_adopted_steps(project, dropped)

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

    first = _invoke_sealed_update(project, remote)
    assert first.exit_code == 0, first.output
    state_after_first = (project / ".quickscale" / "state.yml").read_bytes()
    first_document = yaml.safe_load(state_after_first)
    assert any(
        record.get("path") == "Makefile"
        for record in (first_document.get("managed_regions") or [])
    )
    # Each variant's dropped obligation stays uncredited after the first
    # update: the gap stops the derived scalar at the last complete
    # release below it, while the membership variant's stored scalar —
    # seeded complete for the prior membership — survives even though
    # the derivation with the uncredited vintage is now incomplete.
    adopted_after_first = set(
        first_document["project"].get("adopted_contract_steps") or []
    )
    assert _FORMS_SUCCESSOR in adopted_after_first
    declaration = load_project_contract_vintage()
    key_by_id = {step.id: step.version_key for step in declaration.steps if step.id}
    key_by_id.update(
        {
            vintage.id: vintage.version_key
            for vintage in declaration.module_vintages
            if vintage.id
        }
    )
    dropped_keys = {key_by_id[d] for d in dropped if key_by_id.get(d)}
    assert dropped_keys
    assert not (dropped & adopted_after_first)
    assert not (dropped_keys & adopted_after_first)
    assert first_document["project"].get("project_contract") == "0.90.0"
    if variant == "contiguous-gap":
        assert first_document["project"].get("contract_version") == "0.89.0"
    else:
        assert first_document["project"].get("contract_version") == _BASELINE_VERSION
    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative

    second = _invoke_sealed_update(project, remote)
    assert second.exit_code == 0, second.output

    assert (project / ".quickscale" / "state.yml").read_bytes() == state_after_first
    for relative, before in sentinels_before.items():
        assert (project / relative).read_bytes() == before, relative
    assert _update_journal_path(project).exists() is False
    assert _git(project, "status", "--porcelain") == ""
    messages = _git(project, "log", "--pretty=%s").splitlines()
    assert messages.count("chore(modules): update installed modules") == 1


@pytest.mark.parametrize(
    "shape,package,modules",
    [("listings", "bapapp", _LISTINGS_SHAPE), ("blog", "expertoapp", _BLOG_SHAPE)],
)
def test_absent_forms_is_not_recordable_on_migrated_shape(
    tmp_path: Path, shape: str, package: str, modules: tuple[str, ...]
) -> None:
    """A project without Forms has no sealed metadata obligation to record."""
    installed = tuple(module for module in modules if module != "forms")
    remote, initials, _targets = _write_split_remote(tmp_path, installed)
    project, _sentinels = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=installed,
        remote=remote,
        initials=initials,
    )
    state = StateManager(project).load()
    assert state is not None
    assert "forms" not in state.modules
    assert _FORMS_SUCCESSOR_ID not in pending_automatic_step_ids(state, project)


@pytest.mark.parametrize(
    "shape,package,modules",
    [("listings", "bapapp", _LISTINGS_SHAPE), ("blog", "expertoapp", _BLOG_SHAPE)],
)
def test_acknowledged_update_refuses_unproved_declared_module_and_resumes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """A non-Forms sealed step also guards publication after its subtree pull."""
    remote, initials, targets = _write_split_remote(tmp_path, modules)
    project, sentinels = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=modules,
        remote=remote,
        initials=initials,
    )
    state_path = project / ".quickscale" / "state.yml"
    baseline = state_path.read_bytes()
    relative = "modules/storage/pulled.py"
    monkeypatch.chdir(project)
    monkeypatch.setattr(_seal_module, "_preflight_update_seals", _REAL_PREFLIGHT)
    monkeypatch.setattr(_seal_module, "_remote_trees", _REAL_REMOTE_TREES)
    monkeypatch.setattr(_git_tags, "resolve_remote_tag", _REAL_RESOLVE_REMOTE_TAG)
    monkeypatch.setattr(
        _module_update, "_missing_required_module_error", _REAL_MISSING_REQUIRED
    )

    def _leave_stale_result(project_path: Path, package: str, state):
        target = project_path / relative
        assert target.read_text() == _CANDIDATE_CONTENT
        target.write_text(_BASELINE_CONTENT)
        return _regen_with_real_capture(project_path, package, state)

    refused = _invoke_sealed_update(project, remote, regen=_leave_stale_result)

    assert refused.exit_code == 1, refused.output
    assert "sealed-delivery proof did not prove" in refused.output
    assert relative in refused.output
    assert state_path.read_bytes() == baseline
    assert _update_journal_path(project).is_file()
    assert _git(project, "show", f"HEAD:{relative}") == _CANDIDATE_CONTENT.strip()

    # Undo the fixture's injected edit, not any of the transaction's writes.
    _git(project, "restore", "--", relative)
    resumed = _invoke_sealed_update(project, remote)

    assert resumed.exit_code == 0, resumed.output
    final = StateManager(project).load()
    assert final is not None
    assert final.modules["storage"].commit_sha == targets["storage"]
    assert _FORMS_SUCCESSOR in (final.project.adopted_contract_steps or [])
    assert not _update_journal_path(project).exists()
    assert _git(project, "status", "--porcelain") == ""
    for path, before in sentinels.items():
        assert (project / path).read_bytes() == before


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


def _region(relative_path: str, content_attribute: str):
    """Return the one managed region for a file and rendered-content field."""
    matches = [
        region
        for region in REGIONS
        if region.relative_path == relative_path
        and region.content_attribute == content_attribute
    ]
    assert len(matches) == 1, (relative_path, content_attribute)
    return matches[0]


@pytest.mark.parametrize(
    "shape,package,modules",
    [
        ("listings", "bapapp", _LISTINGS_SHAPE),
        ("blog", "expertoapp", _BLOG_SHAPE),
    ],
    ids=["listings-shape", "blog-shape"],
)
def test_real_region_sync_fills_build_regions_on_each_migrated_shape(
    tmp_path: Path,
    shape: str,
    package: str,
    modules: tuple[str, ...],
) -> None:
    """Real region sync fills the build regions and preserves outside bytes.

    Both shapes seed the Dockerfile and Compose marker pairs with stale
    bodies and run the real region-sync function directly — the same sync
    wiring regeneration calls — while the update path's preflight refusal
    of a nonconforming body is covered by the adoption suites.  The sync
    replaces each body with the rendered body while every byte outside
    the markers survives: the listings sentinel outside the
    frontend-build-output region stays byte-identical, and the blog shape
    asserts the filled bodies with no sentinel assumption.
    """
    import textwrap

    remote, initials, _targets = _write_split_remote(tmp_path, modules)
    project, sentinels_before = _write_migrated_fixture(
        tmp_path,
        shape=shape,
        package=package,
        modules=modules,
        remote=remote,
        initials=initials,
    )

    install_region = _region("Dockerfile", "dockerfile_frontend_install")
    output_region = _region("Dockerfile", "dockerfile_frontend_build_output")
    compose_install_region = _region("docker-compose.yml", "compose_frontend_install")
    compose_env_region = _region("docker-compose.yml", "compose_environment")
    listings_sentinel = "COPY frontend/public/images/ ./static/frontend/images/\n"
    dockerfile_lines = [
        "FROM python:3.14\n",
        "# site-owned Dockerfile head\n",
        f"{install_region.start_marker}\n",
        "# stale frontend install body\n",
        f"{install_region.end_marker}\n",
        f"{output_region.start_marker}\n",
        "# stale frontend build output body\n",
        f"{output_region.end_marker}\n",
    ]
    if shape == "listings":
        dockerfile_lines.append(listings_sentinel)
    dockerfile_lines.append("# site-owned Dockerfile tail\n")
    (project / "Dockerfile").write_text("".join(dockerfile_lines))
    (project / "docker-compose.yml").write_text(
        "services:\n"
        "  frontend:\n"
        f"    {compose_install_region.start_marker}\n"
        "    # stale compose frontend install body\n"
        f"    {compose_install_region.end_marker}\n"
        f"    {compose_env_region.start_marker}\n"
        "    # stale module environment body\n"
        f"    {compose_env_region.end_marker}\n"
        "# site-owned compose tail\n"
    )
    _git(project, "add", "-A", "--", "Dockerfile", "docker-compose.yml")
    _git(project, "commit", "-qm", "seed build region markers")
    dockerfile_before = (project / "Dockerfile").read_bytes()
    compose_before = (project / "docker-compose.yml").read_bytes()

    rendered = render_project_block_content(modules, package_name=package)
    result = sync_project_block_regions(project, rendered)

    assert result.missing_markers == ()
    assert set(result.changed) == {"Dockerfile", "docker-compose.yml"}
    dockerfile_after = (project / "Dockerfile").read_text()
    compose_after = (project / "docker-compose.yml").read_text()
    assert region_body_from_text(dockerfile_after, install_region) == (
        rendered.dockerfile_frontend_install.removesuffix("\n")
    )
    assert region_body_from_text(dockerfile_after, output_region) == (
        rendered.dockerfile_frontend_build_output.removesuffix("\n")
    )
    assert textwrap.dedent(
        region_body_from_text(compose_after, compose_install_region) or ""
    ) == rendered.compose_frontend_install.removesuffix("\n")
    if shape == "listings":
        assert listings_sentinel in dockerfile_after
    assert strip_managed_region_content(dockerfile_before.decode()) == (
        strip_managed_region_content(dockerfile_after)
    )
    assert strip_managed_region_content(compose_before.decode()) == (
        strip_managed_region_content(compose_after)
    )
    for relative, before in sentinels_before.items():
        if relative == "Dockerfile":
            continue
        assert (project / relative).read_bytes() == before, relative

    again = sync_project_block_regions(project, rendered)
    assert again.changed == ()
    assert (project / "Dockerfile").read_bytes() == dockerfile_after.encode()
    assert (project / "docker-compose.yml").read_bytes() == compose_after.encode()
