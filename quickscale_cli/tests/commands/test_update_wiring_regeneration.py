"""Regression coverage for managed-wiring regeneration during module updates.

``quickscale update`` is documented to regenerate the QuickScale-managed wiring
files (``<package>/settings/modules.py`` and ``<package>/urls_modules.py``).
Module-contributed settings — such as the stemmed DRF throttle scopes and their
rates — only take effect once that regeneration runs against the freshly pulled
manifests, so an update that skips it leaves module code and managed settings
out of step.  Regeneration validates every embedded manifest against the
running core version, so it runs once, after all module pulls succeed; a mixed
old/new module set would otherwise fail mid-update.
"""

from __future__ import annotations
import quickscale_cli.commands._module_update_finalize as _module_update_finalize
import quickscale_cli.commands._module_update_guard as _module_update_guard
import quickscale_cli.commands._module_update_io as _module_update_io
import quickscale_cli.commands._module_update_journal as _module_update_journal
import quickscale_cli.commands._module_update_ownership as _module_update_ownership
import quickscale_cli.commands._module_update as _module_update
import quickscale_core.project_state_manager as _project_state_manager

import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import yaml
from click.testing import CliRunner
from jinja2 import Environment, FileSystemLoader

from quickscale_core import __version__ as CORE_VERSION
from quickscale_core.contracts.module_options import STRIPE_API_VERSION
from quickscale_core.project_state import (
    ProjectStateManager,
    hash_managed_file,
)
from quickscale_core.runtime._env_retirement import LOCAL_SETTINGS_FILENAMES
from quickscale_core.schema.state_schema import StateError, StateManager
from quickscale_core.utils.git_utils import GitError
from quickscale_cli.commands._module_update_io import (
    _commit_module_update_set,
    _regenerate_and_record_managed_wiring,
)
from quickscale_cli.commands._module_update import update

_REAL_MISSING_REQUIRED = _module_update._missing_required_module_error

REPO_ROOT = Path(__file__).resolve().parents[3]
MODULE_MANIFEST_ROOT = REPO_ROOT / "quickscale_modules"


@pytest.fixture(autouse=True)
def _stub_seal_proof(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep wiring-mechanics fixtures independent of sealed-delivery proof.

    These fixtures embed modules without a real remote seal, so the
    finalize seal proof cannot run against them; the proof itself has
    dedicated coverage in test_module_update_ownership.py and the
    migrated-shape sealed controls.
    """
    from quickscale_cli.commands._module_update_target import (
        _SealedDeliveryProof,
    )

    def _proven(project_path, target, journal, *, remote):
        del project_path, journal, remote
        return _SealedDeliveryProof(target.name, True)

    monkeypatch.setattr(_module_update_finalize, "_prove_sealed_delivery", _proven)

    import quickscale_cli.commands._sealed_proof_provider as _sealed_proof_provider_module

    def _proven_installation(
        project_path, module_state, *, remote, minimum_version=None
    ):
        del project_path, remote, minimum_version
        name = (
            module_state.get("name")
            if isinstance(module_state, dict)
            else getattr(module_state, "name", "unknown")
        )
        return _SealedDeliveryProof(str(name), True)

    monkeypatch.setattr(
        _sealed_proof_provider_module,
        "_prove_sealed_installation",
        _proven_installation,
    )


@pytest.fixture(autouse=True)
def _stub_module_content_drift(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep these update-mechanics tests independent of adoption provenance.

    Their fixtures embed modules without a real subtree history, so the
    hand-edit guard would refuse every update; the guard has dedicated
    command-boundary coverage in test_update_local_changes.py.
    """
    monkeypatch.setattr(
        _module_update_guard,
        "_collect_module_content_drift",
        lambda state, project_path: [],
    )


#: The emitted generated-project ``.gitignore`` template, rendered with the
#: generator's local-settings list, so the update fixture carries the real
#: ignore rules.
_GITIGNORE_TEMPLATE = (
    REPO_ROOT
    / "quickscale_core"
    / "src"
    / "quickscale_core"
    / "generator"
    / "templates"
    / ".gitignore.j2"
)


def _rendered_gitignore() -> str:
    """Render the emitted ``.gitignore`` with the generator's context."""
    environment = Environment(
        loader=FileSystemLoader(str(_GITIGNORE_TEMPLATE.parent)),
    )
    return environment.get_template(_GITIGNORE_TEMPLATE.name).render(
        local_settings_filenames=LOCAL_SETTINGS_FILENAMES
    )


STALE_MODULES_PY = (
    '"""QuickScale managed module settings."""\n'
    "\n"
    "MODULE_SETTINGS: dict[str, object] = {\n"
    '    "QS_BILLING_ENABLED": True,\n'
    '    "REST_FRAMEWORK": {\n'
    '        "DEFAULT_THROTTLE_RATES": {\n'
    '            "billing_checkout": "30/hour",\n'
    '            "form_submit": "5/hour",\n'
    "        },\n"
    "    },\n"
    "}\n"
)


#: The fixture's installed set: billing and forms plus their transitive
#: required-module closure (rule 39), in deterministic state order.
_FIXTURE_MODULES = (
    "analytics",
    "auth",
    "billing",
    "forms",
    "notifications",
    "orgs",
)


def _write_project(
    tmp_path: Path, module_names: tuple[str, ...] = _FIXTURE_MODULES
) -> Path:
    """Create a minimal generated-project layout whose wiring is pre-rename."""
    # Enabled analytics requires a configured host in both desired and
    # applied state, or the update guard refuses before the pull.
    fixture_options = {
        name: (
            {"posthog_host": "https://eu.i.posthog.com"} if name == "analytics" else {}
        )
        for name in module_names
    }
    (tmp_path / "myapp" / "settings").mkdir(parents=True)
    (tmp_path / "myapp" / "__init__.py").write_text("")
    (tmp_path / "myapp" / "settings" / "__init__.py").write_text("")
    (tmp_path / "myapp" / "settings" / "modules.py").write_text(STALE_MODULES_PY)
    (tmp_path / "quickscale.yml").write_text(
        "\n".join(
            [
                'version: "1"',
                "project:",
                "  slug: myapp",
                "  package: myapp",
                "  theme: showcase_react",
                "modules:",
                *(
                    (
                        f"  {name}:\n    posthog_host: https://eu.i.posthog.com"
                        if name == "analytics"
                        else f"  {name}: {{}}"
                    )
                    for name in module_names
                ),
                "docker:",
                "  start: false",
            ]
        )
        + "\n"
    )
    (tmp_path / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\n'
    )
    # The generated project's actual ignore rules (the emitted .gitignore is
    # this template rendered with the generator's local-settings list) exclude
    # local secret files.  The managed CI environment file must not match
    # them, or the update flow's explicit staging of the managed paths is
    # refused.
    (tmp_path / ".gitignore").write_text(_rendered_gitignore())
    quickscale_dir = tmp_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "myapp",
                    "package": "myapp",
                    "theme": "showcase_react",
                    "project_contract": CORE_VERSION,
                },
                "modules": {
                    name: {
                        "name": name,
                        "version": "0.88.0",
                        "prefix": f"modules/{name}",
                        "branch": f"splits/{name}-module",
                        "options": fixture_options[name],
                    }
                    for name in module_names
                },
                "managed_files": {},
            }
        )
    )
    (quickscale_dir / "config.yml").write_text(
        "modules:\n"
        + "\n".join(
            f"  {name}:\n    installed_version: 0.88.0" for name in module_names
        )
        + "\n"
    )
    for module_name in module_names:
        module_dir = tmp_path / "modules" / module_name
        module_dir.mkdir(parents=True)
        manifest_text = (MODULE_MANIFEST_ROOT / module_name / "module.yml").read_text()
        (module_dir / "module.yml").write_text(
            manifest_text.replace(f'version: "{CORE_VERSION}"', 'version: "0.88.0"')
        )

    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)

    return tmp_path


def _update_mocks(project_path: Path, module_names: tuple[str, ...] = _FIXTURE_MODULES):
    """Patch the update flow's git, version, and dependency seams."""

    def _fake_subtree_pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        module_name = prefix.rsplit("/", 1)[-1]
        (project_path / prefix / "module.yml").write_text(
            (MODULE_MANIFEST_ROOT / module_name / "module.yml").read_text()
        )
        # A real pull can add files; the rollback must remove them.
        (project_path / prefix / "new_pull_file.py").write_text("# added by the pull\n")
        # ``git subtree pull`` commits its content before the next pull runs;
        # mimic that transport commit so the project is clean between modules.
        for command in (
            ["git", "add", "-A", "--", prefix],
            ["git", "commit", "-qm", f"subtree pull {module_name}"],
        ):
            subprocess.run(
                command,
                cwd=project_path,
                check=True,
                capture_output=True,
            )
        return "updated"

    def _module_info(module_name: str) -> Mock:
        return Mock(
            prefix=f"modules/{module_name}",
            branch=f"splits/{module_name}-module",
            installed_version="0.88.0",
        )

    config = Mock(
        modules={name: _module_info(name) for name in module_names},
        default_remote="https://github.com/Experto-AI/quickscale.git",
    )
    return (
        patch(
            "quickscale_core.config.load_config",
            return_value=config,
        ),
        patch(
            "quickscale_core.utils.git_repo.resolve_remote_ref",
            return_value="a" * 40,
        ),
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_fake_subtree_pull,
        ),
        patch(
            "click.confirm",
            return_value=True,
        ),
        patch(
            "quickscale_cli.commands._module_embed._sync_module_dependencies",
            return_value=True,
        ),
    )


def test_update_regenerates_wiring_once_every_module_is_pulled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A mixed-version two-module update regenerates and commits wiring once.

    Both embedded manifests start at an older version; if regeneration ran
    between the pulls, the still-old second module would fail the core
    version check and the update would abort.
    """
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    baseline_count = int(
        subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch:
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code == 0, result.output

    wiring = (project / "myapp" / "settings" / "modules.py").read_text()
    assert "quickscale_billing_checkout" in wiring
    assert "quickscale_forms_submit" in wiring
    assert '"billing_checkout"' not in wiring
    assert '"form_submit"' not in wiring

    commit_messages = subprocess.run(
        ["git", "log", "--pretty=%s", "-n", "4"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    assert commit_messages[0] == "chore(modules): update installed modules"
    assert "chore: regenerate managed module wiring" not in commit_messages
    final_count = int(
        subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    )
    assert final_count == baseline_count + len(_FIXTURE_MODULES) + 1

    committed_paths = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert "myapp/settings/modules.py" in committed_paths
    assert "myapp/urls_modules.py" in committed_paths
    assert ".github/quickscale-ci-env" in committed_paths
    assert "quickscale-operations.md" in committed_paths

    # The managed CI environment file renders from the freshly pulled
    # embedded manifests' ci_env declarations.
    ci_environment = (project / ".github" / "quickscale-ci-env").read_text()
    assert "POSTHOG_API_KEY=ph_test_ci" in ci_environment
    assert "STRIPE_SECRET_KEY=sk_test_ci" in ci_environment
    assert "QS_BILLING_WEBHOOK_SECRET=whsec_test_ci" in ci_environment
    assert "RESEND_API_KEY=re_test_ci" in ci_environment

    # The managed operations page renders from the freshly pulled embedded
    # manifests' operations declarations, with the core contract
    # token resolved.
    operations_page = (project / "quickscale-operations.md").read_text()
    assert "## Stripe Billing" in operations_page
    assert "invoice.paid" in operations_page
    assert STRIPE_API_VERSION in operations_page

    state = StateManager(project).load()
    assert state is not None
    for path_str in (
        "myapp/settings/modules.py",
        "myapp/urls_modules.py",
        ".github/quickscale-ci-env",
        "quickscale-operations.md",
    ):
        assert path_str in state.managed_files
        assert state.managed_files[path_str].hash == hash_managed_file(
            project / path_str
        )
    assert ProjectStateManager(project).detect_managed_file_drift() == []


def test_record_managed_hashes_keeps_pre_consolidation_tracking(
    tmp_path: Path,
) -> None:
    """Recording wiring hashes imports legacy tracking before it saves state.

    A pre-consolidation state.yml carries no branch/prefix/installed_at; those
    live in the legacy config.yml, and the save that materializes the
    managed_files section must not make them unreadable first.
    """
    project = _write_project(tmp_path)
    state_path = project / ".quickscale" / "state.yml"
    raw_state = yaml.safe_load(state_path.read_text())
    raw_state.pop("managed_files", None)
    for module_entry in raw_state["modules"].values():
        for tracking_key in ("prefix", "branch", "installed_at"):
            module_entry.pop(tracking_key, None)
    state_path.write_text(yaml.dump(raw_state, sort_keys=False))
    # A parseable pre-consolidation legacy config carries the tracking data.
    (project / ".quickscale" / "config.yml").write_text(
        yaml.safe_dump(
            {
                "default_remote": "https://github.com/Experto-AI/quickscale.git",
                "modules": {
                    name: {
                        "prefix": f"modules/{name}",
                        "branch": f"splits/{name}-module",
                        "installed_version": "0.88.0",
                        "installed_at": "2024-01-01",
                    }
                    for name in _FIXTURE_MODULES
                },
            },
            sort_keys=False,
        )
    )

    manager = ProjectStateManager(project)
    state = manager.load_state()
    assert state is not None
    _module_update_io._record_managed_wiring_hashes(state, project, "myapp")
    manager.save_state(state)

    refreshed = ProjectStateManager(project).load_state()
    assert refreshed is not None
    assert refreshed.modules["billing"].branch == "splits/billing-module"
    assert refreshed.modules["billing"].prefix == "modules/billing"


def test_update_refuses_a_set_missing_a_requirement_before_journaling(
    tmp_path: Path, monkeypatch
) -> None:
    """A required-module gap refuses before the transaction starts.

    The documented repair is ``quickscale apply``; starting a journaled
    transaction would make apply refuse, so the gap is checked before the
    journal and the project is unchanged.
    """
    installed = ("auth", "listings", "notifications", "orgs")
    project = _write_project(tmp_path, installed)
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        _module_update, "_missing_required_module_error", _REAL_MISSING_REQUIRED
    )

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project, installed)
    )
    with load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch:
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "'listings' requires 'storage'" in result.output
    assert "quickscale apply" in result.output
    assert _module_update_journal._update_journal_path(project).exists() is False
    state = yaml.safe_load((project / ".quickscale" / "state.yml").read_text())
    assert "storage" not in state.get("modules", {})
    assert "listings" in state.get("modules", {})


def test_regeneration_failure_restores_pre_update_wiring(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A failed regeneration restores the pre-update wiring from its snapshot."""
    project = _write_project(tmp_path)
    wiring_path = project / "myapp" / "settings" / "modules.py"

    def _failing_regeneration(
        project_path: Path,
        *,
        project_package: str | None = None,
    ) -> tuple[bool, str]:
        del project_package
        # Simulate a partial write before the failure so the snapshot restore
        # is exercised, not just the early-return path.
        (project_path / "myapp" / "settings" / "modules.py").write_text(
            "# partial regeneration\n"
        )
        return False, "wiring conflict"

    manager = ProjectStateManager(project)
    state = manager.load_state()
    assert state is not None
    with patch(
        "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
        side_effect=_failing_regeneration,
    ):
        success, message = _regenerate_and_record_managed_wiring(
            project, "myapp", state
        )

    assert success is False
    assert message == "wiring conflict"
    assert wiring_path.read_text() == STALE_MODULES_PY


def test_partial_failure_keeps_the_recorded_set_for_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A later module failure keeps the completed pull and the journal."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    # The fixture order decides which module the mock pulls first; the
    # restoration assertions must target that module, not a later one.
    first_module = _FIXTURE_MODULES[0]

    load_config_patch, resolve_patch, _pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    pulled: list[str] = []

    def _fail_second_pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        if pulled:
            raise GitError("network unavailable")
        pulled.append(prefix)
        module_name = prefix.rsplit("/", 1)[-1]
        (project / prefix / "module.yml").write_text(
            (MODULE_MANIFEST_ROOT / module_name / "module.yml").read_text()
        )
        (project / prefix / "new_pull_file.py").write_text("# added by the pull\n")
        for command in (
            ["git", "add", "-A", "--", prefix],
            ["git", "commit", "-qm", f"subtree pull {module_name}"],
        ):
            subprocess.run(command, cwd=project, check=True, capture_output=True)
        return "updated"

    with (
        load_config_patch,
        resolve_patch,
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_fail_second_pull,
        ),
        confirm_patch,
        deps_patch,
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "recorded module set is kept" in result.output

    # The completed module stays at its pulled content; the failing module's
    # own snapshot restore leaves it at the baseline.
    assert (project / "modules" / first_module / "module.yml").read_text() == (
        (MODULE_MANIFEST_ROOT / first_module / "module.yml").read_text()
    )
    assert (project / "modules" / first_module / "new_pull_file.py").exists()
    assert (project / "myapp" / "settings" / "modules.py").read_text() == (
        STALE_MODULES_PY
    )
    assert _module_update_journal._update_journal_path(project).exists()
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert status == "?? .quickscale/update-journal.yml"
    messages = subprocess.run(
        ["git", "log", "--pretty=%s", "-n", "3"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "chore: roll back partial module update" not in messages


def test_journal_is_written_under_the_update_lock(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The transaction journal is written while the advisory lock is held."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    observed: dict[str, bool] = {}

    load_config_patch, resolve_patch, _pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    pulled: list[str] = []

    def _fail_second_pull(prefix: str, remote: str, branch: str, squash: bool) -> str:
        del remote, branch, squash
        if pulled:
            raise GitError("network unavailable")
        observed["lock_held"] = (project / ".quickscale" / "state.lock").exists()
        pulled.append(prefix)
        module_name = prefix.rsplit("/", 1)[-1]
        (project / prefix / "module.yml").write_text(
            (MODULE_MANIFEST_ROOT / module_name / "module.yml").read_text()
        )
        for command in (
            ["git", "add", "-A", "--", prefix],
            ["git", "commit", "-qm", f"subtree pull {module_name}"],
        ):
            subprocess.run(command, cwd=project, check=True, capture_output=True)
        return "updated"

    with (
        load_config_patch,
        resolve_patch,
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=_fail_second_pull,
        ),
        confirm_patch,
        deps_patch,
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert observed["lock_held"] is True
    assert not (project / ".quickscale" / "state.lock").exists()
    assert _module_update_journal._update_journal_path(project).exists()


def test_regeneration_failure_keeps_the_set_for_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A failed regeneration after successful pulls keeps the journal."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    baseline_manifests = {
        name: (project / "modules" / name / "module.yml").read_text()
        for name in ("billing", "forms")
    }

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
            return_value=(False, "wiring conflict"),
        ),
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "recorded module set is kept" in result.output
    assert "re-run 'quickscale update'" in result.output
    for name in baseline_manifests:
        assert (project / "modules" / name / "new_pull_file.py").exists()
    assert (project / "myapp" / "settings" / "modules.py").read_text() == (
        STALE_MODULES_PY
    )
    assert _module_update_journal._update_journal_path(project).exists()


def test_post_pull_phase_failure_keeps_the_set_for_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Any failure after the pulls keeps the journal for the next run."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    baseline_manifests = {
        name: (project / "modules" / name / "module.yml").read_text()
        for name in ("billing", "forms")
    }

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.commands._module_update_io._regenerate_and_record_managed_wiring",
            side_effect=RuntimeError("state read failed"),
        ),
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "state read failed" in result.output
    assert "recorded module set is kept" in result.output
    for name in baseline_manifests:
        assert (project / "modules" / name / "new_pull_file.py").exists()
    assert _module_update_journal._update_journal_path(project).exists()


def test_failed_set_commit_keeps_the_set_for_resume(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A rejected set commit keeps the journal and the staged wiring."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    baseline_manifests = {
        name: (project / "modules" / name / "module.yml").read_text()
        for name in ("billing", "forms")
    }

    def _stage_then_fail(
        module_names: list[str], project_package: str, *, transaction_id=None
    ) -> None:
        del module_names, transaction_id
        subprocess.run(
            [
                "git",
                "add",
                "-A",
                "--",
                f"{project_package}/settings/modules.py",
                f"{project_package}/urls_modules.py",
            ],
            cwd=project,
            check=True,
            capture_output=True,
        )
        raise GitError("wiring commit rejected")

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.commands._module_update_io._commit_module_update_set",
            side_effect=_stage_then_fail,
        ),
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "wiring commit rejected" in result.output
    # The transaction remains recorded; the next resume restores and redoes
    # the tracking and wiring writes.
    assert _module_update_journal._update_journal_path(project).exists()
    for name in baseline_manifests:
        assert (project / "modules" / name / "new_pull_file.py").exists()
    committed_wiring = subprocess.run(
        ["git", "show", "HEAD:myapp/settings/modules.py"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert committed_wiring == STALE_MODULES_PY


def test_post_pull_state_save_failure_keeps_the_journal(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A StateError from the set's single state save keeps the journal."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch.object(
            _project_state_manager.ProjectStateManager,
            "save_state",
            side_effect=StateError("corrupt state"),
        ),
    ):
        result = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert result.exit_code != 0
    assert "corrupt state" in result.output
    assert _module_update_journal._update_journal_path(project).exists()


def test_hash_persistence_failure_restores_wiring(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A failure while recording wiring hashes restores the wiring snapshot."""
    project = _write_project(tmp_path)
    wiring_path = project / "myapp" / "settings" / "modules.py"

    def _partial_regeneration(
        project_path: Path,
        *,
        project_package: str | None = None,
    ) -> tuple[bool, str]:
        del project_package
        (project_path / "myapp" / "settings" / "modules.py").write_text(
            "# regenerated\n"
        )
        return True, "regenerated"

    manager = ProjectStateManager(project)
    state = manager.load_state()
    assert state is not None
    with (
        patch(
            "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
            side_effect=_partial_regeneration,
        ),
        patch(
            "quickscale_cli.commands._module_update_io._record_managed_wiring_hashes",
            side_effect=RuntimeError("state save failed"),
        ),
    ):
        success, message = _regenerate_and_record_managed_wiring(
            project, "myapp", state
        )

    assert success is False
    assert message == "state save failed"
    assert wiring_path.read_text() == STALE_MODULES_PY


def test_wiring_commit_stages_removed_managed_directory(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A regeneration that removes the managed directory commits the deletion."""
    (tmp_path / "myapp" / "settings").mkdir(parents=True)
    (tmp_path / "myapp" / "settings" / "modules.py").write_text("# managed\n")
    (tmp_path / "myapp" / "urls_modules.py").write_text("# managed urls\n")
    managed_dir = tmp_path / "myapp" / "quickscale_managed"
    managed_dir.mkdir()
    (managed_dir / "social_urls.py").write_text("# managed transport\n")
    quickscale_dir = tmp_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text("modules: {}\n")
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)

    shutil.rmtree(managed_dir)

    _commit_module_update_set([], "myapp")

    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert status == ""
    committed = subprocess.run(
        ["git", "show", "--name-status", "--format=", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "D\tmyapp/quickscale_managed/social_urls.py" in committed


def test_commit_module_update_set_stages_files(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """The set commit carries the regenerated files and the hash state."""
    (tmp_path / "myapp" / "settings").mkdir(parents=True)
    (tmp_path / "myapp" / "settings" / "modules.py").write_text("# managed\n")
    (tmp_path / "myapp" / "urls_modules.py").write_text("# managed urls\n")
    quickscale_dir = tmp_path / ".quickscale"
    quickscale_dir.mkdir()
    (quickscale_dir / "state.yml").write_text("modules: {}\n")
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)

    (tmp_path / "myapp" / "settings" / "modules.py").write_text("# regenerated\n")
    (quickscale_dir / "state.yml").write_text("modules: {}\nmanaged_files: {}\n")

    _commit_module_update_set([], "myapp")

    committed = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert "myapp/settings/modules.py" in committed
    assert ".quickscale/state.yml" in committed
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert status == ""


def test_commit_module_update_set_stages_module_regions(
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A region-changing update commits the user-owned root files it refreshed."""
    (tmp_path / "myapp" / "settings").mkdir(parents=True)
    (tmp_path / "myapp" / "settings" / "modules.py").write_text("# managed\n")
    (tmp_path / "myapp" / "urls_modules.py").write_text("# managed urls\n")
    (tmp_path / ".quickscale").mkdir()
    (tmp_path / ".quickscale" / "state.yml").write_text("modules: {}\n")
    region_files = {
        "Makefile": "# base\n",
        ".github/workflows/ci.yml": "jobs: {}\n",
        "docker-compose.yml": "services: {}\n",
    }
    for relative, content in region_files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    monkeypatch.chdir(tmp_path)

    for relative in region_files:
        (tmp_path / relative).write_text(f"# refreshed {relative}\n")
    _commit_module_update_set([], "myapp")

    committed = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    for relative in region_files:
        assert relative in committed
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert status == ""


def test_journal_dirty_paths_allows_only_region_changes(
    tmp_path: Path,
) -> None:
    """A resumed update accepts its own region edits, never operator content."""
    from types import SimpleNamespace

    from quickscale_cli.commands._module_update import _journal_dirty_paths

    makefile = tmp_path / "Makefile"
    makefile.write_text(
        "USER_LINE := keep-me\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-me-too\n"
    )
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    journal = SimpleNamespace(
        targets=[SimpleNamespace(name="auth", commit_sha="a" * 40)],
        pre_update_head=head,
    )

    makefile.write_text(
        "USER_LINE := keep-me\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-me-too\n"
    )
    assert _journal_dirty_paths(tmp_path, journal, "myapp") == []

    makefile.write_text(
        "USER_LINE := changed-by-operator\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-me-too\n"
    )
    assert _journal_dirty_paths(tmp_path, journal, "myapp") == ["Makefile"]

    # A staged outside-region edit the worktree no longer shows would be
    # replaced when recovery stages the restored file.
    makefile.write_text(
        "USER_LINE := staged-operator\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-me-too\n"
    )
    subprocess.run(
        ["git", "add", "Makefile"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    makefile.write_text(
        "USER_LINE := keep-me\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := newer\n"
        "# End QuickScale module make targets\n"
        "USER_TAIL := keep-me-too\n"
    )
    assert _journal_dirty_paths(tmp_path, journal, "myapp") == ["Makefile"]


def test_journal_dirty_paths_allows_recorded_island_outputs(
    tmp_path: Path,
) -> None:
    """A resumed update accepts its own recorded island registry and shims."""
    from quickscale_cli.commands._module_update import _journal_dirty_paths

    (tmp_path / "README.md").write_text("baseline\n")
    (tmp_path / ".gitignore").write_text("*.bak\n")
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _module_update_journal._write_update_journal(
        tmp_path,
        pre_update_head=head,
        targets=(
            _module_update_journal._ModuleUpdateTarget(
                "auth", CORE_VERSION, "splits/auth-module", "a" * 40
            ),
        ),
    )

    shim = (
        tmp_path
        / "frontend"
        / "src"
        / "islands"
        / "quickscale"
        / "qs-blog-reading-progress.ts"
    )
    shim.parent.mkdir(parents=True)
    shim.write_text("// regenerated shim\n")
    registry = tmp_path / "frontend" / "src" / "quickscaleIslands.ts"
    registry.write_text("// regenerated registry\n")
    _module_update_ownership._record_update_journal_outputs(
        tmp_path,
        ["frontend/src/quickscaleIslands.ts", "frontend/src/islands/quickscale"],
    )
    recorded = _module_update_journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert _journal_dirty_paths(tmp_path, recorded, "myapp") == []

    (tmp_path / "frontend" / "src" / "islands" / "operator.ts").write_text(
        "// operator island\n"
    )
    recorded = _module_update_journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert _journal_dirty_paths(tmp_path, recorded, "myapp") == [
        "frontend/src/islands/operator.ts"
    ]

    # An ignored backup is invisible to ``git status`` but is still operator
    # content the recursive restore would delete.
    (tmp_path / "frontend" / "src" / "islands" / "operator.ts").unlink()
    ignored = (
        tmp_path / "frontend" / "src" / "islands" / "quickscale" / "operator.ts.bak"
    )
    ignored.write_text("// operator backup\n")
    status = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "operator.ts.bak" not in status
    recorded = _module_update_journal._load_update_journal(tmp_path)
    assert recorded is not None
    assert _journal_dirty_paths(tmp_path, recorded, "myapp") == [
        "frontend/src/islands/quickscale"
    ]


def test_recovery_preserves_committed_outside_region_edit(tmp_path: Path) -> None:
    """Commit-then-resume keeps operator content outside a managed region."""
    from types import SimpleNamespace

    from quickscale_cli.commands._module_update import _journal_dirty_paths
    from quickscale_cli.commands._module_update_io import (
        _roll_back_partial_module_update,
    )

    makefile = tmp_path / "Makefile"
    makefile.write_text(
        "USER_LINE := original\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
    )
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    baseline = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    journal = SimpleNamespace(
        targets=[SimpleNamespace(name="auth", commit_sha="a" * 40)],
        pre_update_head=baseline,
    )

    makefile.write_text(
        "USER_LINE := committed-operator-edit\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
    )
    makefile.chmod(0o755)
    for command in (
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "operator edit"],
    ):
        subprocess.run(command, cwd=tmp_path, check=True, capture_output=True)
    assert _journal_dirty_paths(tmp_path, journal, "myapp") == []

    assert _roll_back_partial_module_update(tmp_path, baseline, [], "myapp")
    restored = makefile.read_text()
    assert "USER_LINE := committed-operator-edit" in restored
    assert "QS_MODULE_PHONY := old" in restored
    assert "QS_MODULE_PHONY := new" not in restored


def test_wiring_intents_are_recorded_before_publication(tmp_path: Path) -> None:
    """Every staged wiring image is recorded before its live replacement."""
    project = _write_project(tmp_path)
    for name in _FIXTURE_MODULES:
        (project / "modules" / name / "module.yml").write_text(
            (MODULE_MANIFEST_ROOT / name / "module.yml").read_text()
        )
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _module_update_journal._write_update_journal(
        project,
        pre_update_head=head,
        targets=(
            _module_update_journal._ModuleUpdateTarget(
                "billing", CORE_VERSION, "splits/billing-module", "a" * 40
            ),
        ),
    )
    manager = ProjectStateManager(project)
    state = manager.load_state()
    assert state is not None
    wiring_path = project / "myapp" / "settings" / "modules.py"
    baseline = wiring_path.read_text()

    def _fail_publication(
        project_path: Path,
        staging_root: Path | None,
        relative: str,
        staged: Path,
    ) -> None:
        del project_path, staging_root, staged
        recorded = _module_update_journal._load_update_journal(project)
        assert recorded is not None
        assert relative in recorded.intents
        raise OSError("publication interrupted")

    with patch.object(
        _module_update_io, "_publish_wiring_path", side_effect=_fail_publication
    ):
        success, message = _module_update_io._regenerate_and_record_managed_wiring(
            project, "myapp", state
        )

    assert success is False
    assert "publication interrupted" in message
    assert wiring_path.read_text() == baseline
    recorded = _module_update_journal._load_update_journal(project)
    assert recorded is not None
    assert recorded.intents


def test_journaled_regeneration_rename_failure_leaves_a_resumable_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A journaled regeneration rename failure leaves no partial live tree."""
    project = _write_project(tmp_path)
    managed = project / "myapp" / "quickscale_managed"
    managed.mkdir()
    (managed / "__init__.py").write_text("")
    (managed / "social_urls.py").write_text("# baseline\n")
    for command in (
        ["git", "add", "-A", "--", "myapp/quickscale_managed"],
        ["git", "commit", "-qm", "managed baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    monkeypatch.chdir(project)

    def _regenerate_managed_directory(
        project_path: Path,
        *,
        project_package: str | None = None,
    ) -> tuple[bool, str]:
        del project_package
        staged = project_path / "myapp" / "quickscale_managed"
        staged.mkdir(parents=True, exist_ok=True)
        (staged / "social_urls.py").write_text("# regenerated\n")
        return True, "regenerated"

    real_replace = os.replace

    def _fail_managed_rename(source: object, target: object) -> None:
        if Path(target) == managed and Path(source).is_dir():
            raise OSError("managed directory rename refused")
        real_replace(source, target)

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace",
        _fail_managed_rename,
    )
    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
            side_effect=_regenerate_managed_directory,
        ),
    ):
        first = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert first.exit_code != 0
    assert "managed directory rename refused" in first.output
    # The live managed tree is absent, never partial; the complete intended
    # image stays under the transaction's staging root for the retry.
    assert not managed.exists()
    recorded = _module_update_journal._load_update_journal(project)
    assert recorded is not None
    assert "myapp/quickscale_managed" in recorded.intents
    staged = (
        _module_update_journal._journal_staging_root(project, recorded)
        / "source"
        / "myapp"
        / "quickscale_managed"
    )
    assert (staged / "social_urls.py").read_text() == "# regenerated\n"

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace", real_replace
    )

    def _pulled_matcher(
        project_path: Path,
        target: object,
        *args: object,
        **kwargs: object,
    ) -> bool:
        del args, kwargs
        return (project_path / "modules" / target.name / "new_pull_file.py").exists()

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.utils.module_wiring_manager.regenerate_managed_wiring",
            side_effect=_regenerate_managed_directory,
        ),
        patch.object(_module_update, "_module_matches_target", _pulled_matcher),
    ):
        second = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert second.exit_code == 0, second.output
    assert (managed / "social_urls.py").read_text() == "# regenerated\n"
    assert _module_update_journal._update_journal_path(project).exists() is False
    status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert status == ""


class _Kill(BaseException):
    """A hard interruption that bypasses handled-failure compensation."""


def test_failed_pull_compensation_keeps_a_complete_baseline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A killed journaled pull compensation never leaves a partial module."""
    project = _write_project(tmp_path)
    monkeypatch.chdir(project)
    real_copytree = shutil.copytree

    def _kill_during_compensation(source: object, destination: object, **kwargs):
        if ".quickscale/update-staging/" in str(destination):
            raise _Kill
        return real_copytree(source, destination, **kwargs)

    load_config_patch, resolve_patch, _pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        patch(
            "quickscale_core.utils.git_subtree.run_git_subtree_pull",
            side_effect=GitError("network unavailable"),
        ),
        confirm_patch,
        deps_patch,
        patch(
            "quickscale_cli.commands._module_update_io.shutil.copytree",
            side_effect=_kill_during_compensation,
        ),
    ):
        with pytest.raises(_Kill):
            CliRunner().invoke(
                update,
                ["--no-preview", "--acknowledge-contract-vintage"],
                catch_exceptions=False,
            )

    first_module = _FIXTURE_MODULES[0]
    assert (
        'version: "0.88.0"'
        in (project / "modules" / first_module / "module.yml").read_text()
    )
    assert _module_update_journal._update_journal_path(project).exists()

    def _pulled_matcher(
        project_path: Path,
        target: object,
        *args: object,
        **kwargs: object,
    ) -> bool:
        del args, kwargs
        return (project_path / "modules" / target.name / "new_pull_file.py").exists()

    load_config_patch, resolve_patch, pull_patch, confirm_patch, deps_patch = (
        _update_mocks(project)
    )
    with (
        load_config_patch,
        resolve_patch,
        pull_patch,
        confirm_patch,
        deps_patch,
        patch.object(_module_update, "_module_matches_target", _pulled_matcher),
    ):
        retry = CliRunner().invoke(
            update,
            ["--no-preview", "--acknowledge-contract-vintage"],
            catch_exceptions=False,
        )

    assert retry.exit_code == 0, retry.output
    assert _module_update_journal._update_journal_path(project).exists() is False
    assert (project / "modules" / first_module / "new_pull_file.py").exists()


def test_restore_module_from_baseline_restores_an_absent_module(
    tmp_path: Path,
) -> None:
    """An absent module is the transaction's mid-restore state and is restored."""
    project = _write_project(tmp_path)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    module = project / "modules" / "analytics"
    shutil.rmtree(module)

    assert _module_update._restore_module_from_baseline(project, head, "analytics")
    assert (module / "module.yml").exists()


def test_restore_module_from_baseline_refuses_a_foreign_index(
    tmp_path: Path,
) -> None:
    """An absent module with a foreign staged image is not restored over."""
    project = _write_project(tmp_path)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    module = project / "modules" / "analytics"
    shutil.rmtree(module)
    subprocess.run(
        ["git", "rm", "-r", "--cached", "--quiet", "--", "modules/analytics"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    blob = (
        subprocess.run(
            ["git", "hash-object", "-w", "--stdin"],
            cwd=project,
            input=b"foreign\n",
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )
    subprocess.run(
        [
            "git",
            "update-index",
            "--add",
            "--cacheinfo",
            f"100644,{blob},modules/analytics/foreign.txt",
        ],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )

    with pytest.raises(
        _module_update_journal._UpdateJournalError, match="staged module image"
    ):
        _module_update._restore_module_from_baseline(project, head, "analytics")
    assert not module.exists()


def test_region_restore_refuses_a_group_executable_staged_mode(
    tmp_path: Path,
) -> None:
    """Git stages 0654 as 100644, so a group-only execute bit is not +x."""
    project, makefile, _baseline = _region_restore_fixture(tmp_path)
    makefile.chmod(0o654)
    subprocess.run(
        ["git", "add", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "update-index", "--chmod=+x", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
    )

    assert not _module_update_ownership._region_restore_safe(project, "Makefile")


def test_region_restore_refuses_a_staged_only_mode_change(tmp_path: Path) -> None:
    """A staged-only mode on a user-owned region file is not replaced."""
    project, makefile, _baseline = _region_restore_fixture(tmp_path)
    makefile.chmod(0o755)
    subprocess.run(
        ["git", "add", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
    )
    makefile.chmod(0o644)

    assert not _module_update_ownership._region_restore_safe(project, "Makefile")


def _region_restore_fixture(tmp_path: Path) -> tuple[Path, Path, str]:
    """Create a committed region file with a user-owned outside line."""
    project = tmp_path / "project"
    project.mkdir()
    makefile = project / "Makefile"
    baseline = (
        "USER_LINE := original\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
    )
    makefile.write_text(baseline)
    makefile.chmod(0o755)
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    baseline_commit = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    makefile.write_text(
        "USER_LINE := committed-operator-edit\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := new\n"
        "# End QuickScale module make targets\n"
    )
    makefile.chmod(0o755)
    for command in (
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "operator edit"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    _module_update_journal._write_update_journal(
        project,
        pre_update_head=baseline_commit,
        targets=(
            _module_update_journal._ModuleUpdateTarget(
                "auth", CORE_VERSION, "splits/auth-module", "a" * 40
            ),
        ),
    )
    return project, makefile, baseline_commit


def test_region_restore_stop_before_publication_keeps_operator_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A stopped region publication never truncates the live file."""
    project, makefile, baseline = _region_restore_fixture(tmp_path)
    monkeypatch.chdir(project)
    real_publish = _module_update_io._publish_update_bytes

    def _stop(*_args: object, **_kwargs: object) -> None:
        raise OSError("region publication interrupted")

    monkeypatch.setattr(_module_update_io, "_publish_update_bytes", _stop)
    with pytest.raises(OSError, match="region publication interrupted"):
        _module_update_io._roll_back_partial_module_update(
            project, baseline, [], "myapp"
        )

    text = makefile.read_text()
    assert "USER_LINE := committed-operator-edit" in text
    assert "QS_MODULE_PHONY := new" in text
    recorded = _module_update_journal._load_update_journal(project)
    assert recorded is not None
    assert "Makefile" in recorded.intents

    monkeypatch.setattr(_module_update_io, "_publish_update_bytes", real_publish)
    assert _module_update_io._roll_back_partial_module_update(
        project, baseline, [], "myapp"
    )
    text = makefile.read_text()
    assert "USER_LINE := committed-operator-edit" in text
    assert "QS_MODULE_PHONY := old" in text
    assert makefile.stat().st_mode & 0o777 == 0o755
    assert subprocess.run(
        ["git", "ls-tree", "HEAD", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.startswith("100755")


def test_region_restore_stop_after_publication_keeps_operator_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lost receipt after the region publication still leaves the merged file."""
    project, makefile, baseline = _region_restore_fixture(tmp_path)
    monkeypatch.chdir(project)
    real_publish = _module_update_io._publish_update_bytes

    def _stop_after(*args: object, **kwargs: object) -> None:
        real_publish(*args, **kwargs)
        raise OSError("region receipt interrupted")

    monkeypatch.setattr(_module_update_io, "_publish_update_bytes", _stop_after)
    with pytest.raises(OSError, match="region receipt interrupted"):
        _module_update_io._roll_back_partial_module_update(
            project, baseline, [], "myapp"
        )

    text = makefile.read_text()
    assert "USER_LINE := committed-operator-edit" in text
    assert "QS_MODULE_PHONY := old" in text
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.split()
    assert "Makefile" not in staged

    monkeypatch.setattr(_module_update_io, "_publish_update_bytes", real_publish)
    assert _module_update_io._roll_back_partial_module_update(
        project, baseline, [], "myapp"
    )
    text = makefile.read_text()
    assert "USER_LINE := committed-operator-edit" in text
    assert "QS_MODULE_PHONY := old" in text
    assert makefile.stat().st_mode & 0o777 == 0o755
    assert subprocess.run(
        ["git", "ls-tree", "HEAD", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.startswith("100755")
    assert (
        "USER_LINE := committed-operator-edit"
        in subprocess.run(
            ["git", "show", "HEAD:Makefile"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )
    assert (
        "QS_MODULE_PHONY := old"
        in subprocess.run(
            ["git", "show", "HEAD:Makefile"],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )


def test_region_restorations_preserve_crlf_outside_lines(tmp_path: Path) -> None:
    """Restoring a baseline region body keeps CRLF on unchanged outside lines."""
    project = tmp_path / "project"
    project.mkdir()
    dockerfile = project / "Dockerfile"
    baseline = (
        "# custom before\r\n"
        "# QuickScale frontend build output (managed)\r\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend /app/static/frontend\r\n"
        "# End QuickScale frontend build output\r\n"
        "# custom after\r\n"
    )
    dockerfile.write_bytes(baseline.encode("utf-8"))
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "config", "core.autocrlf", "false"],
        ["git", "config", "core.eol", "lf"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    current = (
        "# operator before\r\n"
        "# QuickScale frontend build output (managed)\r\n"
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/images /app/static/frontend/images\r\n"
        "# End QuickScale frontend build output\r\n"
        "# custom after\r\n"
    )
    dockerfile.write_bytes(current.encode("utf-8"))

    updates = _module_update_io._prepare_region_restorations(project, head)

    expected = current.replace(
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend/images /app/static/frontend/images\r\n",
        "COPY --from=frontend-builder --chown=django:django "
        "/app/static/frontend /app/static/frontend\r\n",
    )
    assert updates == [("Dockerfile", expected)]
    encoded = expected.encode("utf-8")
    assert encoded.count(b"\n") == encoded.count(b"\r\n")


def test_region_restore_safe_with_crlf_worktree_over_lf_index(
    tmp_path: Path,
) -> None:
    """A clean CRLF worktree over a normalized LF index restores safely."""
    project = tmp_path / "project"
    project.mkdir()
    makefile = project / "Makefile"
    baseline = (
        "USER_LINE := original\n"
        "# QuickScale module make targets (managed)\n"
        "QS_MODULE_PHONY := old\n"
        "# End QuickScale module make targets\n"
    )
    makefile.write_text(baseline)
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "config", "core.autocrlf", "true"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    makefile.write_bytes(baseline.replace("\n", "\r\n").encode("utf-8"))
    subprocess.run(
        ["git", "add", "--", "Makefile"],
        cwd=project,
        check=True,
        capture_output=True,
    )

    assert _module_update_ownership._region_restore_safe(project, "Makefile")

    makefile.write_bytes(
        baseline.replace("USER_LINE := original", "USER_LINE := edited")
        .replace("\n", "\r\n")
        .encode("utf-8")
    )
    assert not _module_update_ownership._region_restore_safe(project, "Makefile")

    changed_body = baseline.replace(
        "QS_MODULE_PHONY := old", "QS_MODULE_PHONY := new"
    ).replace("\n", "\r\n")
    makefile.write_bytes(changed_body.encode("utf-8"))
    updates = _module_update_io._prepare_region_restorations(project, head)
    assert updates == [
        (
            "Makefile",
            "USER_LINE := original\r\n"
            "# QuickScale module make targets (managed)\r\n"
            "QS_MODULE_PHONY := old\r\n"
            "# End QuickScale module make targets\r\n",
        )
    ]


def test_managed_directory_restore_survives_an_interrupted_swap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A managed directory is never left as a partial live tree on restore."""
    project = tmp_path / "project"
    project.mkdir()
    managed = project / "myapp" / "quickscale_managed"
    managed.mkdir(parents=True)
    (managed / "__init__.py").write_text("")
    (managed / "social_urls.py").write_text("# baseline\n")
    for command in (
        ["git", "init", "-q"],
        ["git", "config", "user.name", "Test User"],
        ["git", "config", "user.email", "test@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-qm", "baseline"],
    ):
        subprocess.run(command, cwd=project, check=True, capture_output=True)
    baseline = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    _module_update_journal._write_update_journal(
        project,
        pre_update_head=baseline,
        targets=(
            _module_update_journal._ModuleUpdateTarget(
                "auth", CORE_VERSION, "splits/auth-module", "a" * 40
            ),
        ),
    )
    # Simulate the interrupted update's published managed tree.
    (managed / "social_urls.py").unlink()
    (managed / "other.py").write_text("# update output\n")

    import os

    real_replace = os.replace

    def _stop_after_removal(source: object, target: object) -> None:
        if Path(target) == managed and Path(source).is_dir():
            raise OSError("managed directory rename refused")
        real_replace(source, target)

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace",
        _stop_after_removal,
    )
    with pytest.raises(OSError, match="managed directory rename refused"):
        _module_update_io._roll_back_partial_module_update(
            project, baseline, [], "myapp"
        )

    assert not managed.exists()
    recorded = _module_update_journal._load_update_journal(project)
    assert recorded is not None
    assert "myapp/quickscale_managed" in recorded.intents

    monkeypatch.setattr(
        "quickscale_cli.commands._module_update_publication.os.replace", real_replace
    )
    assert _module_update_io._roll_back_partial_module_update(
        project, baseline, [], "myapp"
    )
    assert (managed / "__init__.py").exists()
    assert (managed / "social_urls.py").read_text() == "# baseline\n"
    assert not (managed / "other.py").exists()
