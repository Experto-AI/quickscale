"""Behavioral tests for project-owned app migration and frontend dependency merge.

The fresh-first workflow detects the donor's top-level Django apps, carries
them into the recipient — donor migration files byte for byte for apps that
declare migrations, regeneration for apps that do not — registers and
URL-mounts them through user-owned files, adds only a delta migration through
the fail-closed verification stack, and merges donor-only frontend
dependencies while reporting every version conflict.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import types
from pathlib import Path

import pytest
from django.db.migrations.graph import MigrationGraph
from quickscale_core.generator import ProjectGenerator
from quickscale_core.schema.state_schema import (
    ManagedFileRecord,
    ProjectState,
    QuickScaleState,
    StateManager,
)
import quickscale_devtools.website_migration.execution as migration_execution
import quickscale_devtools.website_migration.manual_checks as manual_checks
import quickscale_devtools.website_migration.recipient_promotion as recipient_promotion
from quickscale_devtools.website_migration import (
    WebsiteMigrationInput,
    WebsiteMigrationReport,
    _donor_project_app_failures,
    _insert_dependency_entries,
    _iterate_stage_dir,
    _project_app_migration_completeness_failures,
    _recipient_migration_inventory,
    run_website_migration,
)
from test_website_migration import _docker_verification_result


def _write_project_config(project: Path, slug: str) -> None:
    package = slug.replace("-", "_")
    (project / "quickscale.yml").write_text(
        'version: "1"\n'
        "project:\n"
        f"  slug: {slug}\n"
        f"  package: {package}\n"
        "  theme: showcase_react\n"
        "modules: {}\n"
        "docker: {}\n"
    )


def _generate_project(root: Path, slug: str) -> Path:
    """Generate a real QuickScale project with applied-state records."""
    project = root / slug
    ProjectGenerator(theme="showcase_react").generate(slug, project)
    _write_project_config(project, slug)
    package = slug.replace("-", "_")
    managed_paths = (
        f"{package}/settings/modules.py",
        f"{package}/urls_modules.py",
    )
    state_manager = StateManager(project)
    state_manager.save(
        QuickScaleState(
            version="1",
            project=ProjectState(
                slug=slug,
                package=package,
                theme="showcase_react",
            ),
            managed_files={
                relative_path: ManagedFileRecord(
                    path=relative_path,
                    hash=hashlib.sha256(
                        (project / relative_path).read_bytes()
                    ).hexdigest(),
                )
                for relative_path in managed_paths
            },
        )
    )
    state_manager.flush_empty_consolidated_sections()
    return project


@pytest.fixture(scope="module")
def generated_pair(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Generate one pristine donor/recipient pair reused by every test."""
    root = tmp_path_factory.mktemp("project-apps-generated")
    return (
        _generate_project(root / "donor-root", "beta-site"),
        _generate_project(root / "recipient-root", "beta-site"),
    )


@pytest.fixture()
def project_pair(
    tmp_path: Path, generated_pair: tuple[Path, Path]
) -> tuple[Path, Path]:
    """Copy the pristine pair so each test mutates its own tree."""
    donor_source, recipient_source = generated_pair
    donor = tmp_path / "donor" / "beta-site"
    recipient = tmp_path / "recipient" / "beta-site"
    shutil.copytree(donor_source, donor)
    shutil.copytree(recipient_source, recipient)
    return donor, recipient


def _loader_inventory_stdout(working_dir: Path) -> str:
    """Return the explicit loader verdict for a stubbed recipient shell."""
    package_dirs = sorted(
        path.parent.parent for path in working_dir.glob("*/settings/base.py")
    )
    apps: dict[str, list[str]] = {}
    auth_user_model = "auth.User"
    if package_dirs:
        package_dir = package_dirs[0]
        apps = {
            label: sorted(names)
            for label, names in _recipient_migration_inventory(
                working_dir, package_dir
            ).items()
        }
        from quickscale_devtools.website_migration.project_apps_preflight import (
            _recipient_setting_string,
        )

        auth_user_model = (
            _recipient_setting_string(package_dir, "AUTH_USER_MODEL") or "auth.User"
        )
    return (
        "QS_INVENTORY="
        + json.dumps({"apps": apps, "auth_user_model": auth_user_model})
        + "\n"
    )


def _install_subprocess_stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    on_command=None,
    kwargs_calls: list[dict] | None = None,
    delegate_git: bool = False,
) -> list[tuple[tuple[str, ...], Path]]:
    """Stub subprocess.run and record every verification command.

    ``on_command`` (when given) observes each stubbed command, so a test can
    materialize the artifacts the real command would produce — for example the
    recipient's delta ``makemigrations`` output. Returning an int from the
    observer makes the stubbed command exit with that code. ``kwargs_calls``
    (when given) collects the subprocess kwargs of every non-Docker command.
    ``delegate_git`` runs real ``git`` commands so repository guards exercise
    the actual working tree.
    """
    calls: list[tuple[tuple[str, ...], Path]] = []
    real_run = subprocess.run

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        working_dir = Path(str(cwd)) if cwd is not None else Path.cwd()
        calls.append((command_tuple, working_dir))
        if delegate_git and command_tuple[:1] == ("git",):
            return real_run(command, cwd=cwd, **kwargs)
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        if kwargs_calls is not None:
            kwargs_calls.append(dict(kwargs))
        if "shell" in command_tuple:
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=_loader_inventory_stdout(working_dir),
                stderr="",
            )
        outcome = on_command(command_tuple, working_dir) if on_command else None
        returncode = outcome if isinstance(outcome, int) else 0
        return subprocess.CompletedProcess(
            command_tuple, returncode, stdout="stub stdout", stderr="stub stderr"
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def _add_project_app(project: Path, name: str, *, label: str | None = None) -> None:
    """Write a plausible project-owned Django app into a generated project."""
    app = project / name
    (app / "migrations").mkdir(parents=True)
    (app / "__init__.py").write_text("")
    class_name = "".join(part.title() for part in name.split("_")) + "Config"
    label_line = f'    label = "{label}"\n' if label else ""
    (app / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        f"class {class_name}(AppConfig):\n"
        '    default_auto_field = "django.db.models.BigAutoField"\n'
        f'    name = "{name}"\n'
        f"{label_line}"
    )
    (app / "models.py").write_text(
        "from django.db import models\n"
        "\n"
        "\n"
        f"class {name.title()}(models.Model):\n"
        "    title = models.CharField(max_length=200)\n"
    )
    (app / "views.py").write_text(
        "from django.http import HttpResponse\n"
        "\n"
        "\n"
        f"def {name}_index(request):\n"
        '    return HttpResponse("ok")\n'
    )
    (app / "urls.py").write_text(
        "from django.urls import path\n"
        "\n"
        "from . import views\n"
        "\n"
        "urlpatterns = [\n"
        f'    path("", views.{name}_index, name="{name}-index"),\n'
        "]\n"
    )
    (app / "admin.py").write_text("")
    (app / "migrations" / "0001_initial.py").write_text(
        f'DONOR_MIGRATION_MARKER = "{name}-donor-migration"\n'
    )


def _mount_app_in_package_urls(project: Path, package: str, app_name: str) -> None:
    """Add the app include to the generated package urls after its route list."""
    urls_path = project / package / "urls.py"
    text = urls_path.read_text()
    anchor = f'    path("", include("{package}.urls_modules")),\n]\n'
    assert anchor in text
    include_line = (
        f'\nurlpatterns += [path("api/{app_name}/", include("{app_name}.urls"))]\n'
    )
    urls_path.write_text(text.replace(anchor, anchor + include_line, 1))


def _add_frontend_dependencies(
    project: Path,
    *,
    dependencies: dict[str, str] | None = None,
    dev_dependencies: dict[str, str] | None = None,
) -> None:
    package_json_path = project / "frontend" / "package.json"
    data = json.loads(package_json_path.read_text())
    data.setdefault("dependencies", {}).update(dependencies or {})
    data.setdefault("devDependencies", {}).update(dev_dependencies or {})
    package_json_path.write_text(json.dumps(data, indent=2) + "\n")


def _run_fresh_first(
    monkeypatch: pytest.MonkeyPatch,
    donor: Path,
    recipient: Path,
) -> tuple[WebsiteMigrationReport, list[tuple[tuple[str, ...], Path]]]:
    calls = _install_subprocess_stub(monkeypatch)
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )
    return report, calls


def test_fresh_first_carries_app_and_merges_frontend_dependencies(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _mount_app_in_package_urls(donor, "beta_site", "properties")
    _add_frontend_dependencies(
        donor,
        dependencies={"axios": "^1.7.0", "tailwind-merge": "^9.9.9"},
        dev_dependencies={"left-pad": "^1.3.0"},
    )
    recipient_tailwind_merge = json.loads(
        (recipient / "frontend" / "package.json").read_text()
    )["dependencies"]["tailwind-merge"]
    recipient_wiring = (recipient / "beta_site" / "settings" / "modules.py").read_text()
    donor_manifest = (donor / "frontend" / "package.json").read_text()

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers
    assert report.phase == "fresh-first-executed"

    # The app is copied with its donor migration files byte for byte.
    assert (recipient / "properties" / "models.py").is_file()
    assert (recipient / "properties" / "urls.py").is_file()
    assert (
        recipient / "properties" / "migrations" / "0001_initial.py"
    ).read_bytes() == (
        donor / "properties" / "migrations" / "0001_initial.py"
    ).read_bytes()

    # Registration lands in user-owned settings, not the managed wiring.
    settings_text = (recipient / "beta_site" / "settings" / "base.py").read_text()
    assert '"properties",' in settings_text
    assert (recipient / "beta_site" / "settings" / "modules.py").read_text() == (
        recipient_wiring
    )

    # The donor's URL mount is carried into the recipient.
    urls_text = (recipient / "beta_site" / "urls.py").read_text()
    assert 'path("api/properties/", include("properties.urls"))' in urls_text

    # Migrations generate only the delta onto the carried donor history.
    makemigrations = (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    )
    migrate = ("poetry", "run", "python", "manage.py", "migrate")
    verification_argv = [argv for argv, _cwd in calls]
    verification_cwds = dict(calls)
    assert makemigrations in verification_argv
    assert verification_argv.index(makemigrations) < verification_argv.index(migrate)
    assert verification_cwds[makemigrations] == recipient
    assert len(report.verification_results) == 8
    assert all(result.status == "passed" for result in report.verification_results)

    # Donor-only dependencies merge; the recipient's version wins conflicts.
    merged = json.loads((recipient / "frontend" / "package.json").read_text())
    assert merged["dependencies"]["axios"] == "^1.7.0"
    assert merged["devDependencies"]["left-pad"] == "^1.3.0"
    assert merged["dependencies"]["tailwind-merge"] == recipient_tailwind_merge
    assert report.frontend_dependency_merge is not None
    assert report.frontend_dependency_merge.donor_only == ["axios", "left-pad"]
    assert len(report.frontend_dependency_merge.conflicts) == 1
    assert "tailwind-merge" in report.frontend_dependency_merge.conflicts[0]

    # Classification accepts the app files as project-owned, not unclassified.
    classification = report.donor_file_classification
    assert classification is not None
    assert classification.unclassified == []
    assert "properties/models.py" in classification.project_owned

    # The dry-run-style plan names the app-aware verification command too.
    stack_action = next(
        action
        for action in report.planned_actions
        if action.step == "run-verification-stack"
    )
    assert any(
        "makemigrations properties" in command for command in stack_action.commands
    )

    # The donor stayed read-only.
    assert (donor / "frontend" / "package.json").read_text() == donor_manifest


def test_project_app_urls_are_mounted_when_donor_root_omits_them(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers

    urls_path = recipient / "beta_site" / "urls.py"
    urls_text = urls_path.read_text()
    rebind = (
        'urlpatterns = [path("properties/", include("properties.urls"))] '
        "+ list(urlpatterns)"
    )
    assert rebind in urls_text
    assert urls_text.rstrip().endswith(rebind)
    compile(urls_text, str(urls_path), "exec")


def test_mount_is_runtime_safe_when_urlpatterns_starts_with_catch_all(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A URLconf whose only prior pattern is the catch-all must still mount."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "beta_site" / "urls.py").write_text(
        "from django.urls import include, path, re_path\n"
        "\n"
        'urlpatterns = [re_path(r".*", lambda request: None)]\n'
    )

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers

    urls_path = recipient / "beta_site" / "urls.py"
    namespace: dict[str, object] = {}
    app_module = types.ModuleType("properties.urls")
    app_module.urlpatterns = []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "properties.urls", app_module)
    exec(compile(urls_path.read_text(), str(urls_path), "exec"), namespace)

    urlpatterns = namespace["urlpatterns"]
    assert isinstance(urlpatterns, list)
    first = urlpatterns[0]
    assert getattr(first.pattern, "_route", None) == "properties/"


@pytest.mark.parametrize(
    ("header", "path_expression", "include_expression"),
    [
        ("from django.urls import include, path\n", "path", "include"),
        (
            "from django.urls import (\n    include,\n    path,\n)\n",
            "path",
            "include",
        ),
        (
            "from django.urls import include as inc, path as p\n",
            "p",
            "inc",
        ),
        ("import django.urls\n", "django.urls.path", "django.urls.include"),
        ("import django.urls as du\n", "du.path", "du.include"),
    ],
)
def test_mount_uses_the_url_helpers_the_module_actually_binds(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    header: str,
    path_expression: str,
    include_expression: str,
) -> None:
    """Bare, aliased, qualified, and multiline imports all mount correctly."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "beta_site" / "urls.py").write_text(header + "\nurlpatterns = []\n")

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers

    urls_path = recipient / "beta_site" / "urls.py"
    urls_text = urls_path.read_text()
    assert f"{path_expression}(" in urls_text
    assert f"{include_expression}(" in urls_text

    namespace: dict[str, object] = {}
    app_module = types.ModuleType("properties.urls")
    app_module.urlpatterns = []  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "properties.urls", app_module)
    exec(compile(urls_text, str(urls_path), "exec"), namespace)

    urlpatterns = namespace["urlpatterns"]
    assert isinstance(urlpatterns, list)
    first = urlpatterns[0]
    assert getattr(first.pattern, "_route", None) == "properties/"


def test_project_app_registration_uses_the_app_label_for_migrations(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties", label="props")

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers

    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    settings_text = (recipient / "beta_site" / "settings" / "base.py").read_text()
    assert '"properties",' in settings_text


def test_existing_appconfig_registration_is_not_duplicated(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicit AppConfig entry already registers the app's label."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    settings_text = settings_path.read_text()
    assert settings_text.count('"properties"') == 0
    assert '"properties.apps.PropertiesConfig",' in settings_text


def test_explicit_appconfig_selection_is_preserved(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The donor's selected non-default AppConfig and label are preserved."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class DefaultPropertiesConfig(AppConfig):\n"
        '    default_auto_field = "django.db.models.BigAutoField"\n'
        '    name = "properties"\n'
        "    default = True\n"
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
        "    default = False\n"
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    recipient_settings = recipient / "beta_site" / "settings" / "base.py"
    recipient_text = recipient_settings.read_text()
    assert '"properties.apps.PropertiesConfig",' in recipient_text
    assert '"properties",' not in recipient_text
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv


def test_models_package_only_app_is_detected(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app defined only by a models package is still carried and migrated."""
    donor, recipient = project_pair
    app = donor / "catalog"
    (app / "models").mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (app / "models" / "__init__.py").write_text("from .item import CatalogItem\n")
    (app / "models" / "item.py").write_text(
        "from django.db import models\n"
        "\n"
        "\n"
        "class CatalogItem(models.Model):\n"
        "    title = models.CharField(max_length=200)\n"
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    assert (recipient / "catalog" / "models" / "item.py").is_file()
    settings_text = (recipient / "beta_site" / "settings" / "base.py").read_text()
    assert '"catalog",' in settings_text
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "catalog",
    ) in verification_argv


def test_explicit_appconfig_inherited_label_is_resolved(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A selected config inheriting its label from an in-module base resolves."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class BasePropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
        "    default = False\n"
        "\n"
        "\n"
        "class PropertiesConfig(BasePropertiesConfig):\n"
        "    default = False\n"
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv


def test_unresolvable_selected_appconfig_blocks_before_any_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A selected config whose label comes from an import must fail closed."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from third_party_base import BasePropertiesConfig\n"
        "\n"
        "\n"
        "class PropertiesConfig(BasePropertiesConfig):\n"
        "    pass\n"
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("defined outside this module" in blocker for blocker in report.blockers)


def test_unresolvable_inherited_label_with_direct_name_blocks(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A direct name must not mask a label inherited from an imported base."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from third_party_base import BasePropertiesConfig\n"
        "\n"
        "\n"
        "class PropertiesConfig(BasePropertiesConfig):\n"
        '    name = "properties"\n'
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("defined outside this module" in blocker for blocker in report.blockers)


def test_imported_first_base_blocks_a_later_in_module_label(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An imported earlier base can outrank a later in-module label base."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from third_party_base import BasePropertiesConfig\n"
        "\n"
        "\n"
        "class LabelPropertiesConfig:\n"
        '    label = "props"\n'
        "\n"
        "\n"
        "class PropertiesConfig(BasePropertiesConfig, LabelPropertiesConfig):\n"
        '    name = "properties"\n'
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("defined outside this module" in blocker for blocker in report.blockers)


def test_imported_base_after_an_in_module_label_base_still_blocks(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An imported base anywhere makes an inherited label unprovable."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from third_party_base import BasePropertiesConfig\n"
        "\n"
        "\n"
        "class LabelPropertiesConfig:\n"
        '    label = "props"\n'
        "\n"
        "\n"
        "class PropertiesConfig(LabelPropertiesConfig, BasePropertiesConfig):\n"
        '    name = "properties"\n'
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("defined outside this module" in blocker for blocker in report.blockers)


def test_diamond_base_label_follows_mro_precedence(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later first-base sibling outranks the shared ancestor's label."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class SharedPropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "shared_props"\n'
        "\n"
        "\n"
        "class LeftPropertiesConfig(SharedPropertiesConfig):\n"
        "    pass\n"
        "\n"
        "\n"
        "class RightPropertiesConfig(SharedPropertiesConfig):\n"
        '    label = "props"\n'
        "\n"
        "\n"
        "class PropertiesConfig(LeftPropertiesConfig, RightPropertiesConfig):\n"
        "    pass\n"
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "shared_props",
    ) not in verification_argv


def test_bare_registration_uses_the_default_appconfig(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A bare registration resolves Django's default AppConfig selection."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class LegacyConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "legacy_props"\n'
        "    default = False\n"
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
        "    default = True\n"
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    settings_text = (recipient / "beta_site" / "settings" / "base.py").read_text()
    assert '"properties",' in settings_text
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv


def test_all_disabled_bare_registration_falls_back_to_the_directory_label(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two candidates with default = False are both discarded by Django."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class LegacyConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "legacy_props"\n'
        "    default = False\n"
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
        "    default = False\n"
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) not in verification_argv


def test_candidate_without_an_explicit_default_is_selected(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Django keeps a candidate whose default is absent and discards the rest."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class LegacyConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "legacy_props"\n'
        "    default = False\n"
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "legacy_props",
    ) not in verification_argv


def test_aliased_appconfig_import_is_detected(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A config deriving from an aliased Django AppConfig is still a candidate."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig as DjangoAppConfig\n"
        "\n"
        "\n"
        "class PropertiesConfig(DjangoAppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    ) not in verification_argv


def test_module_aliased_appconfig_import_is_detected(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """``from django import apps as x`` binds x.AppConfig as a candidate base."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django import apps as django_apps\n"
        "\n"
        "\n"
        "class PropertiesConfig(django_apps.AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    ) not in verification_argv


def test_nonliteral_label_declaration_blocks_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A label assigned a name shadows any literal; it must fail closed."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        'LABEL = "props"\n'
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        "    label = LABEL\n"
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("non-literal value" in blocker for blocker in report.blockers)


def test_reassigned_label_uses_the_last_assignment(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later literal assignment wins over an earlier one."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "old_props"\n'
        '    label = "props"\n'
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "old_props",
    ) not in verification_argv


def test_reassigned_nonliteral_label_blocks_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A later non-literal assignment must not fall back to an earlier literal."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        'LABEL = "props"\n'
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "old_props"\n'
        "    label = LABEL\n"
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("non-literal value" in blocker for blocker in report.blockers)


def test_qualified_imported_base_is_not_resolved_as_a_local_class(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """``vendor.BaseConfig`` must not be substituted by a local BaseConfig."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "import vendor\n"
        "\n"
        "\n"
        "class BaseConfig(AppConfig):\n"
        '    label = "local_label"\n'
        "\n"
        "\n"
        "class LaterLabelConfig:\n"
        '    label = "later_label"\n'
        "\n"
        "\n"
        "class PropertiesConfig(vendor.BaseConfig, LaterLabelConfig):\n"
        '    name = "properties"\n'
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "base vendor.BaseConfig is defined outside this module" in blocker
        for blocker in report.blockers
    )


def test_recipient_registration_with_a_different_label_blocks(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A recipient entry selecting another label must block before mutation."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class DefaultPropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "properties"\n'
        "\n"
        "\n"
        "class PropertiesConfig(AppConfig):\n"
        '    name = "properties"\n'
        '    label = "props"\n'
        "    default = False\n"
    )
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_settings.write_text(
        donor_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties.apps.PropertiesConfig",\n    # Add your apps here\n',
        )
    )
    recipient_settings = recipient / "beta_site" / "settings" / "base.py"
    recipient_settings.write_text(
        recipient_settings.read_text().replace(
            "    # Add your apps here\n",
            '    "properties",\n    # Add your apps here\n',
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "differs from the donor's migration label" in blocker
        for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "apps_py",
    [
        (
            "from django.apps import AppConfig\n"
            "\n"
            "\n"
            "class PropertiesConfig(AppConfig):\n"
            '    name = "properties"\n'
            '    label = "props"\n'
            "    default = False\n"
        ),
        (
            "from django.apps import AppConfig\n"
            "\n"
            "\n"
            "class DefaultsMixin:\n"
            "    default = False\n"
            "\n"
            "\n"
            "class PropertiesConfig(DefaultsMixin, AppConfig):\n"
            '    name = "properties"\n'
            '    label = "props"\n'
        ),
    ],
    ids=["direct", "inherited"],
)
def test_singleton_default_false_appconfig_falls_back_to_the_directory_label(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    apps_py: str,
) -> None:
    """Django ignores the only candidate when it sets default = False."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text(apps_py)

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    ) in verification_argv
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "props",
    ) not in verification_argv


def test_models_package_layout_still_regenerates_migrations(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    app = donor / "properties"
    (app / "models.py").unlink()
    (app / "models").mkdir()
    (app / "models" / "__init__.py").write_text("from .property import Property\n")
    (app / "models" / "property.py").write_text(
        "from django.db import models\n"
        "\n"
        "\n"
        "class Property(models.Model):\n"
        "    title = models.CharField(max_length=200)\n"
    )

    report, calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers
    verification_argv = [argv for argv, _cwd in calls]
    assert (
        "poetry",
        "run",
        "python",
        "manage.py",
        "makemigrations",
        "properties",
    ) in verification_argv


def test_app_artifacts_are_never_copied_but_donor_migrations_are_carried(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    app = donor / "properties"
    (app / ".env").write_text("SECRET=donor\n")
    (app / ".git").mkdir()
    (app / ".git" / "config").write_text("[core]\n")
    (app / "node_modules").mkdir()
    (app / "node_modules" / "pkg.js").write_text("module.exports = 1;\n")

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)
    assert report.status == "ready", report.blockers

    copied_app = recipient / "properties"
    assert copied_app.is_dir()
    assert not (copied_app / ".env").exists()
    assert not (copied_app / ".git").exists()
    assert not (copied_app / "node_modules").exists()
    assert (copied_app / "migrations" / "0001_initial.py").read_bytes() == (
        app / "migrations" / "0001_initial.py"
    ).read_bytes()


def test_invalid_donor_manifest_blocks_before_any_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    (donor / "frontend" / "package.json").write_text("{not json\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "frontend" in blocker.lower() and "json" in blocker.lower()
        for blocker in report.blockers
    )


def test_malformed_app_python_blocks_before_any_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text("class Invalid(:\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("apps.py" in blocker for blocker in report.blockers)
    assert not (recipient / "properties").exists()


def test_excluded_artifact_python_does_not_block_the_preflight(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Python inside a never-carried artifact tree must not fail validation."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    legacy_dir = donor / "properties" / "node_modules" / "old-gyp"
    legacy_dir.mkdir(parents=True)
    (legacy_dir / "legacy.py").write_text('print "legacy build tooling"\n')

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    assert not (recipient / "properties" / "node_modules").exists()


def _migration_dependency_edges(path: Path) -> list[tuple[str, str]]:
    """Return the literal dependency edges declared by a migration file."""
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(target, ast.Name) and target.id == "dependencies"
            for target in node.targets
        ):
            continue
        if not isinstance(node.value, (ast.List, ast.Tuple)):
            return []
        return [
            (element.elts[0].value, element.elts[1].value)
            for element in node.value.elts
            if isinstance(element, (ast.Tuple, ast.List))
            and len(element.elts) == 2
            and isinstance(element.elts[0], ast.Constant)
            and isinstance(element.elts[1], ast.Constant)
        ]
    return []


def _migration_text(
    *,
    dependencies: str = "[]",
    operations: str = "operations = []",
    prefix: str = "",
) -> str:
    """Render one donor migration module with the given dependency expression."""
    header = prefix.rstrip("\n") + "\n\n\n" if prefix else ""
    return (
        "from django.db import migrations\n"
        "\n"
        f"{header}"
        "class Migration(migrations.Migration):\n"
        f"    dependencies = {dependencies}\n"
        f"    {operations}\n"
    )


def _write_migrations(app_dir: Path, files: dict[str, str]) -> None:
    """Write donor migration files into an app's migrations directory."""
    migrations_dir = app_dir / "migrations"
    migrations_dir.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (migrations_dir / name).write_text(text)


def _write_bap_shape_migrations(app_dir: Path) -> dict[str, str]:
    """Write the donor history shape: module-rooted initial, RunPython, a field."""
    files = {
        "0001_initial.py": _migration_text(
            dependencies='[("auth", "0001_initial")]',
            operations=(
                "operations = [\n"
                "        migrations.CreateModel(\n"
                '            name="Property",\n'
                "            fields=[\n"
                '                ("id", models.BigAutoField(primary_key=True)),\n'
                '                ("slug", models.CharField(max_length=200)),\n'
                "            ],\n"
                "        ),\n"
                "    ]"
            ),
            prefix="from django.db import models\n",
        ),
        "0002_backfill.py": _migration_text(
            dependencies='[("properties", "0001_initial")]',
            operations="operations = [migrations.RunPython(backfill)]",
            prefix="def backfill(apps, schema_editor):\n    pass\n",
        ),
        "0003_slug_history.py": _migration_text(
            dependencies='[("properties", "0002_backfill")]',
            operations=(
                "operations = [\n"
                "        migrations.AddField(\n"
                '            model_name="property",\n'
                '            name="slug_history",\n'
                "            field=models.CharField(max_length=200, null=True),\n"
                "        ),\n"
                "    ]"
            ),
            prefix="from django.db import models\n",
        ),
    }
    _write_migrations(app_dir, files)
    return files


def _migration_file_bytes(app_dir: Path) -> dict[str, bytes]:
    """Return an app's migration files by name and bytes."""
    return {
        path.name: path.read_bytes()
        for path in sorted((app_dir / "migrations").glob("*.py"))
    }


def _materialize_delta_migration(
    app_name: str,
    *,
    delta_name: str,
    dependencies: str,
    observed: list | None = None,
):
    """Return a stub observer that writes the makemigrations delta migration.

    The observer records the migration file names present at the
    makemigrations and migrate commands, proving the donor files are carried
    before makemigrations and the delta lands between the two commands.
    """

    def observe(command: tuple[str, ...], working_dir: Path) -> None:
        migrations_dir = working_dir / app_name / "migrations"
        present = (
            sorted(path.name for path in migrations_dir.glob("*.py"))
            if migrations_dir.is_dir()
            else []
        )
        if "makemigrations" in command:
            if observed is not None:
                observed.append(("makemigrations", present))
            migrations_dir.mkdir(parents=True, exist_ok=True)
            (migrations_dir / "__init__.py").write_text("")
            (migrations_dir / delta_name).write_text(
                _migration_text(dependencies=dependencies)
            )
        elif "migrate" in command and observed is not None:
            observed.append(("migrate", present))

    return observe


def test_donor_migrations_are_carried_byte_for_byte_and_makemigrations_adds_only_a_delta(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Donor history lands before makemigrations; only the delta is generated."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    donor_files = _write_bap_shape_migrations(donor / "properties")
    observed: list = []
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
            observed=observed,
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    recipient_migrations = _migration_file_bytes(recipient / "properties")
    for name, text in donor_files.items():
        assert recipient_migrations[name] == text.encode()
    assert set(recipient_migrations) == {*donor_files, "0004_auto.py", "__init__.py"}
    assert not [name for name in recipient_migrations if "_carried_" in name]
    assert _migration_dependency_edges(
        recipient / "properties" / "migrations" / "0004_auto.py"
    ) == [("properties", "0003_slug_history")]
    assert observed[0][0] == "makemigrations"
    assert set(observed[0][1]) == {*donor_files}
    assert observed[1][0] == "migrate"
    assert "0004_auto.py" in observed[1][1]
    copy_step = next(
        step
        for step in report.completed_steps
        if step.step == "copy-project-owned-apps"
    )
    assert "0003_slug_history.py" in copy_step.detail
    prompt = (recipient / "MIGRATION_PROMPT.md").read_text()
    assert "Carried donor migrations:" in prompt
    assert "0002_backfill.py" in prompt
    planned_copy = next(
        action
        for action in report.planned_actions
        if action.step == "copy-project-owned-apps"
    )
    assert any(
        "Donor migration carry: properties: carried donor migrations" in command
        and "0003_slug_history.py" in command
        for command in planned_copy.commands
    )


def test_app_without_donor_migrations_still_regenerates_its_initial_migration(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An app with no donor migration files keeps recipient-local generation."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    shutil.rmtree(donor / "properties" / "migrations")
    observed: list = []
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0001_initial.py",
            dependencies="[]",
            observed=observed,
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()
    assert observed[0][1] == []
    copy_step = next(
        step
        for step in report.completed_steps
        if step.step == "copy-project-owned-apps"
    )
    assert "no donor migrations (regenerated)" in copy_step.detail


def test_dynamic_operations_declaration_is_carried_byte_for_byte(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Byte-carried migrations execute the donor's own operations code as-is."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    text = _migration_text(
        dependencies='[("auth", "0001_initial")]',
        operations="operations = build_operations()",
        prefix=(
            "def wrap(function):\n"
            "    return function\n"
            "\n"
            "\n"
            "@wrap\n"
            "def decorated(apps, schema_editor):\n"
            "    pass\n"
            "\n"
            "\n"
            "def build_operations():\n"
            "    return [migrations.RunPython(decorated)]\n"
        ),
    )
    _write_migrations(donor / "properties", {"0001_initial.py": text})
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert (
        recipient / "properties" / "migrations" / "0001_initial.py"
    ).read_bytes() == text.encode()


def test_uncompilable_donor_migration_blocks_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A donor migration that does not compile fails donor-only preflight."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "migrations" / "0001_initial.py").write_text(
        "class Migration(:\n"
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("0001_initial.py" in blocker for blocker in report.blockers)


@pytest.mark.parametrize(
    ("dependencies", "prefix"),
    [
        ("[DEPENDENCIES]", "DEPENDENCIES = []\n"),
        ('[("properties", f"{1}_initial")]', ""),
        (
            "[current_dependency()]",
            'def current_dependency():\n    return ("properties", "0001_initial")\n',
        ),
        ("[*BASE]", 'BASE = [("properties", "0001_initial")]\n'),
    ],
    ids=["name", "fstring", "call", "starred"],
)
def test_unsupported_dynamic_dependency_forms_block_before_mutation(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    dependencies: str,
    prefix: str,
) -> None:
    """Dependency forms classification cannot cover refuse donor-only preflight."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {"0001_initial.py": _migration_text(dependencies=dependencies, prefix=prefix)},
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "dependencies cannot be resolved statically" in blocker
        for blocker in report.blockers
    )
    assert not (recipient / "properties").exists()


def test_unresolved_recipient_bound_edge_refuses_before_makemigrations(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Donor classification defers resolution; execution refuses the missing target."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies='[("missing_app", "0001_initial")]'
            )
        },
    )
    assert _donor_project_app_failures(donor, "beta_site") == []
    calls = _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]
    assert any(
        "does not resolve in the recipient migration inventory" in blocker
        for blocker in report.blockers
    )
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()


def _append_auth_user_model(project: Path, value: str) -> None:
    """Append a literal AUTH_USER_MODEL assignment to a project's base settings."""
    settings_path = project / "beta_site" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text() + f'\nAUTH_USER_MODEL = "{value}"\n'
    )


def test_swappable_dependency_resolves_to_the_recipient_user_model_app(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A swappable edge carried through the recipient's configured user app."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies="[migrations.swappable_dependency(settings.AUTH_USER_MODEL)]",
                prefix="from django.conf import settings\n",
            )
        },
    )
    for project in (donor, recipient):
        _append_auth_user_model(project, "auth.User")
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()


def test_non_auth_swappable_setting_resolves_despite_the_loader_user_model_override(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loader override governs AUTH_USER_MODEL only, not other settings."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies=(
                    "[migrations.swappable_dependency(settings.BILLING_USER_MODEL)]"
                ),
                prefix="from django.conf import settings\n",
            )
        },
    )
    recipient_settings = recipient / "beta_site" / "settings" / "base.py"
    recipient_settings.write_text(
        recipient_settings.read_text() + '\nBILLING_USER_MODEL = "auth.User"\n'
    )
    delta_observer = _materialize_delta_migration(
        "properties",
        delta_name="0002_auto.py",
        dependencies='[("properties", "0001_initial")]',
    )
    loader_calls: list = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        working_dir = Path(str(cwd)) if cwd is not None else Path.cwd()
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        if "shell" in command_tuple:
            loader_calls.append(command_tuple)
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=(
                    'QS_INVENTORY={"apps": {"auth": ["0001_initial"], '
                    '"properties": ["0001_initial"]}, '
                    '"auth_user_model": "missing_user.User", '
                    '"dotted_settings": {"BILLING_USER_MODEL": "auth.User"}}\n'
                ),
                stderr="",
            )
        delta_observer(command_tuple, working_dir)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="stub stdout", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert loader_calls
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()


@pytest.mark.parametrize(
    "dotted_settings",
    [{"BILLING_USER_MODEL": "auth.User"}, {}],
    ids=["active-setting-wins", "absent-setting-refuses"],
)
def test_non_auth_swappable_resolves_from_active_settings_only(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    dotted_settings: dict,
) -> None:
    """Inactive settings files never veto the loader's active verdict."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies=(
                    "[migrations.swappable_dependency(settings.BILLING_USER_MODEL)]"
                ),
                prefix="from django.conf import settings\n",
            )
        },
    )
    recipient_base = recipient / "beta_site" / "settings" / "base.py"
    recipient_base.write_text(
        recipient_base.read_text() + '\nBILLING_USER_MODEL = "auth.User"\n'
    )
    recipient_production = recipient / "beta_site" / "settings" / "production.py"
    recipient_production.write_text(
        recipient_production.read_text()
        + '\nBILLING_USER_MODEL = "remote_users.User"\n'
    )
    shell_stdout = (
        'QS_INVENTORY={"apps": {"auth": ["0001_initial"], '
        '"properties": ["0001_initial"]}, '
        '"auth_user_model": "auth.User", '
        f'"dotted_settings": {json.dumps(dotted_settings)}}}\n'
    )
    calls = _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command, 0, stdout=shell_stdout, stderr=""
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    if dotted_settings:
        assert report.status == "ready", report.blockers
    else:
        assert report.status == "blocked"
        assert any(
            "swappable_dependency(settings.BILLING_USER_MODEL)" in blocker
            and "not installed in the recipient" in blocker
            for blocker in report.blockers
        )
        assert not any("makemigrations" in argv for argv, _cwd in calls)


def test_loader_verdict_survives_a_static_discovery_failure(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An inactive dotted registration that static discovery cannot import
    must not abort the active loader verdict on the manual route, where the
    donor production settings (carrying the registration) survive replay."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies=(
                    "[migrations.swappable_dependency(settings.BILLING_USER_MODEL)]"
                ),
                prefix="from django.conf import settings\n",
            )
        },
    )
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    _register_project_apps(
        types.SimpleNamespace(
            changed_files=[], donor=donor_snap, recipient=recipient_snap
        )
    )
    recipient_base = recipient / "beta_site" / "settings" / "base.py"
    recipient_base.write_text(
        recipient_base.read_text() + '\nBILLING_USER_MODEL = "auth.User"\n'
    )
    donor_production = donor / "beta_site" / "settings" / "production.py"
    donor_production.write_text(
        donor_production.read_text()
        + '\nBILLING_USER_MODEL = "remote_users.User"\n'
        + 'INSTALLED_APPS += ["production_provider.apps.Config"]\n'
    )

    def fail_static_discovery(*args, **kwargs):
        raise AssertionError("static inventory discovery must not run")

    import quickscale_devtools.website_migration.project_apps_preflight as preflight_module

    monkeypatch.setattr(
        preflight_module, "_recipient_migration_inventory", fail_static_discovery
    )
    _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command,
            0,
            stdout=(
                'QS_INVENTORY={"apps": {"auth": ["0001_initial"], '
                '"properties": ["0001_initial"]}, '
                '"auth_user_model": "auth.User", '
                '"dotted_settings": {"BILLING_USER_MODEL": "auth.User"}}\n'
            ),
            stderr="",
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers


@pytest.mark.parametrize("pseudo_name", ["__first__", "__latest__"])
def test_first_and_latest_literal_edges_resolve_in_the_loader_inventory(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    pseudo_name: str,
) -> None:
    """Django pseudo-name edges resolve against a non-empty loader inventory."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies=f'[("auth", "{pseudo_name}")]'
            )
        },
    )
    _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command,
            0,
            stdout=(
                'QS_INVENTORY={"apps": {"auth": ["0001_initial"], '
                '"properties": ["0001_initial"]}, '
                '"auth_user_model": "auth.User", '
                '"dotted_settings": {"AUTH_USER_MODEL": "auth.User"}}\n'
            ),
            stderr="",
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers


def test_history_free_manual_continuation_skips_static_discovery(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """No carried history: no inventory discovery runs, even with an
    unimportable inactive registration surviving replay into the recipient."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    shutil.rmtree(donor / "properties" / "migrations")
    donor_production = donor / "beta_site" / "settings" / "production.py"
    donor_production.write_text(
        donor_production.read_text()
        + '\nINSTALLED_APPS += ["exploding_provider.apps.Config"]\n'
    )
    exploding = tmp_path / "exploding_provider"
    exploding.mkdir()
    (exploding / "__init__.py").write_text(
        "raise RuntimeError('exploding_provider cannot be imported')\n"
    )
    monkeypatch.setenv(
        "PYTHONPATH", f"{tmp_path}{os.pathsep}{os.environ.get('PYTHONPATH', '')}"
    )
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )

    def fail_static_discovery(*args, **kwargs):
        raise AssertionError("static inventory discovery must not run")

    import quickscale_devtools.website_migration.project_apps_preflight as preflight_module

    monkeypatch.setattr(
        preflight_module, "_recipient_migration_inventory", fail_static_discovery
    )
    calls = _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0001_initial.py",
            dependencies="[]",
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert not any("shell" in argv for argv, _cwd in calls)
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()
    argv_list = [argv for argv, _cwd in calls]
    makemigrations_at = [
        index for index, argv in enumerate(argv_list) if "makemigrations" in argv
    ]
    check_at = [index for index, argv in enumerate(argv_list) if "--check" in argv]
    migrate_at = argv_list.index(("poetry", "run", "python", "manage.py", "migrate"))
    assert makemigrations_at and check_at
    assert makemigrations_at[0] < check_at[0] < migrate_at


def test_real_loader_resolves_first_and_latest_literal_edges(tmp_path: Path) -> None:
    """The shipped loader script validates each written edge in real Django."""
    import json as json_module

    from quickscale_devtools.website_migration import (
        _recipient_bound_migration_failures,
    )
    from quickscale_devtools.website_migration.execution_verification import (
        _RECIPIENT_INVENTORY_SCRIPT,
    )

    root = tmp_path / "mini-project"
    root.mkdir()
    _write_minimal_django_project(
        root, models_body="    slug = models.CharField(max_length=200)\n"
    )
    mini_settings = root / "mini_settings.py"
    mini_settings.write_text(
        mini_settings.read_text().replace(
            "'django.contrib.contenttypes', 'properties'",
            "'django.contrib.contenttypes', 'django.contrib.auth', 'properties'",
        )
    )
    report_like = types.SimpleNamespace(
        donor=types.SimpleNamespace(
            path=root,
            project_apps=("properties",),
            identity=types.SimpleNamespace(package="mini"),
        ),
        recipient=types.SimpleNamespace(path=root, package_dir=root),
    )
    donor_migration = root / "properties" / "migrations" / "0001_initial.py"
    for pseudo_name, resolves in [
        ("__first__", True),
        ("__latest__", True),
        ("9999_missing", False),
    ]:
        donor_migration.write_text(
            _migration_text(dependencies=f'[("auth", "{pseudo_name}")]')
        )
        result = subprocess.run(
            [
                sys.executable,
                "manage.py",
                "shell",
                "-c",
                _RECIPIENT_INVENTORY_SCRIPT,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
        )
        combined = result.stdout + result.stderr
        if resolves:
            assert result.returncode == 0, (pseudo_name, combined)
            inventory_line = next(
                line
                for line in result.stdout.splitlines()
                if line.startswith("QS_INVENTORY=")
            )
            payload = json_module.loads(inventory_line.removeprefix("QS_INVENTORY="))
            inventory = {label: set(names) for label, names in payload["apps"].items()}
            assert "0001_initial" in inventory["auth"]
            failures = _recipient_bound_migration_failures(
                report_like,
                inventory_override=inventory,
                auth_user_model_override="auth.User",
                swappable_settings_override={},
            )
            assert failures == [], (pseudo_name, failures)
        else:
            # The real loader graph itself refuses the missing target; a
            # disk-only enumeration would wrongly succeed here.
            assert result.returncode != 0, (pseudo_name, combined)
            assert "9999_missing" in combined


def test_swappable_dependency_refuses_when_its_target_app_is_absent(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Donor classification defers; the unresolved swappable edge refuses at execution."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies="[migrations.swappable_dependency(settings.AUTH_USER_MODEL)]",
                prefix="from django.conf import settings\n",
            )
        },
    )
    for project in (donor, recipient):
        _append_auth_user_model(project, "missing_user.User")
    assert _donor_project_app_failures(donor, "beta_site") == []
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert any(
        "swappable_dependency(settings.AUTH_USER_MODEL)" in blocker
        and "not installed in the recipient" in blocker
        for blocker in report.blockers
    )


def test_model_less_app_with_donor_migrations_blocks_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A migration-only app has nothing a delta can be generated against."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    (donor / "properties" / "models.py").unlink()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "declares migrations but no models" in blocker for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "models_form",
    ["docstring_models_py", "empty_models_package"],
    ids=["docstring-models-py", "empty-models-package"],
)
def test_non_model_models_source_blocks_as_model_less(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    models_form: str,
) -> None:
    """A models file with no Model subclass declares no models."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    if models_form == "docstring_models_py":
        (donor / "properties" / "models.py").write_text(
            '"""Models module without any model class."""\n'
        )
    else:
        (donor / "properties" / "models.py").unlink()
        models_package = donor / "properties" / "models"
        models_package.mkdir()
        (models_package / "__init__.py").write_text(
            '"""Models package without any model class."""\n'
        )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "declares migrations but no models" in blocker for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "models_form",
    ["abstract_user_model", "reexported_model", "nested_models_package"],
    ids=["abstract-user", "reexported", "nested-package"],
)
def test_model_detection_covers_abstract_and_indirect_model_sources(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    models_form: str,
) -> None:
    """Abstract-user bases, re-exports, and nested models packages are models."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    app_dir = donor / "properties"
    if models_form == "abstract_user_model":
        (app_dir / "models.py").write_text(
            "from django.contrib.auth.models import AbstractUser\n"
            "\n"
            "\n"
            "class Property(AbstractUser):\n"
            "    pass\n"
        )
    elif models_form == "reexported_model":
        (app_dir / "models.py").write_text("from .impl import Property\n")
        (app_dir / "impl.py").write_text(
            "from django.db import models\n"
            "\n"
            "\n"
            "class Property(models.Model):\n"
            "    title = models.CharField(max_length=200)\n"
        )
    else:
        (app_dir / "models.py").unlink()
        nested = app_dir / "models" / "sub"
        nested.mkdir(parents=True)
        (app_dir / "models" / "__init__.py").write_text("")
        (nested / "__init__.py").write_text("")
        (nested / "item.py").write_text(
            "from django.db import models\n"
            "\n"
            "\n"
            "class Property(models.Model):\n"
            "    title = models.CharField(max_length=200)\n"
        )
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0002_auto.py",
            dependencies='[("properties", "0001_initial")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert (
        recipient / "properties" / "migrations" / "0001_initial.py"
    ).read_bytes() == (app_dir / "migrations" / "0001_initial.py").read_bytes()


def test_nested_dynamic_dependencies_block_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dependencies assignment nested in class-body control flow fails closed."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": (
                "from django.db import migrations\n"
                "\n"
                "\n"
                "class Migration(migrations.Migration):\n"
                "    dependencies = []\n"
                "    if True:\n"
                "        dependencies = [('properties', '0000_missing')]\n"
                "    operations = []\n"
            )
        },
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "dependencies cannot be resolved statically" in blocker
        for blocker in report.blockers
    )


def test_recipient_inventory_includes_kit_apps_from_generated_settings(
    project_pair: tuple[Path, Path],
) -> None:
    """The starred KIT_APPS composition contributes its installed apps."""
    _donor, recipient = project_pair

    inventory = _recipient_migration_inventory(recipient, recipient / "beta_site")

    assert "quickscale_ui" in inventory


def test_unregistered_on_disk_module_edge_refuses_before_makemigrations(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An on-disk but uninstalled module package never resolves an edge."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies='[("quickscale_orgs", "0001_initial")]'
            )
        },
    )
    orgs_package = recipient / "modules" / "orgs" / "src" / "quickscale_orgs"
    (orgs_package / "migrations").mkdir(parents=True)
    (orgs_package / "__init__.py").write_text("")
    (orgs_package / "apps.py").write_text(
        "from django.apps import AppConfig\n"
        "\n"
        "\n"
        "class OrgsConfig(AppConfig):\n"
        '    name = "quickscale_orgs"\n'
        '    label = "quickscale_orgs"\n'
    )
    (orgs_package / "migrations" / "__init__.py").write_text("")
    (orgs_package / "migrations" / "0001_initial.py").write_text(_migration_text())
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("quickscale_orgs" in blocker for blocker in report.blockers)
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in argv_list


def test_module_settings_auth_user_model_governs_swappable_resolution(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A MODULE_SETTINGS user model refuses when its app is absent in the recipient."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies="[migrations.swappable_dependency(settings.AUTH_USER_MODEL)]",
                prefix="from django.conf import settings\n",
            )
        },
    )
    modules_settings = recipient / "beta_site" / "settings" / "modules.py"
    modules_settings.write_text(
        modules_settings.read_text()
        + '\nMODULE_SETTINGS = {"AUTH_USER_MODEL": "missing_user.User"}\n'
    )
    assert _donor_project_app_failures(donor, "beta_site") == []
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any("missing_user" in blocker for blocker in report.blockers)
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)


def test_loader_inventory_resolves_an_edge_the_static_inventory_misses(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipient-environment loader graph is authoritative for missed edges."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies='[("missing_app", "0001_initial")]'
            )
        },
    )
    observed: list = []
    delta_observer = _materialize_delta_migration(
        "properties",
        delta_name="0002_auto.py",
        dependencies='[("properties", "0001_initial")]',
        observed=observed,
    )
    loader_calls: list = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        working_dir = Path(str(cwd)) if cwd is not None else Path.cwd()
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        if "shell" in command_tuple:
            loader_calls.append(command_tuple)
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=(
                    'QS_INVENTORY={"apps": {"missing_app": ["0001_initial"], '
                    '"properties": ["0001_initial"]}, '
                    '"auth_user_model": "auth.User"}\n'
                ),
                stderr="",
            )
        delta_observer(command_tuple, working_dir)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="stub stdout", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert loader_calls
    assert observed[0][0] == "makemigrations"


def _install_loader_stub(
    monkeypatch: pytest.MonkeyPatch,
    *,
    shell_result,
    on_command=None,
) -> list[tuple[tuple[str, ...], Path]]:
    """Stub subprocess.run with a fixed recipient-loader shell outcome."""
    calls: list[tuple[tuple[str, ...], Path]] = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        working_dir = Path(str(cwd)) if cwd is not None else Path.cwd()
        calls.append((command_tuple, working_dir))
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        if "shell" in command_tuple:
            return shell_result(command_tuple)
        if on_command is not None:
            on_command(command_tuple, working_dir)
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="stub stdout", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)
    return calls


def test_recipient_loader_failure_refuses_instead_of_static_fallback(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed active-graph load refuses before generation, static pass aside."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    calls = _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr="NodeNotFoundError: migration properties.0001_initial "
            "depends on missing node",
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "recipient migration loader failed" in blocker for blocker in report.blockers
    )
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in argv_list


def test_carried_donor_nodes_absent_from_loader_inventory_refuse(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Edges resolving is not enough: the loader must see the carried nodes."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    calls = _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command,
            0,
            stdout=(
                'QS_INVENTORY={"apps": {"auth": ["0001_initial"]}, '
                '"auth_user_model": "auth.User"}\n'
            ),
            stderr="",
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "absent from the recipient inventory for app 'properties'" in blocker
        for blocker in report.blockers
    )
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in argv_list


def test_makemigrations_failure_blocks_before_migrate_with_manual_reason(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A fail-closed makemigrations refusal names the manual decision and stops."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")

    def fail_makemigrations(command, working_dir):
        if "makemigrations" in command:
            return 1
        return None

    calls = _install_subprocess_stub(monkeypatch, on_command=fail_makemigrations)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "stdin closed" in blocker and "manual decision" in blocker
        for blocker in report.blockers
    )
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_makemigrations_runs_with_closed_stdin_and_the_promotion_lock_fd(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The loader and makemigrations children get DEVNULL stdin and the inherited lock."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    kwargs_calls: list[dict] = []
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
        kwargs_calls=kwargs_calls,
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    assert kwargs_calls
    # The recipient-inventory loader and makemigrations are the two
    # fail-closed children: both get DEVNULL stdin and the inherited lock.
    closed_stdin_kwargs = [
        kwargs for kwargs in kwargs_calls if kwargs.get("stdin") is not None
    ]
    assert len(closed_stdin_kwargs) == 2
    assert all(kwargs["stdin"] == subprocess.DEVNULL for kwargs in closed_stdin_kwargs)
    for kwargs in closed_stdin_kwargs:
        pass_fds = kwargs.get("pass_fds")
        assert isinstance(pass_fds, tuple) and len(pass_fds) == 1
        assert isinstance(pass_fds[0], int)
    assert sum("pass_fds" in kwargs for kwargs in kwargs_calls) == 2


def test_ledger_fixture_donor_carries_app_tokens_module_edit_and_pre_facade_settings(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """One fixture donor covers the carry, the port, classification, and rewrite."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0002_backfill.py": _migration_text(
                dependencies='[("properties", "0001_initial")]',
                operations="operations = [migrations.RunPython(backfill)]",
                prefix="def backfill(apps, schema_editor):\n    pass\n",
            )
        },
    )
    (donor / "beta_site" / "settings" / "production.py").write_text(
        '"""Pre-facade donor production settings."""\n'
        "import dj_database_url\n"
        "from decouple import config\n"
        "\n"
        'database_url = config("DATABASE_URL", default=None)\n'
        'DATABASES = {"default": dj_database_url.parse(database_url)}\n'
        '_allow_local_media = config("QS_ALLOW_LOCAL_MEDIA", default=False, cast=bool)\n'
        "\n"
        'CUSTOM_SITE_SETTING = "donor-kept"\n'
    )
    tokens_path = donor / "frontend" / "design" / "tokens.css"
    tokens_path.write_text(
        tokens_path.read_text() + "\n:root { --donor-brand: gold; }\n"
    )
    module_edit = donor / "modules" / "auth" / "donor_note.py"
    module_edit.parent.mkdir(parents=True)
    module_edit.write_text("DONOR_MODULE_EDIT = True\n")

    observed: list = []
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0003_auto.py",
            dependencies='[("properties", "0002_backfill")]',
            observed=observed,
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    rewritten = (recipient / "beta_site" / "settings" / "production.py").read_text()
    assert "resolve_runtime_database_url(" in rewritten
    assert 'CUSTOM_SITE_SETTING = "donor-kept"' in rewritten
    for name in ("0001_initial.py", "0002_backfill.py"):
        assert (recipient / "properties" / "migrations" / name).read_bytes() == (
            donor / "properties" / "migrations" / name
        ).read_bytes()
    assert (recipient / "properties" / "migrations" / "0003_auto.py").is_file()
    assert (
        "--donor-brand: gold"
        in (recipient / "frontend" / "design" / "tokens.css").read_text()
    )
    classification = report.donor_file_classification
    assert classification is not None
    assert classification.unclassified == []
    assert "modules/auth/donor_note.py" in classification.module_edited
    assert observed[0] == ("makemigrations", ["0001_initial.py", "0002_backfill.py"])
    assert observed[1][0] == "migrate"
    assert "0003_auto.py" in observed[1][1]
    actions = {action.action: action for action in report.pending_manual_actions}
    module_action = actions["triage-module-divergences"]
    assert module_action.paths == ["modules/auth/donor_note.py"]
    assert module_action.rule
    prompt = (recipient / "MIGRATION_PROMPT.md").read_text()
    assert "Carried donor migrations:" in prompt
    assert "0002_backfill.py" in prompt
    assert "`triage-module-divergences`" in prompt
    assert "modules/auth/donor_note.py" in prompt


def test_multiple_donor_migrations_keep_names_dependencies_and_leaf(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every donor migration file keeps its name and edges; one delta extends the leaf."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(),
            "0002_first.py": _migration_text(
                dependencies='[("properties", "0001_initial")]',
                operations="operations = [migrations.RunPython(first)]",
                prefix="def first(apps, schema_editor):\n    pass\n",
            ),
            "0003_second.py": _migration_text(
                dependencies='[("properties", "0002_first")]',
                operations="operations = [migrations.RunPython(second)]",
                prefix="def second(apps, schema_editor):\n    pass\n",
            ),
        },
    )
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_second")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "ready", report.blockers
    for name in ("0001_initial.py", "0002_first.py", "0003_second.py"):
        assert (recipient / "properties" / "migrations" / name).read_bytes() == (
            donor / "properties" / "migrations" / name
        ).read_bytes()

    graph = MigrationGraph()
    migration_paths = sorted(
        path
        for path in (recipient / "properties" / "migrations").glob("*.py")
        if path.name != "__init__.py"
    )
    for path in migration_paths:
        graph.add_node(("properties", path.stem), None)
    for path in migration_paths:
        for app_label, dependency_name in _migration_dependency_edges(path):
            graph.add_dependency(
                None,
                ("properties", path.stem),
                (app_label, dependency_name),
            )
    assert graph.leaf_nodes() == [("properties", "0004_auto")]


def test_interrupted_copy_retries_to_byte_identical_carry_with_one_delta(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kill during donor copy runs no migrate; the retry recopies wholesale."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    real_copytree = shutil.copytree
    failed = {"done": False}

    def flaky_copytree(source, destination, *args, **kwargs):
        result = real_copytree(source, destination, *args, **kwargs)
        if Path(source).name == "properties" and not failed["done"]:
            failed["done"] = True
            (Path(destination) / "migrations" / "0002_backfill.py").write_text(
                "PARTIAL"
            )
            raise RuntimeError("simulated kill during donor copy")
        return result

    monkeypatch.setattr(shutil, "copytree", flaky_copytree)
    observed: list = []
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
            observed=observed,
        ),
    )
    inputs = WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)

    report = run_website_migration(inputs)

    assert report.status == "blocked"
    assert observed == []
    assert (
        recipient / "properties" / "migrations" / "0002_backfill.py"
    ).read_text() == ("PARTIAL")

    report = run_website_migration(inputs)

    assert report.status == "ready", report.blockers
    for name, data in _migration_file_bytes(donor / "properties").items():
        assert _migration_file_bytes(recipient / "properties")[name] == data
    extras = (
        set(_migration_file_bytes(recipient / "properties"))
        - set(_migration_file_bytes(donor / "properties"))
        - {"__init__.py"}
    )
    assert extras == {"0004_auto.py"}
    assert (
        _project_app_migration_completeness_failures(
            donor / "properties",
            recipient / "properties",
            label="properties",
            allowed_delta="0004_auto.py",
        )
        == []
    )


def test_interruption_after_delta_leaves_no_migrate_and_retry_recarries_wholesale(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kill after the delta was written discards it with the copied tree."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    attempts = {"count": 0}
    migrate_seen: list = []

    def killer(command, working_dir):
        if "makemigrations" in command:
            attempts["count"] += 1
            migrations_dir = working_dir / "properties" / "migrations"
            migrations_dir.mkdir(parents=True, exist_ok=True)
            (migrations_dir / "__init__.py").write_text("")
            name = (
                "0004_first_attempt.py"
                if attempts["count"] == 1
                else "0004_second_attempt.py"
            )
            (migrations_dir / name).write_text(
                _migration_text(dependencies='[("properties", "0003_slug_history")]')
            )
            if attempts["count"] == 1:
                raise RuntimeError("simulated kill after delta written")
        elif "migrate" in command:
            migrate_seen.append(command)

    _install_subprocess_stub(monkeypatch, on_command=killer)
    inputs = WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)

    report = run_website_migration(inputs)

    assert report.status == "blocked"
    assert migrate_seen == []
    assert (recipient / "properties" / "migrations" / "0004_first_attempt.py").is_file()

    report = run_website_migration(inputs)

    assert report.status == "ready", report.blockers
    assert migrate_seen
    recipient_names = set(_migration_file_bytes(recipient / "properties"))
    assert "0004_first_attempt.py" not in recipient_names
    assert "0004_second_attempt.py" in recipient_names
    extras = (
        recipient_names
        - set(_migration_file_bytes(donor / "properties"))
        - {"__init__.py"}
    )
    assert extras == {"0004_second_attempt.py"}


def test_parent_kill_writer_holds_the_promotion_lock_until_it_exits(
    project_pair: tuple[Path, Path],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A surviving makemigrations writer blocks the public manual route at the lock."""
    import fcntl

    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    _register_project_apps(
        types.SimpleNamespace(
            changed_files=[], donor=donor_snap, recipient=recipient_snap
        )
    )
    marker = tmp_path / "writer-final.txt"
    delta_path = recipient / "properties" / "migrations" / "0004_auto.py"
    completeness_seen: list = []
    original_completeness = manual_checks._project_app_migration_completeness_failures

    def recording_completeness(donor_app, recipient_app, *, label, allowed_delta=None):
        completeness_seen.append(marker.read_text() if marker.exists() else None)
        return original_completeness(
            donor_app, recipient_app, label=label, allowed_delta=allowed_delta
        )

    monkeypatch.setattr(
        manual_checks,
        "_project_app_migration_completeness_failures",
        recording_completeness,
    )
    _install_subprocess_stub(monkeypatch)
    manual_inputs = WebsiteMigrationInput(
        mode="fresh-first",
        donor=donor,
        recipient=recipient,
        manual_continuation=True,
    )
    outcome: dict = {}

    def run_manual() -> None:
        try:
            outcome["report"] = run_website_migration(manual_inputs)
        except BaseException as exc:  # noqa: BLE001 - asserted below
            outcome["error"] = exc

    lock_path = recipient_promotion._iterate_promotion_lock(recipient)
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    child: subprocess.Popen | None = None
    thread = threading.Thread(target=run_manual, daemon=True)
    writer_script = (
        "import fcntl, sys, time\n"
        "fcntl.flock(int(sys.argv[1]), fcntl.LOCK_EX)\n"
        "time.sleep(1.2)\n"
        "open(sys.argv[2], 'w').write('writer-final')\n"
        "open(sys.argv[3], 'w').write(\n"
        "    'from django.db import migrations\\n\\n\\n'\n"
        "    'class Migration(migrations.Migration):\\n'\n"
        "    \"    dependencies = [('properties', '0003_slug_history')]\\n\"\n"
        "    '    operations = []\\n'\n"
        ")\n"
    )
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        child = subprocess.Popen(
            [
                sys.executable,
                "-c",
                writer_script,
                str(descriptor),
                str(marker),
                str(delta_path),
            ],
            pass_fds=(descriptor,),
        )
        os.close(descriptor)
        descriptor = -1
        thread.start()
        time.sleep(0.4)
        assert thread.is_alive()
        assert completeness_seen == []
        thread.join(timeout=30)
    finally:
        if descriptor != -1:
            os.close(descriptor)
        if child is not None:
            child.wait(timeout=10)

    assert not thread.is_alive()
    assert "error" not in outcome, outcome.get("error")
    report = outcome["report"]
    # The lock wait is proven (completeness only ran after the writer
    # exited), but the writer's delta appeared before this continuation's
    # generation ran, so it is unproven here and refuses by name.
    assert report.status == "blocked"
    assert any(
        "0004_auto.py" in blocker and "unexpected" in blocker
        for blocker in report.blockers
    )
    assert completeness_seen
    assert all(seen == "writer-final" for seen in completeness_seen)
    assert delta_path.is_file()
    delta_path.unlink()

    report = run_website_migration(manual_inputs)

    assert report.status == "ready", report.blockers
    assert all(seen == "writer-final" for seen in completeness_seen)


def test_manual_continuation_refuses_a_missing_leaf_before_migrate(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The public manual route refuses an omitted leaf before any verification."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    (recipient / "properties" / "migrations" / "0002_backfill.py").unlink()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "manual-continuation failed" in blocker and "0002_backfill.py" in blocker
        for blocker in report.blockers
    )
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "damage",
    ["missing", "differing", "shadowing", "linked-models", "linked-migrations"],
    ids=["missing", "differing", "shadowing", "linked-models", "linked-migrations"],
)
def test_manual_continuation_refuses_an_incomplete_app_copy(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    damage: str,
) -> None:
    """Migration bytes alone never prove the app source finished copying."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    recipient_models = recipient / "properties" / "models.py"
    if damage == "missing":
        recipient_models.unlink()
    elif damage == "differing":
        recipient_models.write_text("PARTIAL")
    elif damage == "shadowing":
        shadow_package = recipient / "properties" / "models"
        shadow_package.mkdir()
        (shadow_package / "__init__.py").write_text("")
    elif damage == "linked-models":
        old_package = tmp_path / "old-models"
        old_package.mkdir()
        (old_package / "__init__.py").write_text("")
        (recipient / "properties" / "models").symlink_to(
            old_package, target_is_directory=True
        )
    else:
        donor_migrations = donor / "properties" / "migrations"
        shutil.rmtree(recipient / "properties" / "migrations")
        (recipient / "properties" / "migrations").symlink_to(
            donor_migrations, target_is_directory=True
        )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    if damage == "shadowing":
        assert any(
            "properties/models/__init__.py" in blocker and "shadows" in blocker
            for blocker in report.blockers
        )
    elif damage.startswith("linked"):
        assert any("is a link" in blocker for blocker in report.blockers)
        assert not (donor / "properties" / "migrations" / "0004_auto.py").exists()
    else:
        assert any(
            "properties/models.py" in blocker and "app copy did not finish" in blocker
            for blocker in report.blockers
        )
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_omitted_leaf_fails_completeness(tmp_path: Path) -> None:
    """The completeness proof refuses a recipient missing an unreferenced leaf."""
    donor_app = tmp_path / "donor-app"
    recipient_app = tmp_path / "recipient-app"
    _write_migrations(
        donor_app,
        {
            "0001_initial.py": _migration_text(),
            "0002_leaf.py": _migration_text(
                dependencies='[("properties", "0001_initial")]'
            ),
        },
    )
    shutil.copytree(donor_app, recipient_app)
    (recipient_app / "migrations" / "0002_leaf.py").unlink()

    failures = _project_app_migration_completeness_failures(
        donor_app, recipient_app, label="properties"
    )

    assert any(
        "0002_leaf.py" in failure and "missing" in failure for failure in failures
    )

    (recipient_app / "migrations" / "0003_delta.py").write_text(
        _migration_text(dependencies='[("properties", "0002_leaf")]')
    )
    failures = _project_app_migration_completeness_failures(
        donor_app,
        recipient_app,
        label="properties",
        allowed_delta="0003_delta.py",
    )
    assert any(
        "0002_leaf.py" in failure and "missing" in failure for failure in failures
    )


def test_completeness_refuses_byte_drift_unexpected_and_unchained_deltas(
    tmp_path: Path,
) -> None:
    """Every completeness arm refuses: drift, extras, and a non-leaf delta."""
    donor_app = tmp_path / "donor-app"
    recipient_app = tmp_path / "recipient-app"
    _write_migrations(
        donor_app,
        {
            "0001_initial.py": _migration_text(),
            "0002_leaf.py": _migration_text(
                dependencies='[("properties", "0001_initial")]'
            ),
        },
    )
    shutil.copytree(donor_app, recipient_app)
    donor_initial = donor_app / "migrations" / "0001_initial.py"

    recipient_initial = recipient_app / "migrations" / "0001_initial.py"
    recipient_initial.write_text("tampered\n")
    failures = _project_app_migration_completeness_failures(
        donor_app, recipient_app, label="properties"
    )
    assert any(
        "0001_initial.py" in failure and "differs" in failure for failure in failures
    )
    recipient_initial.write_bytes(donor_initial.read_bytes())

    (recipient_app / "migrations" / "0003_extra.py").write_text(
        _migration_text(dependencies='[("properties", "0002_leaf")]')
    )
    failures = _project_app_migration_completeness_failures(
        donor_app, recipient_app, label="properties"
    )
    assert any(
        "0003_extra.py" in failure and "unexpected" in failure for failure in failures
    )
    (recipient_app / "migrations" / "0003_extra.py").unlink()

    delta = recipient_app / "migrations" / "0003_delta.py"
    delta.write_text(_migration_text(dependencies='[("properties", "0001_initial")]'))
    failures = _project_app_migration_completeness_failures(
        donor_app,
        recipient_app,
        label="properties",
        allowed_delta="0003_delta.py",
    )
    assert any("does not chain" in failure for failure in failures)

    delta.write_text(_migration_text(dependencies='[("properties", "0002_leaf")]'))
    assert (
        _project_app_migration_completeness_failures(
            donor_app,
            recipient_app,
            label="properties",
            allowed_delta="0003_delta.py",
        )
        == []
    )

    (recipient_app / "migrations" / "0004_extra.py").write_text(
        _migration_text(dependencies='[("properties", "0003_delta")]')
    )
    failures = _project_app_migration_completeness_failures(
        donor_app,
        recipient_app,
        label="properties",
        allowed_delta="0003_delta.py",
    )
    assert any(
        "0004_extra.py" in failure and "unexpected" in failure for failure in failures
    )


def test_completeness_proves_the_package_marker_when_the_donor_declares_it(
    tmp_path: Path,
) -> None:
    """A lost or altered migrations package marker refuses completeness."""
    donor_app = tmp_path / "donor-app"
    recipient_app = tmp_path / "recipient-app"
    _write_migrations(donor_app, {"0001_initial.py": _migration_text()})
    (donor_app / "migrations" / "__init__.py").write_text("# donor marker\n")
    shutil.copytree(donor_app, recipient_app)
    marker = recipient_app / "migrations" / "__init__.py"

    marker.unlink()
    failures = _project_app_migration_completeness_failures(
        donor_app, recipient_app, label="properties"
    )
    assert any(
        "__init__.py" in failure and "missing" in failure for failure in failures
    )

    marker.write_text("tampered\n")
    failures = _project_app_migration_completeness_failures(
        donor_app, recipient_app, label="properties"
    )
    assert any(
        "__init__.py" in failure and "differs" in failure for failure in failures
    )

    marker.write_bytes((donor_app / "migrations" / "__init__.py").read_bytes())
    assert (
        _project_app_migration_completeness_failures(
            donor_app, recipient_app, label="properties"
        )
        == []
    )


def _init_git_recipient(recipient: Path) -> None:
    """Commit a generated recipient as the tracked baseline for in-place runs."""
    for arguments in (
        ["git", "init", "-q"],
        ["git", "config", "user.email", "test@example.com"],
        ["git", "config", "user.name", "Test"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "baseline"],
    ):
        result = subprocess.run(
            arguments, cwd=recipient, capture_output=True, text=True, timeout=60
        )
        assert result.returncode == 0, result.stderr


def test_baseline_untracked_copy_interruption_retries_under_the_same_command(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Untracked-only interruption passes the clean-tree guard on the same command."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    donor_files = _write_bap_shape_migrations(donor / "properties")
    _init_git_recipient(recipient)
    real_copytree = shutil.copytree
    failed = {"done": False}

    def flaky_copytree(source, destination, *args, **kwargs):
        result = real_copytree(source, destination, *args, **kwargs)
        if Path(source).name == "properties" and not failed["done"]:
            failed["done"] = True
            (Path(destination) / "migrations" / "0002_backfill.py").write_text(
                "PARTIAL"
            )
            raise RuntimeError("simulated kill during donor copy")
        return result

    monkeypatch.setattr(shutil, "copytree", flaky_copytree)
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
    )
    _install_subprocess_stub(monkeypatch, delegate_git=True)

    report = run_website_migration(inputs)

    assert report.status == "blocked", report.completed_steps
    assert any(
        "same command" in action.detail for action in report.pending_manual_actions
    )

    _install_subprocess_stub(
        monkeypatch,
        delegate_git=True,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )
    report = run_website_migration(inputs)

    assert report.status == "ready", report.blockers
    clean_checks = [
        check
        for check in report.preflight_checks
        if check.name == "existing-recipient-clean-tree"
    ]
    assert clean_checks and clean_checks[-1].status == "passed"
    recipient_migrations = _migration_file_bytes(recipient / "properties")
    for name, text in donor_files.items():
        assert recipient_migrations[name] == text.encode()


def test_baseline_tracked_dirty_retry_refuses_and_manual_continuation_completes_delta(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Tracked-dirty bare retry refuses; manual completion proves completeness first."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _init_git_recipient(recipient)
    original_sync = migration_execution._execute_sync_missing_path_dependencies
    interrupted = {"done": False}

    def flaky_sync(report):
        if not interrupted["done"]:
            interrupted["done"] = True
            raise RuntimeError("simulated kill after registration")
        return original_sync(report)

    monkeypatch.setattr(
        migration_execution, "_execute_sync_missing_path_dependencies", flaky_sync
    )
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
    )
    _install_subprocess_stub(monkeypatch, delegate_git=True)

    report = run_website_migration(inputs)

    assert report.status == "blocked"
    resume_actions = [
        action
        for action in report.pending_manual_actions
        if action.action == "resume-from-report"
    ]
    assert resume_actions
    # The pre-mutation guard pass must not be stated as post-failure proof.
    assert (
        "The clean-tree guard passed, so the interruption left only "
        "untracked output" not in resume_actions[0].detail
    )
    assert "only when its admission proves" in resume_actions[0].detail
    assert "manual continuation" in resume_actions[0].detail
    assert (
        "instead of rerunning earlier file mutations"
        not in resume_actions[0].detail + resume_actions[0].rule
    )
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_after_kill = settings_path.read_bytes()
    prompt_path = recipient / "MIGRATION_PROMPT.md"
    prompt_after_kill = prompt_path.read_bytes() if prompt_path.exists() else None

    calls = _install_subprocess_stub(monkeypatch, delegate_git=True)
    report = run_website_migration(inputs)

    assert report.status == "blocked"
    clean_checks = [
        check
        for check in report.preflight_checks
        if check.name == "existing-recipient-clean-tree"
    ]
    assert clean_checks and clean_checks[-1].status == "failed"
    # The refused retry's report carries rebuilt classification actions,
    # never the stale preview's run-without-dry-run instruction.
    assert not any(
        "without --dry-run to mutate" in action.detail
        for action in report.pending_manual_actions
    )
    assert any(
        "manual continuation" in action.detail + action.rule
        for action in report.pending_manual_actions
    )
    # The visible diagnostic distinguishes interruption writes (manual
    # continuation, evidence preserved) from the operator's own changes.
    assert any(
        "interrupted migration run's writes" in blocker
        and "do not commit or discard them to bypass this guard" in blocker
        for blocker in report.blockers
    )
    assert (
        "Existing RECIPIENT has uncommitted tracked changes. Commit or discard "
        "them before running with --existing-recipient so the migration stays a "
        "reviewable diff on the baseline commit." not in report.blockers
    )
    assert not [
        argv for argv, _cwd in calls if "manage.py" in argv or argv[:1] == ("docker",)
    ]
    assert settings_path.read_bytes() == settings_after_kill
    assert (prompt_path.read_bytes() if prompt_path.exists() else None) == (
        prompt_after_kill
    )

    manual_calls = _install_subprocess_stub(
        monkeypatch,
        delegate_git=True,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )
    manual_inputs = WebsiteMigrationInput(
        mode="fresh-first",
        donor=donor,
        recipient=recipient,
        manual_continuation=True,
    )
    report = run_website_migration(manual_inputs)

    assert report.status == "ready", report.blockers
    assert (recipient / "properties" / "migrations" / "0004_auto.py").is_file()
    assert str(recipient / "properties" / "migrations" / "0004_auto.py") in (
        report.changed_files
    )
    argv_list = [argv for argv, _cwd in manual_calls]
    makemigrations_at = [
        index for index, argv in enumerate(argv_list) if "makemigrations" in argv
    ]
    check_at = [index for index, argv in enumerate(argv_list) if "--check" in argv]
    migrate_at = argv_list.index(("poetry", "run", "python", "manage.py", "migrate"))
    assert makemigrations_at and check_at
    assert makemigrations_at[0] < check_at[0] < migrate_at
    assert any(step.step == "manual-continuation" for step in report.completed_steps)


def test_manual_continuation_completes_an_interrupted_mount(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A kill between registration and mounting is completed, never skipped."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    real_mount = migration_execution._mount_project_app_urls
    interrupted = {"done": False}

    def flaky_mount(report):
        if not interrupted["done"]:
            interrupted["done"] = True
            raise RuntimeError("simulated kill between registration and mount")
        return real_mount(report)

    monkeypatch.setattr(migration_execution, "_mount_project_app_urls", flaky_mount)
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )
    inputs = WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)

    report = run_website_migration(inputs)

    assert report.status == "blocked"
    urls_path = recipient / "beta_site" / "urls.py"
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    assert '"properties",' in settings_path.read_text()
    assert 'include("properties.urls")' not in urls_path.read_text()

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert 'path("properties/", include("properties.urls"))' in urls_path.read_text()
    assert any(
        step.step == "register-and-mount-project-owned-apps"
        for step in report.completed_steps
    )


def test_baseline_post_delta_interruption_manual_continuation_proceeds(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A post-delta kill refuses the unproven delta until it is regenerated."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _init_git_recipient(recipient)
    migrate_attempts = {"count": 0}

    def killer(command, working_dir):
        if "makemigrations" in command and "--check" not in command:
            migrations_dir = working_dir / "properties" / "migrations"
            migrations_dir.mkdir(parents=True, exist_ok=True)
            (migrations_dir / "__init__.py").write_text("")
            (migrations_dir / "0004_auto.py").write_text(
                _migration_text(dependencies='[("properties", "0003_slug_history")]')
            )
        elif "migrate" in command:
            migrate_attempts["count"] += 1
            raise RuntimeError("simulated kill at migrate after delta")

    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
    )
    _install_subprocess_stub(monkeypatch, delegate_git=True, on_command=killer)

    report = run_website_migration(inputs)

    assert report.status == "blocked"
    assert (recipient / "properties" / "migrations" / "0004_auto.py").is_file()

    _install_subprocess_stub(monkeypatch, delegate_git=True)
    report = run_website_migration(inputs)

    assert report.status == "blocked"
    clean_checks = [
        check
        for check in report.preflight_checks
        if check.name == "existing-recipient-clean-tree"
    ]
    assert clean_checks and clean_checks[-1].status == "failed"

    # The delta written before the kill is unproven to this continuation:
    # it refuses by name, and only deletion plus regeneration under the
    # lock produces a proven delta.
    manual_inputs = WebsiteMigrationInput(
        mode="fresh-first",
        donor=donor,
        recipient=recipient,
        manual_continuation=True,
    )
    manual_calls = _install_subprocess_stub(monkeypatch, delegate_git=True)
    report = run_website_migration(manual_inputs)

    assert report.status == "blocked"
    assert any(
        "0004_auto.py" in blocker and "unexpected" in blocker
        for blocker in report.blockers
    )
    (recipient / "properties" / "migrations" / "0004_auto.py").unlink()

    manual_calls = _install_subprocess_stub(
        monkeypatch,
        delegate_git=True,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )
    report = run_website_migration(manual_inputs)

    assert report.status == "ready", report.blockers
    assert (recipient / "properties" / "migrations" / "0004_auto.py").is_file()
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in manual_calls
    ]
    assert any(step.step == "manual-continuation" for step in report.completed_steps)


def test_dependencies_list_mutation_blocks_before_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A class-body mutation of the dependencies list fails classification."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": (
                "from django.db import migrations\n"
                "\n"
                "\n"
                "class Migration(migrations.Migration):\n"
                "    dependencies = []\n"
                "    if True:\n"
                "        dependencies.append(('properties', '0000_missing'))\n"
                "    operations = []\n"
            )
        },
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "dependencies cannot be resolved statically" in blocker
        for blocker in report.blockers
    )


@pytest.mark.parametrize(
    "migration_text",
    [
        (
            "from django.db import migrations\n"
            "\n"
            "\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('auth', '0001_initial')]\n"
            "    dependencies[0] = ('missing_app', '0001_initial')\n"
            "    operations = []\n"
        ),
        (
            "from django.db import migrations\n"
            "\n"
            "\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('auth', '0001_initial')]\n"
            "    operations = []\n"
            "\n"
            "\n"
            "Migration.dependencies.append(('missing_app', '0001_initial'))\n"
        ),
        (
            "from django.db import migrations\n"
            "\n"
            "\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('auth', '0001_initial')]\n"
            "    operations = []\n"
            "\n"
            "\n"
            "Migration.dependencies = [('missing_app', '0001_initial')]\n"
        ),
        (
            "from django.db import migrations\n"
            "\n"
            "\n"
            "class Migration(migrations.Migration):\n"
            "    dependencies = [('auth', '0001_initial')]\n"
            "    del dependencies\n"
            "    operations = []\n"
        ),
        (
            "class Base:\n"
            "    dependencies = [('missing_app', '0001_initial')]\n"
            "\n"
            "\n"
            "class Migration(Base):\n"
            "    operations = []\n"
        ),
    ],
    ids=[
        "subscript-reassignment",
        "post-class-append",
        "post-class-assignment",
        "class-body-delete",
        "inherited-dependencies",
    ],
)
def test_dependency_mutation_after_declaration_blocks_before_mutation(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    migration_text: str,
) -> None:
    """Writes after the class-body declaration cannot slip an edge past proof."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(donor / "properties", {"0001_initial.py": migration_text})
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any(
        "dependencies cannot be resolved statically" in blocker
        for blocker in report.blockers
    )
    assert not (recipient / "properties").exists()


def test_manual_continuation_refuses_an_omitted_unreferenced_leaf(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An omitted donor leaf no other migration references still refuses manually."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_migrations(
        donor / "properties",
        {
            "0001_initial.py": _migration_text(
                dependencies='[("auth", "0001_initial")]'
            ),
            "0002_leaf.py": _migration_text(
                dependencies='[("properties", "0001_initial")]',
                operations="operations = [migrations.RunPython(forward)]",
                prefix="def forward(apps, schema_editor):\n    pass\n",
            ),
        },
    )
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    (recipient / "properties" / "migrations" / "0002_leaf.py").unlink()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "manual-continuation failed" in blocker and "0002_leaf.py" in blocker
        for blocker in report.blockers
    )
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "operations",
    [
        "operations = [migrations.RunPython(forward)]",
        "operations = []",
    ],
    ids=["data-operations", "empty-operations"],
)
def test_manual_continuation_refuses_an_unproven_data_delta(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    operations: str,
) -> None:
    """A lone pre-existing extra is unproven, whatever operations it carries."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    (recipient / "properties" / "migrations" / "0004_hand.py").write_text(
        _migration_text(
            dependencies='[("properties", "0003_slug_history")]',
            operations=operations,
            prefix="def forward(apps, schema_editor):\n    pass\n",
        )
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "manual-continuation failed" in blocker
        and "0004_hand.py" in blocker
        and "unexpected" in blocker
        for blocker in report.blockers
    )
    # Refusal preserves the unproven file untouched for the operator.
    assert (recipient / "properties" / "migrations" / "0004_hand.py").is_file()
    assert not any("makemigrations" in argv for argv, _cwd in calls)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize("with_report_path", [False, True])
def test_manual_continuation_refuses_beside_a_promotion_journal(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    with_report_path: bool,
) -> None:
    """Any promotion journal beside the recipient stops manual continuation."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    journal_path = recipient_promotion._iterate_promotion_journal(recipient)
    journal_path.write_bytes(b"\xff\xfeexisting")
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_before = settings_path.read_bytes()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
            report_path=(tmp_path / "report.json") if with_report_path else None,
        )
    )

    assert report.status == "blocked"
    assert any("promotion journal" in blocker for blocker in report.blockers)
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in argv_list
    assert settings_path.read_bytes() == settings_before
    assert journal_path.read_bytes() == b"\xff\xfeexisting"


def test_recipient_loader_without_a_verdict_refuses_before_generation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exit zero with no inventory line is not a positive graph verdict."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    calls = _install_loader_stub(
        monkeypatch,
        shell_result=lambda command: subprocess.CompletedProcess(
            command, 0, stdout="no inventory verdict here\n", stderr=""
        ),
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "recipient migration loader failed" in blocker for blocker in report.blockers
    )
    assert not any("makemigrations" in argv for argv, _cwd in calls)


def test_manual_continuation_refuses_a_published_promotion_journal(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A valid published journal refuses with regeneration-prohibiting guidance."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )
    from quickscale_devtools.website_migration.promotion_journal import (
        _write_promotion_journal,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    journal_path = recipient_promotion._iterate_promotion_journal(recipient)
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=(
            recipient_promotion._iterate_stage_dir(recipient) / "run" / "project"
        ),
        retained_dir=recipient_promotion._iterate_retained_dir(recipient),
        recipient_identity=(1, 2),
        recipient_was_empty=False,
        staged_identity=(3, 4),
        token="token",
        phase="published",
    )
    journal_before = journal_path.read_bytes()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "preserved and escalated" in blocker
        and "regenerated by rerunning iterate" in blocker
        and "finished by hand" not in blocker
        for blocker in report.blockers
    )
    # No pending action may send the operator on a generic rerun beside the
    # journal classification: every rerun instruction stays conditional.
    assert not any(
        "rerun the maintainer workflow from Make" in action.detail
        for action in report.pending_manual_actions
    )
    assert any(
        "escalated" in action.detail + action.rule
        for action in report.pending_manual_actions
    )
    argv_list = [argv for argv, _cwd in calls]
    assert not any("makemigrations" in argv for argv in argv_list)
    assert ("poetry", "run", "python", "manage.py", "migrate") not in argv_list
    assert journal_path.read_bytes() == journal_before


def test_fresh_first_resume_preserves_a_published_promotion_journal(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A journaled fresh-first failure directs preserve-and-escalate, never rerun."""
    from quickscale_devtools.website_migration.promotion_journal import (
        _write_promotion_journal,
    )

    donor, recipient = project_pair
    journal_path = recipient_promotion._iterate_promotion_journal(recipient)
    _write_promotion_journal(
        journal_path,
        recipient=recipient,
        project_dir=(
            recipient_promotion._iterate_stage_dir(recipient) / "run" / "project"
        ),
        retained_dir=recipient_promotion._iterate_retained_dir(recipient),
        recipient_identity=(1, 2),
        recipient_was_empty=False,
        staged_identity=(3, 4),
        token="token",
        phase="published",
    )

    def fail_migrate(command, working_dir):
        if command == ("poetry", "run", "python", "manage.py", "migrate"):
            return 1
        return None

    _install_subprocess_stub(monkeypatch, on_command=fail_migrate)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    resume_actions = [
        action
        for action in report.pending_manual_actions
        if action.action == "review-fresh-first-plan"
        or action.action == "resume-from-report"
    ]
    assert resume_actions
    assert any(
        "preserve the tree and the journal" in action.detail
        and "never be regenerated" in action.detail
        for action in resume_actions
    )
    assert not any(
        "Rerun the same command: donor app copies restart" in action.detail
        for action in resume_actions
    )
    assert journal_path.is_file()


def test_resume_action_preserves_a_published_iterate_recipient() -> None:
    """Completed regeneration proves publication: preserve, never regenerate."""
    from quickscale_devtools.website_migration.report_actions import (
        _resume_from_report_action,
    )

    report = types.SimpleNamespace(
        mode="iterate",
        manual_continuation=False,
        recipient=None,
        changed_files=["frontend/src/App.tsx"],
        preflight_checks=[],
        completed_steps=[types.SimpleNamespace(step="regenerate-recipient")],
    )

    action = _resume_from_report_action(report)  # type: ignore[arg-type]

    assert "preserve the published tree" in action.detail
    assert "never rerun iterate" in action.detail
    assert (
        "only through the lock-held manual continuation when its "
        "completeness proofs pass" in action.detail
    )
    assert "preserve the tree and escalate" in action.detail
    assert "Rerun the same iterate command" not in action.detail


def test_manual_continuation_completes_a_pending_frontend_merge(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Carry stations after wiring are completed under the lock, not skipped."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _mount_project_app_urls,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _add_frontend_dependencies(donor, dependencies={"axios": "^1.7.0"})
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    wiring_report = types.SimpleNamespace(
        changed_files=[], donor=donor_snap, recipient=recipient_snap
    )
    _register_project_apps(wiring_report)  # type: ignore[arg-type]
    _mount_project_app_urls(wiring_report)  # type: ignore[arg-type]
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    manifest = json.loads((recipient / "frontend" / "package.json").read_text())
    assert manifest["dependencies"]["axios"] == "^1.7.0"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "damage", ["recipient-only", "divergent"], ids=["recipient-only", "divergent"]
)
def test_manual_continuation_refuses_to_destroy_component_work(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    """Replay preservation: recipient component work is named, never deleted."""
    donor, recipient = project_pair
    donor_layout = donor / "frontend" / "src" / "components" / "layout"
    donor_layout.mkdir(parents=True, exist_ok=True)
    (donor_layout / "Shared.tsx").write_text("donor-shared\n")
    recipient_layout = recipient / "frontend" / "src" / "components" / "layout"
    recipient_layout.mkdir(parents=True, exist_ok=True)
    if damage == "recipient-only":
        (recipient_layout / "LocalOnly.tsx").write_text("local-only\n")
        preserved = recipient_layout / "LocalOnly.tsx"
    else:
        (recipient_layout / "Shared.tsx").write_text("recipient-divergent\n")
        preserved = recipient_layout / "Shared.tsx"
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        preserved.name in blocker and "preserve" in blocker.split(": ", 1)[-1]
        for blocker in report.blockers
    )
    assert preserved.is_file()
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "damage",
    ["recipient-only", "divergent", "root-file"],
    ids=["recipient-only", "divergent", "root-file"],
)
def test_manual_continuation_refuses_to_destroy_utility_work(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    """Replay preservation: recipient utility work is named, never deleted."""
    donor, recipient = project_pair
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").write_text("donor-logo\n")
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    if damage == "root-file":
        shutil.rmtree(recipient_assets)
        recipient_assets.write_text("recipient-root-file\n")
        preserved = recipient_assets
        expected_text = "recipient-root-file\n"
        expected_display = "frontend/src/assets:"
    elif damage == "recipient-only":
        (recipient_assets / "LocalOnly.txt").write_text("local-only\n")
        preserved = recipient_assets / "LocalOnly.txt"
        expected_text = "local-only\n"
        expected_display = "frontend/src/assets/LocalOnly.txt"
    else:
        (recipient_assets / "logo.txt").write_text("recipient-divergent\n")
        preserved = recipient_assets / "logo.txt"
        expected_text = "recipient-divergent\n"
        expected_display = "frontend/src/assets/logo.txt"
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        expected_display in blocker and "preserve" in blocker
        for blocker in report.blockers
    )
    assert preserved.read_text() == expected_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_allows_recipient_utility_without_donor_counterpart(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No donor utility root means no replay, so recipient utility work stands."""
    donor, recipient = project_pair
    donor_assets = donor / "frontend" / "src" / "assets"
    if donor_assets.is_dir():
        shutil.rmtree(donor_assets)
    elif donor_assets.exists():
        donor_assets.unlink()
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "LocalOnly.txt").write_text("local-only\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert (recipient_assets / "LocalOnly.txt").read_text() == "local-only\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "alias_kind", ["symlink", "hardlink"], ids=["symlink", "hardlink"]
)
def test_manual_continuation_handles_a_donor_utility_aliasing_recipient_work(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    alias_kind: str,
) -> None:
    """A donor utility symlink aliasing the recipient copy refuses before replay."""
    donor, recipient = project_pair
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_logo = recipient_assets / "logo.txt"
    recipient_logo.write_text("only-copy\n")
    donor_logo = donor_assets / "logo.txt"
    if alias_kind == "symlink":
        donor_logo.symlink_to(recipient_logo)
    else:
        donor_logo.hardlink_to(recipient_logo)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    if alias_kind == "hardlink":
        # The hard-linked donor entry survives the recipient tree removal
        # with its bytes intact, so replay copies them safely.
        assert report.status == "ready", report.blockers
        assert recipient_logo.read_text() == "only-copy\n"
        assert donor_logo.read_text() == "only-copy\n"
        assert ("poetry", "run", "python", "manage.py", "migrate") in [
            argv for argv, _cwd in calls
        ]
        return

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert recipient_logo.read_text() == "only-copy\n"
    assert donor_logo.read_text() == "only-copy\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_aliasing_the_router(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A donor utility link to App.tsx refuses: router replay would swap its bytes."""
    donor, recipient = project_pair
    recipient_app = recipient / "frontend" / "src" / "App.tsx"
    recipient_app.write_text("recipient-app\n")
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.write_text("donor-router\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_app)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_logo = recipient_assets / "logo.txt"
    recipient_logo.write_text("recipient-app\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert recipient_logo.read_text() == "recipient-app\n"
    assert recipient_app.read_text() == "recipient-app\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_alias_without_counterpart(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An absent recipient utility counterpart never skips the alias proof."""
    donor, recipient = project_pair
    recipient_app = recipient / "frontend" / "src" / "App.tsx"
    recipient_app.write_text("recipient-app\n")
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.write_text("donor-router\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_app)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    if recipient_assets.is_dir():
        shutil.rmtree(recipient_assets)
    elif recipient_assets.exists():
        recipient_assets.unlink()
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert not (recipient_assets / "logo.txt").exists()
    assert recipient_app.read_text() == "recipient-app\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_replay_preservation_refuses_an_alias_to_an_identity_target(
    tmp_path: Path,
) -> None:
    """A donor utility link to an identity-rewritten root file refuses by name."""
    donor_root = tmp_path / "donor"
    recipient_root = tmp_path / "recipient"
    donor_assets = donor_root / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True)
    recipient_assets = recipient_root / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True)
    recipient_manage = recipient_root / "manage.py"
    recipient_manage.write_text("recipient-manage\n")
    (recipient_assets / "logo.txt").write_text("recipient-manage\n")
    (donor_assets / "logo.txt").symlink_to(recipient_manage)
    minimal_pyproject = '[tool.poetry.dependencies]\npython = ">=3.14"\n'
    (donor_root / "pyproject.toml").write_text(minimal_pyproject)
    (recipient_root / "pyproject.toml").write_text(minimal_pyproject)
    report = types.SimpleNamespace(
        donor=types.SimpleNamespace(
            path=donor_root,
            project_apps=(),
            pyproject_path=donor_root / "pyproject.toml",
        ),
        recipient=types.SimpleNamespace(
            path=recipient_root,
            config_path=recipient_root / "quickscale.yml",
            package_dir=recipient_root / "beta_site",
            pyproject_path=recipient_root / "pyproject.toml",
        ),
        identity_reconciliation_required=True,
    )

    failures = manual_checks._manual_replay_preservation_failures(report)  # type: ignore[arg-type]

    assert any(
        "frontend/src/assets/logo.txt" in failure and "aliases" in failure
        for failure in failures
    )


def test_matching_identity_allows_a_donor_utility_aliasing_manage_py(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No identity reconciliation means manage.py is never replay-written."""
    donor, recipient = project_pair
    recipient_manage = recipient / "manage.py"
    recipient_manage.write_text("recipient-manage\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_manage)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text("recipient-manage\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert report.identity_reconciliation_required is False
    assert (recipient_assets / "logo.txt").read_text() == "recipient-manage\n"
    assert recipient_manage.read_text() == "recipient-manage\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_slug_only_identity_allows_a_donor_utility_aliasing_manage_py(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Slug-only reconciliation never rewrites manage.py, so its alias stands."""
    donor, recipient = project_pair
    donor_config = donor / "quickscale.yml"
    donor_config.write_text(
        donor_config.read_text().replace("slug: beta-site", "slug: other-site")
    )
    recipient_manage = recipient / "manage.py"
    recipient_manage.write_text("recipient-manage\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_manage)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text("recipient-manage\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert report.identity_reconciliation_required is True
    assert (recipient_assets / "logo.txt").read_text() == "recipient-manage\n"
    assert recipient_manage.read_text() == "recipient-manage\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_package_change_refuses_a_donor_utility_aliasing_manage_py(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Package-changing reconciliation rewrites manage.py, so its alias refuses."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    recipient_manage = recipient / "manage.py"
    manage_text = recipient_manage.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_manage)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(manage_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert (recipient_assets / "logo.txt").read_text() == manage_text
    assert recipient_manage.read_text() == manage_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_package_change_refuses_a_donor_utility_hard_linking_manage_py(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Identity writes truncate manage.py in place, so its hard link refuses."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    recipient_manage = recipient / "manage.py"
    manage_text = recipient_manage.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(recipient_manage)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(manage_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert recipient_manage.read_text() == manage_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_allows_a_donor_utility_hard_linking_the_router(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Router copy replaces the destination entry, so a hard link stays intact."""
    donor, recipient = project_pair
    recipient_app = recipient / "frontend" / "src" / "App.tsx"
    recipient_app.write_text("recipient-app\n")
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.write_text("donor-router\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(recipient_app)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_logo = recipient_assets / "logo.txt"
    recipient_logo.write_text("recipient-app\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert recipient_app.read_text() == "donor-router\n"
    assert recipient_logo.read_text() == "recipient-app\n"
    assert (donor_assets / "logo.txt").read_text() == "recipient-app\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_stages_a_donor_router_symlink_to_recipient_app(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Donor bytes are staged before replacement, so the only copy survives."""
    donor, recipient = project_pair
    recipient_app = recipient / "frontend" / "src" / "App.tsx"
    recipient_app.write_text("recipient-app\n")
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.unlink(missing_ok=True)
    donor_app.symlink_to(recipient_app)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert recipient_app.read_text() == "recipient-app\n"
    assert donor_app.read_text() == "recipient-app\n"
    assert not list(recipient_app.parent.glob(".App.tsx.*.tmp"))
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_directory_recipient_router_untouched(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A directory App.tsx refuses before staging, so its bytes survive."""
    donor, recipient = project_pair
    recipient_app = recipient / "frontend" / "src" / "App.tsx"
    recipient_app.mkdir()
    only_copy = recipient_app / "inner.txt"
    only_copy.write_text("only-copy\n")
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.unlink(missing_ok=True)
    donor_app.symlink_to(only_copy)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any("is a directory" in blocker for blocker in report.blockers)
    assert any(
        "preserve its contents byte-for-byte outside both trees" in blocker
        and "only copy" in blocker
        and "dangling" in blocker
        for blocker in report.blockers
    )
    assert not any("remove it deliberately" in blocker for blocker in report.blockers)
    assert recipient_app.is_dir()
    assert only_copy.read_text() == "only-copy\n"
    assert donor_app.read_text() == "only-copy\n"
    assert not list(recipient_app.parent.glob(".App.tsx.*.tmp"))
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize("manual_continuation", [True, False])
def test_router_refuses_a_symlinked_directory_recipient_router_on_both_routes(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    manual_continuation: bool,
) -> None:
    """A router destination resolving to a directory refuses untouched."""
    donor, recipient = project_pair
    recipient_src = recipient / "frontend" / "src"
    real_router_dir = recipient_src / "real-router-dir"
    real_router_dir.mkdir()
    only_copy = real_router_dir / "inner.txt"
    only_copy.write_text("only-copy\n")
    recipient_app = recipient_src / "App.tsx"
    recipient_app.unlink(missing_ok=True)
    recipient_app.symlink_to(real_router_dir, target_is_directory=True)
    donor_app = donor / "frontend" / "src" / "App.tsx"
    donor_app.unlink(missing_ok=True)
    donor_app.symlink_to(recipient_app / "inner.txt")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=manual_continuation,
        )
    )

    assert report.status == "blocked"
    assert any(
        "preserve its contents byte-for-byte outside both trees" in blocker
        for blocker in report.blockers
    )
    assert recipient_app.is_symlink()
    assert (recipient_app / "inner.txt").read_text() == "only-copy\n"
    assert only_copy.read_text() == "only-copy\n"
    assert donor_app.read_text() == "only-copy\n"
    assert not list(recipient_src.glob(".App.tsx.*.tmp"))
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_package_change_refuses_a_donor_utility_hard_linking_settings(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Package rename rewrites settings writes in place, so its hard link refuses."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert settings_path.read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_package_change_refuses_a_donor_utility_hard_linking_settings_under_a_symlinked_settings_dir(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Planned writes resolve through a symlinked settings dir to their inode."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    recipient_settings = recipient / "beta_site" / "settings"
    real_settings = recipient / "shared_settings"
    recipient_settings.rename(real_settings)
    recipient_settings.symlink_to(real_settings, target_is_directory=True)
    settings_path = real_settings / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert settings_path.read_text() == settings_text
    assert (donor_assets / "logo.txt").read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_fresh_first_refuses_a_donor_utility_hard_linking_settings_under_a_symlinked_settings_dir(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """The write-through proof also guards the ordinary fresh-first route."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    recipient_settings = recipient / "beta_site" / "settings"
    real_settings = recipient / "shared_settings"
    recipient_settings.rename(real_settings)
    recipient_settings.symlink_to(real_settings, target_is_directory=True)
    settings_path = real_settings / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert "identity-reconciliation failed" in " ".join(report.blockers)
    assert settings_path.read_text() == settings_text
    assert (donor_assets / "logo.txt").read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_fresh_first_refuses_a_donor_utility_hard_linking_settings_without_recipient_state_dir(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Alias refusal precedes the state lock, leaving no recipient metadata."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    recipient_settings = recipient / "beta_site" / "settings"
    real_settings = recipient / "shared_settings"
    recipient_settings.rename(real_settings)
    recipient_settings.symlink_to(real_settings, target_is_directory=True)
    settings_path = real_settings / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(settings_text)
    shutil.rmtree(recipient / ".quickscale")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert not (recipient / ".quickscale").exists()
    assert settings_path.read_text() == settings_text
    assert (donor_assets / "logo.txt").read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_package_change_allows_a_donor_utility_hard_linking_a_moved_only_package_file(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """A rename only moves this file, so its hard link never meets a write."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    modules_path = recipient / "beta_site" / "settings" / "modules.py"
    modules_text = modules_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(modules_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(modules_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    renamed_modules = recipient / "other_site" / "settings" / "modules.py"
    assert renamed_modules.read_text() == modules_text
    assert (donor_assets / "logo.txt").read_text() == modules_text
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_package_change_allows_a_donor_utility_hard_linking_state(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """State publication is atomic, so a hard-linked donor asset stays intact."""
    _pair_donor, recipient = project_pair
    donor = _generate_project(tmp_path / "donor-root", "other-site")
    state_path = recipient / ".quickscale" / "state.yml"
    state_text = state_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(state_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_logo = recipient_assets / "logo.txt"
    recipient_logo.write_text(state_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert recipient_logo.read_text() == state_text
    assert (donor_assets / "logo.txt").read_text() == state_text
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_allows_a_donor_utility_hard_linking_pyproject(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No pending pyproject write means a hard-linked donor asset stands."""
    donor, recipient = project_pair
    pyproject_path = recipient / "pyproject.toml"
    pyproject_text = pyproject_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(pyproject_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(pyproject_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert pyproject_path.read_text() == pyproject_text
    assert (recipient_assets / "logo.txt").read_text() == pyproject_text
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_hard_linking_pyproject(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A pending path-dependency sync writes pyproject in place, so it refuses."""
    donor, recipient = project_pair
    donor_pyproject = donor / "pyproject.toml"
    donor_lines = donor_pyproject.read_text().splitlines(keepends=True)
    python_index = next(
        index for index, line in enumerate(donor_lines) if line.startswith("python =")
    )
    donor_lines.insert(
        python_index + 1,
        'quickscale-fake = {path = "vendor/quickscale-fake", develop = true}\n',
    )
    donor_pyproject.write_text("".join(donor_lines))
    (donor / "vendor" / "quickscale-fake").mkdir(parents=True)
    (recipient / "vendor" / "quickscale-fake").mkdir(parents=True)
    pyproject_path = recipient / "pyproject.toml"
    pyproject_text = pyproject_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").hardlink_to(pyproject_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "logo.txt").write_text(pyproject_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert pyproject_path.read_text() == pyproject_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_aliasing_design_tokens(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A donor utility link to a design destination refuses before replay."""
    donor, recipient = project_pair
    recipient_tokens = recipient / "frontend" / "design" / "tokens.css"
    recipient_tokens.write_text("recipient-tokens\n")
    donor_tokens = donor / "frontend" / "design" / "tokens.css"
    donor_tokens.write_text(donor_tokens.read_text() + "\n/* donor-tokens */\n")
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "logo.txt").symlink_to(recipient_tokens)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_logo = recipient_assets / "logo.txt"
    recipient_logo.write_text("recipient-tokens\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/logo.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert recipient_logo.read_text() == "recipient-tokens\n"
    assert recipient_tokens.read_text() == "recipient-tokens\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_aliasing_settings(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pending registration rewrites settings/base.py, so its alias refuses."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "config.txt").symlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "config.txt").write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/config.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert settings_path.read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_pending_registration_allows_a_settings_hard_link_alias(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Atomic registration replacement leaves a hard-linked donor asset intact."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    donor_config = donor_assets / "config.txt"
    donor_config.hardlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    recipient_config = recipient_assets / "config.txt"
    recipient_config.write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert '"properties",' in settings_path.read_text()
    assert settings_path.read_text() != settings_text
    assert recipient_config.read_text() == settings_text
    assert donor_config.read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_allows_a_settings_alias_when_already_registered(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Completed registration never rewrites settings, so its alias stands."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _mount_project_app_urls,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    wiring_report = types.SimpleNamespace(
        changed_files=[], donor=donor_snap, recipient=recipient_snap
    )
    _register_project_apps(wiring_report)  # type: ignore[arg-type]
    _mount_project_app_urls(wiring_report)  # type: ignore[arg-type]
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_text = settings_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "config.txt").symlink_to(settings_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "config.txt").write_text(settings_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert settings_path.read_text() == settings_text
    assert (recipient_assets / "config.txt").read_text() == settings_text
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_refuses_a_donor_utility_aliasing_urls(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pending mount rewrites urls.py, so its alias refuses before replay."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    wiring_report = types.SimpleNamespace(
        changed_files=[], donor=donor_snap, recipient=recipient_snap
    )
    _register_project_apps(wiring_report)  # type: ignore[arg-type]
    urls_path = recipient / "beta_site" / "urls.py"
    urls_text = urls_path.read_text()
    donor_assets = donor / "frontend" / "src" / "assets"
    donor_assets.mkdir(parents=True, exist_ok=True)
    (donor_assets / "config.txt").symlink_to(urls_path)
    recipient_assets = recipient / "frontend" / "src" / "assets"
    recipient_assets.mkdir(parents=True, exist_ok=True)
    (recipient_assets / "config.txt").write_text(urls_text)
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert any(
        "frontend/src/assets/config.txt" in blocker and "aliases" in blocker
        for blocker in report.blockers
    )
    assert urls_path.read_text() == urls_text
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_fresh_first_write_then_fail_generation_names_the_new_migration(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fresh-first generation accounting matches manual write-then-fail."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")

    def write_then_fail(command, working_dir):
        if "makemigrations" in command and "--check" not in command:
            migrations_dir = working_dir / "properties" / "migrations"
            migrations_dir.mkdir(parents=True, exist_ok=True)
            (migrations_dir / "0004_auto.py").write_text(
                _migration_text(dependencies='[("properties", "0003_slug_history")]')
            )
            return 1
        return None

    calls = _install_subprocess_stub(monkeypatch, on_command=write_then_fail)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert str(recipient / "properties" / "migrations" / "0004_auto.py") in (
        report.changed_files
    )
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_completes_an_earlier_carry_station(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """An interruption before a selected Django file copy is completed, not skipped."""
    donor, recipient = project_pair
    donor_views = donor / "beta_site" / "views.py"
    donor_views.write_text(donor_views.read_text() + "\n# donor-views-marker\n")
    donor_urls = donor / "beta_site" / "urls.py"
    donor_urls.write_text(donor_urls.read_text() + "\n# donor-urls-marker\n")
    shutil.copy2(donor_urls, recipient / "beta_site" / "urls.py")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert (recipient / "beta_site" / "views.py").read_text() == (
        donor_views.read_text()
    )
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "damage", ["missing", "truncated"], ids=["missing", "truncated"]
)
def test_manual_continuation_completes_a_partially_copied_page(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    """Missing page files complete; a truncated copy refuses by name."""
    donor, recipient = project_pair
    donor_page_dir = donor / "frontend" / "src" / "pages" / "Custom"
    donor_page_dir.mkdir(parents=True)
    (donor_page_dir / "index.tsx").write_text("donor-index\n")
    (donor_page_dir / "other.tsx").write_text("donor-other\n")
    recipient_page_dir = recipient / "frontend" / "src" / "pages" / "Custom"
    recipient_page_dir.mkdir(parents=True)
    (recipient_page_dir / "other.tsx").write_text("scaffold-other\n")
    if damage == "truncated":
        (recipient_page_dir / "index.tsx").write_text("donor-")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    if damage == "truncated":
        assert report.status == "blocked"
        assert any(
            "Custom/index.tsx" in blocker and "partially copied" in blocker
            for blocker in report.blockers
        )
        assert (recipient_page_dir / "index.tsx").read_text() == "donor-"
        assert ("poetry", "run", "python", "manage.py", "migrate") not in [
            argv for argv, _cwd in calls
        ]
        return

    assert report.status == "ready", report.blockers
    assert (recipient_page_dir / "index.tsx").read_text() == "donor-index\n"
    assert (recipient_page_dir / "other.tsx").read_text() == "scaffold-other\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


@pytest.mark.parametrize(
    "damage", ["missing", "truncated"], ids=["missing", "truncated"]
)
def test_manual_continuation_completes_a_partially_copied_top_level_page(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    """A truncated top-level page refuses by name; a missing one is copied."""
    donor, recipient = project_pair
    donor_pages = donor / "frontend" / "src" / "pages"
    donor_pages.mkdir(parents=True, exist_ok=True)
    (donor_pages / "About.tsx").write_text("donor-about\n")
    (donor_pages / "Dashboard.tsx").write_text("donor-dashboard\n")
    recipient_pages = recipient / "frontend" / "src" / "pages"
    recipient_pages.mkdir(parents=True, exist_ok=True)
    (recipient_pages / "Dashboard.tsx").write_text("scaffold-dashboard\n")
    if damage == "truncated":
        (recipient_pages / "About.tsx").write_text("donor-")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    if damage == "truncated":
        assert report.status == "blocked"
        assert any(
            "About.tsx" in blocker and "partially copied" in blocker
            for blocker in report.blockers
        )
        assert any(
            "preserve it outside the tree" in blocker for blocker in report.blockers
        )
        assert (recipient_pages / "About.tsx").read_text() == "donor-"
        assert ("poetry", "run", "python", "manage.py", "migrate") not in [
            argv for argv, _cwd in calls
        ]
        return

    assert report.status == "ready", report.blockers
    assert (recipient_pages / "About.tsx").read_text() == "donor-about\n"
    # A genuine divergent top-level page is preserved untouched.
    assert (recipient_pages / "Dashboard.tsx").read_text() == "scaffold-dashboard\n"
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_baseline_run_preserves_a_committed_shorter_top_level_page(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A git-committed complete page that prefixes the donor page stands."""
    donor, recipient = project_pair
    donor_pages = donor / "frontend" / "src" / "pages"
    donor_pages.mkdir(parents=True, exist_ok=True)
    (donor_pages / "Dashboard.tsx").write_text(
        "export default function Dashboard() {}\n// donor-only export\n"
    )
    recipient_pages = recipient / "frontend" / "src" / "pages"
    recipient_pages.mkdir(parents=True, exist_ok=True)
    committed = "export default function Dashboard() {}\n"
    (recipient_pages / "Dashboard.tsx").write_text(committed)
    _init_git_recipient(recipient)
    calls = _install_subprocess_stub(monkeypatch, delegate_git=True)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
        )
    )

    assert report.status == "ready", report.blockers
    assert (recipient_pages / "Dashboard.tsx").read_text() == committed
    assert ("poetry", "run", "python", "manage.py", "migrate") in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_retains_its_plan_after_snapshot_refresh(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A refresh-triggering write keeps the continuation plan, not fresh-first."""
    donor, recipient = project_pair
    donor_pyproject = donor / "pyproject.toml"
    donor_lines = donor_pyproject.read_text().splitlines(keepends=True)
    python_index = next(
        index for index, line in enumerate(donor_lines) if line.startswith("python =")
    )
    donor_lines.insert(
        python_index + 1,
        'quickscale-fake = {path = "vendor/quickscale-fake", develop = true}\n',
    )
    donor_pyproject.write_text("".join(donor_lines))
    (donor / "vendor" / "quickscale-fake").mkdir(parents=True)
    (recipient / "vendor" / "quickscale-fake").mkdir(parents=True)
    _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert "quickscale-fake" in (recipient / "pyproject.toml").read_text()
    steps = [action.step for action in report.planned_actions]
    assert steps[0] == "manual-continuation-promotion-journal"
    assert "copy-project-owned-apps" not in steps


def test_manual_continuation_writes_the_handoff_after_a_pre_port_failure(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ready continuation publishes the prompt naming the remaining work."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    _copy_project_app(
        types.SimpleNamespace(path=donor),
        types.SimpleNamespace(path=recipient),
        "properties",
    )
    delta_observer = _materialize_delta_migration(
        "properties",
        delta_name="0004_auto.py",
        dependencies='[("properties", "0003_slug_history")]',
    )

    def observer(command, working_dir):
        delta_observer(command, working_dir)
        if "pnpm" in command and "build" in command:
            return 1
        return None

    _install_subprocess_stub(monkeypatch, on_command=observer)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert any(
        result.status == "failed" and "pnpm" in result.command
        for result in report.verification_results
    )
    prompt_path = recipient / "MIGRATION_PROMPT.md"
    assert prompt_path.is_file()
    prompt_text = prompt_path.read_text()
    assert "recovered by the manual website-migration continuation" in prompt_text
    assert "produced by the fresh-first website migration" not in prompt_text
    assert "Carried donor migrations:" in prompt_text
    assert "0002_backfill.py" in prompt_text
    assert "pnpm" in prompt_text
    assert str(prompt_path) in report.changed_files


def test_manual_continuation_records_a_write_then_fail_generation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A generation that writes then fails still names its file as changed."""
    from quickscale_devtools.website_migration.project_apps_ops import (
        _copy_project_app,
        _mount_project_app_urls,
        _register_project_apps,
    )

    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    donor_snap = types.SimpleNamespace(
        path=donor,
        project_apps=("properties",),
        identity=types.SimpleNamespace(package="beta_site"),
    )
    recipient_snap = types.SimpleNamespace(
        path=recipient, package_dir=recipient / "beta_site"
    )
    _copy_project_app(donor_snap, recipient_snap, "properties")
    wiring_report = types.SimpleNamespace(
        changed_files=[], donor=donor_snap, recipient=recipient_snap
    )
    _register_project_apps(wiring_report)  # type: ignore[arg-type]
    _mount_project_app_urls(wiring_report)  # type: ignore[arg-type]

    def write_then_fail(command, working_dir):
        if "makemigrations" in command and "--check" not in command:
            migrations_dir = working_dir / "properties" / "migrations"
            (migrations_dir / "0004_auto.py").write_text(
                _migration_text(dependencies='[("properties", "0003_slug_history")]')
            )
            return 1
        return None

    calls = _install_subprocess_stub(monkeypatch, on_command=write_then_fail)

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "blocked"
    assert str(recipient / "properties" / "migrations" / "0004_auto.py") in (
        report.changed_files
    )
    assert any(
        "manual continuation" in action.detail
        for action in report.pending_manual_actions
    )
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]


def test_manual_continuation_does_not_remount_an_aliased_mount(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A mount emitted through an aliased include is recognized on retry."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")
    (donor / "beta_site" / "urls.py").write_text(
        "from django.urls import include as inc, path as p\n\nurlpatterns = []\n"
    )
    _install_subprocess_stub(
        monkeypatch,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0004_auto.py",
            dependencies='[("properties", "0003_slug_history")]',
        ),
    )
    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )
    assert report.status == "ready", report.blockers
    urls_path = recipient / "beta_site" / "urls.py"
    urls_before = urls_path.read_bytes()
    assert urls_before.count(b'inc("properties.urls")') == 1
    # Remove the unproven delta the documented manual route now refuses,
    # then retry manually: the mount must be recognized, not duplicated.
    (recipient / "properties" / "migrations" / "0004_auto.py").unlink()

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert urls_path.read_bytes() == urls_before
    assert urls_path.read_bytes().count(b'inc("properties.urls")') == 1


def test_baseline_no_history_app_manual_continuation_generates_initial(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A tracked-dirty no-history app generates its initial migration manually."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    shutil.rmtree(donor / "properties" / "migrations")
    _init_git_recipient(recipient)
    original_sync = migration_execution._execute_sync_missing_path_dependencies
    interrupted = {"done": False}

    def flaky_sync(report):
        if not interrupted["done"]:
            interrupted["done"] = True
            raise RuntimeError("simulated kill after registration")
        return original_sync(report)

    monkeypatch.setattr(
        migration_execution, "_execute_sync_missing_path_dependencies", flaky_sync
    )
    inputs = WebsiteMigrationInput(
        mode="iterate", donor=donor, recipient=recipient, existing_recipient=True
    )
    _install_subprocess_stub(monkeypatch, delegate_git=True)

    report = run_website_migration(inputs)

    assert report.status == "blocked"

    _install_subprocess_stub(monkeypatch, delegate_git=True)
    report = run_website_migration(inputs)

    assert report.status == "blocked"
    clean_checks = [
        check
        for check in report.preflight_checks
        if check.name == "existing-recipient-clean-tree"
    ]
    assert clean_checks and clean_checks[-1].status == "failed"

    manual_calls = _install_subprocess_stub(
        monkeypatch,
        delegate_git=True,
        on_command=_materialize_delta_migration(
            "properties",
            delta_name="0001_initial.py",
            dependencies="[]",
        ),
    )
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            manual_continuation=True,
        )
    )

    assert report.status == "ready", report.blockers
    assert (recipient / "properties" / "migrations" / "0001_initial.py").is_file()
    argv_list = [argv for argv, _cwd in manual_calls]
    makemigrations_at = [
        index for index, argv in enumerate(argv_list) if "makemigrations" in argv
    ]
    check_at = [index for index, argv in enumerate(argv_list) if "--check" in argv]
    migrate_at = argv_list.index(("poetry", "run", "python", "manage.py", "migrate"))
    assert makemigrations_at and check_at
    assert makemigrations_at[0] < check_at[0] < migrate_at


def _write_minimal_django_project(
    root: Path,
    *,
    models_body: str,
    slug_field: str = "models.CharField(max_length=200)",
) -> None:
    """Write a minimal real Django project with one project app."""
    app = root / "properties"
    (app / "migrations").mkdir(parents=True)
    (app / "__init__.py").write_text("")
    (app / "migrations" / "__init__.py").write_text("")
    (app / "models.py").write_text(
        "from django.db import models\n\n\nclass Property(models.Model):\n"
        + models_body
    )
    (app / "migrations" / "0001_initial.py").write_text(
        _migration_text(
            operations=(
                "operations = [migrations.CreateModel(\n"
                "        name='Property',\n"
                "        fields=[\n"
                "            ('id', models.BigAutoField(primary_key=True)),\n"
                f"            ('slug', {slug_field}),\n"
                "        ],\n"
                "    )]"
            ),
            prefix="from django.db import models\n",
        )
    )
    (root / "manage.py").write_text(
        "import os\n"
        "import sys\n"
        "from django.core.management import execute_from_command_line\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'mini_settings')\n"
        "    execute_from_command_line(sys.argv)\n"
    )
    (root / "mini_settings.py").write_text(
        "SECRET_KEY = 'test'\n"
        "INSTALLED_APPS = ['django.contrib.contenttypes', 'properties']\n"
        "DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}\n"
        "DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'\n"
    )


def test_real_makemigrations_manual_decision_deltas_fail_closed_on_devnull(
    tmp_path: Path,
) -> None:
    """The real command cannot answer prompts with stdin closed, and writes nothing."""
    scenarios = {
        "rename": {
            "models_body": "    title = models.CharField(max_length=200)\n",
        },
        "non_null_addition": {
            "models_body": (
                "    slug = models.CharField(max_length=200)\n"
                "    code = models.CharField(max_length=50)\n"
            ),
        },
        "nullable_to_non_null": {
            "models_body": "    slug = models.CharField(max_length=200)\n",
            "slug_field": "models.CharField(max_length=200, null=True)",
        },
    }
    for name, kwargs in scenarios.items():
        root = tmp_path / name
        root.mkdir()
        _write_minimal_django_project(root, **kwargs)
        before = sorted(
            path.name for path in (root / "properties" / "migrations").glob("*.py")
        )

        result = subprocess.run(
            [sys.executable, "manage.py", "makemigrations", "properties"],
            cwd=root,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=120,
        )

        combined = result.stdout + result.stderr
        assert result.returncode != 0, (name, combined)
        assert "EOFError" in combined, (name, combined)
        assert (
            sorted(
                path.name for path in (root / "properties" / "migrations").glob("*.py")
            )
            == before
        ), name


def test_real_makemigrations_rename_refuses_through_the_public_entry(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A rename delta runs the real command, refuses, and never reaches migrate."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    app_dir = donor / "properties"
    (app_dir / "models.py").write_text(
        "from django.db import models\n"
        "\n"
        "\n"
        "class Property(models.Model):\n"
        "    title = models.CharField(max_length=200)\n"
    )
    _write_migrations(
        app_dir,
        {
            "__init__.py": "",
            "0001_initial.py": _migration_text(
                operations=(
                    "operations = [migrations.CreateModel(\n"
                    "        name='Property',\n"
                    "        fields=[\n"
                    "            ('id', models.BigAutoField(primary_key=True)),\n"
                    "            ('slug', models.CharField(max_length=200)),\n"
                    "        ],\n"
                    "    )]"
                ),
                prefix="from django.db import models\n",
            ),
        },
    )
    real_run = subprocess.run
    calls: list[tuple[tuple[str, ...], Path]] = []
    real_results: list[subprocess.CompletedProcess] = []

    def fake_run(command, cwd=None, **kwargs):
        command_tuple = tuple(command)
        working_dir = Path(str(cwd)) if cwd is not None else Path.cwd()
        calls.append((command_tuple, working_dir))
        if command_tuple[:1] == ("docker",):
            return _docker_verification_result(command_tuple)
        if "shell" in command_tuple:
            return subprocess.CompletedProcess(
                command_tuple,
                0,
                stdout=(
                    'QS_INVENTORY={"apps": {"auth": ["0001_initial"], '
                    '"properties": ["0001_initial"]}, '
                    '"auth_user_model": "auth.User"}\n'
                ),
                stderr="",
            )
        if "makemigrations" in command_tuple and "--check" not in command_tuple:
            result = real_run(
                [sys.executable, "manage.py", "makemigrations", "properties"],
                cwd=working_dir,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=120,
            )
            real_results.append(result)
            return result
        return subprocess.CompletedProcess(
            command_tuple, 0, stdout="stub stdout", stderr=""
        )

    monkeypatch.setattr(subprocess, "run", fake_run)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert any(
        "stdin closed" in blocker and "manual decision" in blocker
        for blocker in report.blockers
    )
    assert ("poetry", "run", "python", "manage.py", "migrate") not in [
        argv for argv, _cwd in calls
    ]
    assert real_results
    combined = "".join(
        (result.stdout or "") + (result.stderr or "") for result in real_results
    )
    assert "EOFError" in combined, combined
    recipient_migrations = recipient / "properties" / "migrations"
    assert {path.name for path in recipient_migrations.glob("*.py")} == {
        "__init__.py",
        "0001_initial.py",
    }
    assert (recipient_migrations / "0001_initial.py").read_bytes() == (
        app_dir / "migrations" / "0001_initial.py"
    ).read_bytes()


def test_manual_continuation_dry_run_previews_the_continuation_plan(
    project_pair: tuple[Path, Path],
) -> None:
    """The preview shows continuation stations, never the fresh-first copies."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    _write_bap_shape_migrations(donor / "properties")

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            manual_continuation=True,
        )
    )

    steps = [action.step for action in report.planned_actions]
    assert "manual-continuation-promotion-journal" in steps
    assert "prove-donor-migration-completeness" in steps
    assert "manual-continuation-pending-carry" in steps
    assert "register-and-mount-project-owned-apps" in steps
    assert "copy-project-owned-apps" not in steps
    assert "write-handoff-prompt" in steps
    assert steps.index("manual-continuation-promotion-journal") < steps.index(
        "prove-donor-app-source-complete"
    )
    assert steps.index("prove-donor-app-source-complete") < steps.index(
        "prove-donor-migration-completeness"
    )
    assert steps.index("prove-donor-migration-completeness") < steps.index(
        "replay-carry-stations"
    )
    assert steps.index("replay-carry-stations") < steps.index(
        "manual-continuation-pending-carry"
    )
    assert steps.index("manual-continuation-pending-carry") < steps.index(
        "register-and-mount-project-owned-apps"
    )
    assert steps.index("register-and-mount-project-owned-apps") < steps.index(
        "run-verification-stack"
    )
    assert all(
        step.step != "perform-fresh-first-file-copy-sequence"
        for step in report.skipped_steps
    )
    stack_action = next(
        action
        for action in report.planned_actions
        if action.step == "run-verification-stack"
    )
    commands = stack_action.commands
    bound_at = next(index for index, c in enumerate(commands) if "Recipient-bound" in c)
    generation_at = next(
        index
        for index, c in enumerate(commands)
        if "makemigrations" in c and "--check" not in c
    )
    reproof_at = next(
        index for index, c in enumerate(commands) if "Manual completeness" in c
    )
    check_at = next(index for index, c in enumerate(commands) if "--check" in c)
    migrate_at = next(
        index for index, c in enumerate(commands) if "manage.py migrate" in c
    )
    assert bound_at < generation_at < reproof_at < check_at < migrate_at
    assert any(
        action.action == "review-manual-continuation-plan"
        for action in report.pending_manual_actions
    )
    journal_action = next(
        action
        for action in report.planned_actions
        if action.step == "manual-continuation-promotion-journal"
    )
    assert not any(
        "Classify the promotion journal" in command
        for command in journal_action.commands
    )
    assert not any(
        "classifies it under the promotion lock" in action.rule
        or "journal classification" in action.detail
        or "proves completeness and journal state" in action.rule
        for action in report.pending_manual_actions
    )
    assert not (recipient / "properties").exists()
    assert not (recipient / "MIGRATION_PROMPT.md").exists()


def test_manual_continuation_dry_run_omits_inapplicable_guards(
    project_pair: tuple[Path, Path],
) -> None:
    """No-generation previews omit guards; no-history previews omit the loader proof."""
    donor, recipient = project_pair

    def stack_commands(report):
        action = next(
            item
            for item in report.planned_actions
            if item.step == "run-verification-stack"
        )
        return action.commands

    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            manual_continuation=True,
        )
    )
    commands = stack_commands(report)
    assert not any("Recipient-bound" in command for command in commands)
    assert not any("Manual completeness re-proof" in command for command in commands)
    step_names = [action.step for action in report.planned_actions]
    assert "prove-donor-migration-completeness" not in step_names
    assert "prove-donor-app-source-complete" not in step_names
    assert "register-and-mount-project-owned-apps" not in step_names
    assert "replay-carry-stations" in step_names
    assert "write-handoff-prompt" in step_names
    assert all(
        "makemigrations --check" not in action.detail
        for action in report.pending_manual_actions
    )

    _add_project_app(donor, "properties")
    shutil.rmtree(donor / "properties" / "migrations")
    report = run_website_migration(
        WebsiteMigrationInput(
            mode="fresh-first",
            donor=donor,
            recipient=recipient,
            dry_run=True,
            manual_continuation=True,
        )
    )
    commands = stack_commands(report)
    assert not any("Recipient-bound" in command for command in commands)
    step_names = [action.step for action in report.planned_actions]
    assert "prove-donor-app-source-complete" in step_names
    assert "prove-donor-migration-completeness" not in step_names
    generation_at = next(
        index
        for index, command in enumerate(commands)
        if "makemigrations" in command and "--check" not in command
    )
    # No carried history: the live re-proof checks no carried apps, so the
    # preview omits it while keeping the clean check before migrate.
    assert not any("Manual completeness" in command for command in commands)
    check_at = next(
        index for index, command in enumerate(commands) if "--check" in command
    )
    migrate_at = next(
        index
        for index, command in enumerate(commands)
        if "manage.py migrate" in command
    )
    assert generation_at < check_at < migrate_at


def test_iterate_validates_donor_apps_before_regeneration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Malformed donor app code must block before the recipient is replaced."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    _add_project_app(donor, "properties")
    (donor / "properties" / "apps.py").write_text("class Invalid(:\n")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    (recipient / "keep.txt").write_text("keep\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert (recipient / "keep.txt").read_text() == "keep\n"
    assert not [call for call in calls if call[0][:2] == ("quickscale", "apply")]


def test_iterate_blocks_malformed_donor_dependency_metadata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The donor manifest's dependency metadata is validated before apply runs."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    manifest_path = donor / "frontend" / "package.json"
    data = json.loads(manifest_path.read_text())
    data["dependencies"]["axios"] = 17
    manifest_path.write_text(json.dumps(data, indent=2) + "\n")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    (recipient / "keep.txt").write_text("keep\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert (recipient / "keep.txt").read_text() == "keep\n"
    assert not [call for call in calls if call[0][:2] == ("quickscale", "apply")]


def test_iterate_blocks_null_donor_dependency_section(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An explicitly null dependency section is malformed, not absent."""
    donor = _generate_project(tmp_path / "donor-root", "iterate-donor")
    manifest_path = donor / "frontend" / "package.json"
    data = json.loads(manifest_path.read_text())
    data["dependencies"] = None
    manifest_path.write_text(json.dumps(data, indent=2) + "\n")
    recipient = tmp_path / "recipient"
    recipient.mkdir()
    (recipient / "quickscale.yml").write_text("previous recipient\n")
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="iterate", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert (recipient / "quickscale.yml").read_text() == "previous recipient\n"
    assert calls == []
    assert not _iterate_stage_dir(recipient).exists()


def test_missing_installed_apps_sentinel_blocks_before_any_mutation(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    settings_path = recipient / "beta_site" / "settings" / "base.py"
    settings_path.write_text(
        settings_path.read_text().replace("    # Add your apps here\n", "")
    )
    calls = _install_subprocess_stub(monkeypatch)

    report = run_website_migration(
        WebsiteMigrationInput(mode="fresh-first", donor=donor, recipient=recipient)
    )

    assert report.status == "blocked"
    assert report.changed_files == []
    assert calls == []
    assert any("sentinel" in blocker for blocker in report.blockers)
    assert not (recipient / "properties").exists()


@pytest.mark.parametrize("link_kind", ["symlink", "hardlink"])
def test_registration_never_writes_through_a_linked_settings_file(
    project_pair: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
    link_kind: str,
) -> None:
    """A linked recipient settings file must be replaced, not written through."""
    donor, recipient = project_pair
    _add_project_app(donor, "properties")
    donor_settings = donor / "beta_site" / "settings" / "base.py"
    donor_bytes = donor_settings.read_bytes()
    recipient_settings = recipient / "beta_site" / "settings" / "base.py"
    recipient_settings.unlink()
    if link_kind == "symlink":
        recipient_settings.symlink_to(donor_settings)
    else:
        recipient_settings.hardlink_to(donor_settings)

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    assert donor_settings.read_bytes() == donor_bytes
    assert not recipient_settings.is_symlink()
    assert recipient_settings.stat().st_nlink == 1
    assert '"properties",' in recipient_settings.read_text()


def test_insert_dependency_entries_expands_an_empty_object() -> None:
    text = (
        '{\n  "dependencies": {},\n'
        '  "devDependencies": {\n    "vite": "^1.0.0"\n  }\n}\n'
    )
    updated = _insert_dependency_entries(text, "dependencies", {"axios": "^1.7.0"})
    data = json.loads(updated)
    assert data["dependencies"] == {"axios": "^1.7.0"}
    assert data["devDependencies"] == {"vite": "^1.0.0"}


def test_insert_dependency_entries_preserves_same_line_siblings() -> None:
    text = (
        '{\n  "dependencies": {}, "scripts": {"build": "vite build"},\n'
        '  "name": "x"\n}\n'
    )
    updated = _insert_dependency_entries(text, "dependencies", {"axios": "^1.7.0"})
    data = json.loads(updated)
    assert data["dependencies"] == {"axios": "^1.7.0"}
    assert data["scripts"] == {"build": "vite build"}
    assert data["name"] == "x"


def test_insert_dependency_entries_expands_a_multiline_empty_object() -> None:
    text = '{\n  "dependencies": {\n  },\n  "name": "x"\n}\n'
    updated = _insert_dependency_entries(text, "dependencies", {"axios": "^1.7.0"})
    data = json.loads(updated)
    assert data["dependencies"] == {"axios": "^1.7.0"}
    assert data["name"] == "x"


def test_insert_dependency_entries_extends_a_compact_object() -> None:
    text = '{"dependencies":{"zod":"^3.0.0"},"name":"x"}\n'
    updated = _insert_dependency_entries(text, "dependencies", {"axios": "^1.7.0"})
    data = json.loads(updated)
    assert data["dependencies"] == {"axios": "^1.7.0", "zod": "^3.0.0"}
    assert data["name"] == "x"


def test_merge_extends_an_empty_multiline_recipient_dependencies(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    donor, recipient = project_pair
    donor_manifest = donor / "frontend" / "package.json"
    donor_data = json.loads(donor_manifest.read_text())
    donor_data["devDependencies"] = {"axios": "^1.7.0"}
    donor_manifest.write_text(json.dumps(donor_data, indent=2) + "\n")
    recipient_manifest = recipient / "frontend" / "package.json"
    recipient_data = json.loads(recipient_manifest.read_text())
    recipient_data["devDependencies"] = {}
    recipient_manifest.write_text(
        json.dumps(recipient_data, indent=2).replace(
            '"devDependencies": {}', '"devDependencies": {\n  }'
        )
        + "\n"
    )

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    merged = json.loads(recipient_manifest.read_text())
    assert merged["devDependencies"] == {"axios": "^1.7.0"}


def test_merge_ignores_nested_dependency_objects(
    project_pair: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A nested ``dependencies`` key must not capture the top-level merge."""
    donor, recipient = project_pair
    _add_frontend_dependencies(donor, dependencies={"axios": "^1.7.0"})
    manifest_path = recipient / "frontend" / "package.json"
    original = json.loads(manifest_path.read_text())
    nested_dependencies = {"left-pad": "^1.0.0"}
    rebuilt = {
        "pnpm": {
            "packageExtensions": {
                "some-package@*": {"dependencies": nested_dependencies},
            }
        },
        **original,
    }
    manifest_path.write_text(json.dumps(rebuilt, indent=2) + "\n")

    report, _calls = _run_fresh_first(monkeypatch, donor, recipient)

    assert report.status == "ready", report.blockers
    merged = json.loads(manifest_path.read_text())
    assert merged["dependencies"]["axios"] == "^1.7.0"
    assert (
        merged["pnpm"]["packageExtensions"]["some-package@*"]["dependencies"]
        == nested_dependencies
    )


def test_insert_dependency_entries_requires_the_section() -> None:
    with pytest.raises(ValueError, match="no top-level 'dependencies' section"):
        _insert_dependency_entries('{\n  "name": "x"\n}\n', "dependencies", {})
