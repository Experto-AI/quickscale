"""Tests for the module template override listing in ``quickscale status``."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
import yaml
from click.testing import CliRunner

from quickscale_cli.commands.status_command import status

_BLOG_APP_LABEL = "quickscale_blog"
_BLOG_PACKAGE = "quickscale_modules_blog"
_BLOG_TEMPLATE = "quickscale_blog/post_list.html"
_BLOG_TEMPLATE_BODY = "module template\n"

_BACKUPS_APP_LABEL = "quickscale_backups"
_BACKUPS_PACKAGE = "quickscale_modules_backups"
_BACKUPS_TEMPLATE = "admin/quickscale_backups/backuppolicy/change_list.html"

_STORAGE_APP_LABEL = "quickscale_storage"
_STORAGE_PACKAGE = "quickscale_modules_storage"


def _write_state(project: Path, module_names: tuple[str, ...]) -> None:
    state_directory = project / ".quickscale"
    state_directory.mkdir(parents=True)
    (state_directory / "state.yml").write_text(
        yaml.dump(
            {
                "version": "1",
                "project": {
                    "slug": "testapp",
                    "package": "testapp",
                    "theme": "showcase_react",
                    "created_at": "2026-01-01T00:00:00",
                    "last_applied": "2026-01-01T00:00:00",
                },
                "modules": {
                    name: {
                        "version": "1.0.0",
                        "commit_sha": None,
                        "embedded_at": "2026-01-01T00:00:00",
                        "options": {},
                    }
                    for name in module_names
                },
            }
        ),
        encoding="utf-8",
    )


def _write_module_manifest(project: Path, name: str) -> None:
    module_directory = project / "modules" / name
    module_directory.mkdir(parents=True)
    (module_directory / "module.yml").write_text(
        f'name: {name}\nversion: "1.0.0"\n',
        encoding="utf-8",
    )


def _write_blog_module(project: Path) -> None:
    _write_module_manifest(project, "blog")
    _write_module_template(project, _BLOG_TEMPLATE_BODY)


def _write_backups_module(project: Path) -> None:
    _write_module_manifest(project, "backups")
    package = project / "modules" / "backups" / "src" / _BACKUPS_PACKAGE
    package.mkdir(parents=True, exist_ok=True)
    (package / "apps.py").write_text(
        "from django.apps import AppConfig\n\n\n"
        "class BackupsConfig(AppConfig):\n"
        f'    name = "{_BACKUPS_PACKAGE}"\n'
        f'    label = "{_BACKUPS_APP_LABEL}"\n',
        encoding="utf-8",
    )
    template = package / "templates" / _BACKUPS_TEMPLATE
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text("backups admin template\n", encoding="utf-8")


def _write_storage_module(project: Path) -> None:
    _write_module_manifest(project, "storage")
    package = project / "modules" / "storage" / "src" / _STORAGE_PACKAGE
    package.mkdir(parents=True)
    (package / "apps.py").write_text(
        "from django.apps import AppConfig\n\n\n"
        "class StorageConfig(AppConfig):\n"
        f'    name = "{_STORAGE_PACKAGE}"\n'
        f'    label = "{_STORAGE_APP_LABEL}"\n',
        encoding="utf-8",
    )


def _write_project(project: Path, module_names: tuple[str, ...] = ("blog",)) -> None:
    """Create a project with the requested modules embedded and no overrides."""
    _write_state(project, module_names)
    if "blog" in module_names:
        _write_blog_module(project)
    if "backups" in module_names:
        _write_backups_module(project)
    if "storage" in module_names:
        _write_storage_module(project)


def _write_module_template(project: Path, body: str) -> None:
    template = (
        project
        / "modules"
        / "blog"
        / "src"
        / _BLOG_PACKAGE
        / "templates"
        / _BLOG_TEMPLATE
    )
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_text(body, encoding="utf-8")


def _write_project_override(project: Path, body: str) -> Path:
    override = project / "templates" / _BLOG_TEMPLATE
    override.parent.mkdir(parents=True, exist_ok=True)
    override.write_text(body, encoding="utf-8")
    return override


def _git(project: Path, *arguments: str) -> None:
    subprocess.run(
        ["git", *arguments],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )


def _commit_all(project: Path, message: str) -> None:
    _git(project, "add", "-A")
    _git(project, "commit", "-m", message)


def _initialise_git(project: Path) -> None:
    _git(project, "init")
    _git(project, "config", "user.name", "Template Override Test")
    _git(project, "config", "user.email", "template-override@example.com")


def _current_branch(project: Path) -> str:
    result = subprocess.run(
        ["git", "branch", "--show-current"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def test_correct_override_is_listed(tmp_path: Path, monkeypatch) -> None:
    """A project file at the module template's path is listed as an override."""
    _write_project(tmp_path)
    _write_project_override(tmp_path, "my copy\n")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert "Module Template Overrides" in result.output
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "(shadows blog)" in result.output


def test_package_named_misplaced_copy_is_warned(tmp_path: Path, monkeypatch) -> None:
    """A folder named after the module package warns that it shadows nothing."""
    _write_project(tmp_path)
    (tmp_path / "templates" / _BLOG_PACKAGE).mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_PACKAGE}" in result.output
    assert "shadows no module template" in result.output
    assert "likely misplaced" in result.output


def test_empty_app_label_folder_is_warned(tmp_path: Path, monkeypatch) -> None:
    """An empty folder named for the app label is reported as misplaced."""
    _write_project(tmp_path)
    (tmp_path / "templates" / _BLOG_APP_LABEL).mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_APP_LABEL}" in result.output
    assert "shadows no module template" in result.output


def test_app_label_folder_with_a_real_override_is_not_warned(
    tmp_path: Path, monkeypatch
) -> None:
    """A folder that contains a real override is not itself warned."""
    _write_project(tmp_path)
    _write_project_override(tmp_path, "my copy\n")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "shadows no module template" not in result.output


def test_module_without_templates_still_warns_a_package_named_copy(
    tmp_path: Path, monkeypatch
) -> None:
    """A package-named copy is warned even when the module ships no templates."""
    _write_project(tmp_path, ("storage",))
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "base.html").write_text("project shell\n", encoding="utf-8")
    misplaced = templates / _STORAGE_PACKAGE / "form.html"
    misplaced.parent.mkdir()
    misplaced.write_text("not a module template\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    misplaced_paths = {
        entry["path"] for entry in payload["drift"]["template_overrides"]["misplaced"]
    }
    assert f"templates/{_STORAGE_PACKAGE}" in misplaced_paths
    assert "templates/base.html" not in misplaced_paths


def test_misplaced_file_under_the_app_label_is_warned(
    tmp_path: Path, monkeypatch
) -> None:
    """A file under the app label that matches no module template is warned."""
    _write_project(tmp_path)
    misplaced = tmp_path / "templates" / _BLOG_APP_LABEL / "missing.html"
    misplaced.parent.mkdir(parents=True)
    misplaced.write_text("nothing shadows this\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_APP_LABEL}/missing.html" in result.output
    assert "shadows no module template" in result.output


def test_admin_app_label_folder_is_warned_from_apps_py(
    tmp_path: Path, monkeypatch
) -> None:
    """An app-label folder is recognised even when templates use admin/ first."""
    _write_project(tmp_path, ("blog", "backups"))
    (tmp_path / "templates" / _BACKUPS_APP_LABEL).mkdir(parents=True)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BACKUPS_APP_LABEL}" in result.output
    assert "shadows no module template" in result.output


def test_admin_template_override_is_listed(tmp_path: Path, monkeypatch) -> None:
    """A correctly placed admin override is listed under its template path."""
    _write_project(tmp_path, ("blog", "backups"))
    override = tmp_path / "templates" / _BACKUPS_TEMPLATE
    override.parent.mkdir(parents=True)
    override.write_text("my admin override\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BACKUPS_TEMPLATE}" in result.output
    assert "(shadows backups)" in result.output
    assert "shadows no module template" not in result.output


def test_no_overrides_prints_no_section(tmp_path: Path, monkeypatch) -> None:
    """A project without overrides prints no override section."""
    _write_project(tmp_path)
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert "Module Template Overrides" not in result.output


def test_unrelated_project_templates_are_ignored(tmp_path: Path, monkeypatch) -> None:
    """Project templates that shadow no module template are neither listed nor warned."""
    _write_project(tmp_path)
    templates = tmp_path / "templates"
    templates.mkdir()
    (templates / "base.html").write_text("project shell\n", encoding="utf-8")
    (templates / "404.html").write_text("missing\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    text_result = CliRunner().invoke(status, [])
    json_result = CliRunner().invoke(status, ["--json"])

    assert text_result.exit_code == 0
    assert "Module Template Overrides" not in text_result.output
    assert json_result.exit_code == 0
    payload = json.loads(json_result.output)
    assert payload["drift"]["template_overrides"] == {
        "overrides": [],
        "misplaced": [],
    }


def test_override_is_marked_when_the_module_template_changed(
    tmp_path: Path, monkeypatch
) -> None:
    """An override is marked when Git proves the module changed after the copy."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "update the module template")
    assert override.read_text(encoding="utf-8") == _BLOG_TEMPLATE_BODY
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])
    json_result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "differs (this copy is behind the module template)" in result.output
    payload = json.loads(json_result.output)
    entry = payload["drift"]["template_overrides"]["overrides"][0]
    assert entry["differs"] is True


def test_later_copy_edit_does_not_hide_an_earlier_module_change(
    tmp_path: Path, monkeypatch
) -> None:
    """A copy edited after the module changed is still marked as differing."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "update the module template")

    override.write_text(f"{_BLOG_TEMPLATE_BODY}<!-- local note -->\n", encoding="utf-8")
    _commit_all(tmp_path, "add a local note")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert "differs (this copy is behind the module template)" in result.output


def test_initially_custom_copy_is_marked_after_module_change_and_later_edit(
    tmp_path: Path, monkeypatch
) -> None:
    """An override customized from its first commit is still marked."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, "my custom copy\n")
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "add a customized override")

    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "update the module template")

    override.write_text("my custom copy\n<!-- local note -->\n", encoding="utf-8")
    _commit_all(tmp_path, "add a local note")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert "differs (this copy is behind the module template)" in result.output


def test_caught_up_copy_is_not_marked_after_a_local_edit(
    tmp_path: Path, monkeypatch
) -> None:
    """A copy that caught up, then got a local edit, is not behind."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "update the module template")
    monkeypatch.chdir(tmp_path)

    before_text = CliRunner().invoke(status, [])
    before_json = CliRunner().invoke(status, ["--json"])
    assert "differs (this copy is behind the module template)" in before_text.output
    before_entry = json.loads(before_json.output)["drift"]["template_overrides"][
        "overrides"
    ][0]
    assert before_entry["differs"] is True

    override.write_text("module template v2\n", encoding="utf-8")
    _commit_all(tmp_path, "catch the copy up")
    caught_text = CliRunner().invoke(status, [])
    caught_json = CliRunner().invoke(status, ["--json"])
    assert "behind the module template" not in caught_text.output
    caught_entry = json.loads(caught_json.output)["drift"]["template_overrides"][
        "overrides"
    ][0]
    assert caught_entry["differs"] is False

    override.write_text("module template v2\n<!-- local note -->\n", encoding="utf-8")
    _commit_all(tmp_path, "add a local note")
    edited_text = CliRunner().invoke(status, [])
    edited_json = CliRunner().invoke(status, ["--json"])
    assert "behind the module template" not in edited_text.output
    edited_entry = json.loads(edited_json.output)["drift"]["template_overrides"][
        "overrides"
    ][0]
    assert edited_entry["differs"] is False


def test_dangling_symlink_override_is_not_listed(tmp_path: Path, monkeypatch) -> None:
    """A dangling link resolves to no file, so it shadows nothing."""
    _write_project(tmp_path)
    link = tmp_path / "templates" / _BLOG_TEMPLATE
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(tmp_path / "missing-target.html")
    except OSError:
        pytest.skip("symbolic links are unavailable")
    monkeypatch.chdir(tmp_path)

    text_result = CliRunner().invoke(status, [])
    json_result = CliRunner().invoke(status, ["--json"])

    assert text_result.exit_code == 0
    assert "(shadows blog)" not in text_result.output
    payload = json.loads(json_result.output)
    assert payload["drift"]["template_overrides"]["overrides"] == []


def test_module_release_matching_the_copy_clears_the_mark(
    tmp_path: Path, monkeypatch
) -> None:
    """A module release that matches the copy becomes its new baseline."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, "shared content\n")
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    _write_module_template(tmp_path, "shared content\n")
    _commit_all(tmp_path, "module release matches the copy")
    override.write_text("shared content\n<!-- local note -->\n", encoding="utf-8")
    _commit_all(tmp_path, "add a local note")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "behind the module template" not in result.output


def test_readded_copy_after_a_committed_deletion_is_not_marked(
    tmp_path: Path, monkeypatch
) -> None:
    """A fresh copy after a committed deletion does not inherit older history."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    override.unlink()
    _commit_all(tmp_path, "delete the override")
    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "update the module template")
    _write_project_override(tmp_path, "custom v2 copy\n")
    _commit_all(tmp_path, "re-add a customized v2 override")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "behind the module template" not in result.output


def test_user_edited_override_is_not_marked_without_an_upstream_change(
    tmp_path: Path, monkeypatch
) -> None:
    """A copy edited after an unchanged module template is listed without the mark."""
    _write_project(tmp_path)
    override = _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "copy the module template")

    override.write_text("my own edit\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "behind the module template" not in result.output


def test_line_endings_do_not_look_like_an_upstream_change(
    tmp_path: Path, monkeypatch
) -> None:
    """A clean checkout's CRLF conversion does not mark a custom copy."""
    _write_project(tmp_path)
    (tmp_path / ".gitattributes").write_text("*.html text eol=crlf\n", encoding="utf-8")
    _write_project_override(tmp_path, "custom copy\r\n")
    _write_module_template(tmp_path, "module template\r\n")
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "custom copy")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "behind the module template" not in result.output


def test_symlinked_override_file_is_listed(tmp_path: Path, monkeypatch) -> None:
    """A project override that links to a file is listed."""
    _write_project(tmp_path)
    target = tmp_path / "project-copy.html"
    target.write_text("linked override\n", encoding="utf-8")
    link = tmp_path / "templates" / _BLOG_TEMPLATE
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symbolic links are unavailable")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output


def test_directory_symlink_override_is_listed(tmp_path: Path, monkeypatch) -> None:
    """An override Django resolves through a linked directory is listed."""
    _write_project(tmp_path)
    target_directory = tmp_path / "custom-templates" / _BLOG_APP_LABEL
    target_directory.mkdir(parents=True)
    (target_directory / "post_list.html").write_text("linked copy\n", encoding="utf-8")
    link = tmp_path / "templates" / _BLOG_APP_LABEL
    link.parent.mkdir(parents=True)
    try:
        link.symlink_to(target_directory, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are unavailable")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output


def test_alias_of_an_override_directory_does_not_hide_it(
    tmp_path: Path, monkeypatch
) -> None:
    """A second logical path to the same directory still finds the override."""
    _write_project(tmp_path)
    _write_project_override(tmp_path, "direct copy\n")
    alias = tmp_path / "templates" / "zz_alias"
    try:
        alias.symlink_to(
            tmp_path / "templates" / _BLOG_APP_LABEL, target_is_directory=True
        )
    except OSError:
        pytest.skip("symbolic links are unavailable")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, ["--json"])

    assert result.exit_code == 0
    payload = json.loads(result.output)
    entries = payload["drift"]["template_overrides"]
    assert [entry["path"] for entry in entries["overrides"]] == [
        f"templates/{_BLOG_TEMPLATE}"
    ]
    assert entries["misplaced"] == []


def test_merge_with_a_side_module_update_marks_the_override(
    tmp_path: Path, monkeypatch
) -> None:
    """A module update merged from a side branch still marks the override."""
    _write_project(tmp_path)
    _initialise_git(tmp_path)
    _commit_all(tmp_path, "initial project")

    main_branch = _current_branch(tmp_path)
    _git(tmp_path, "checkout", "-b", "side")
    _write_module_template(tmp_path, "module template v2\n")
    _commit_all(tmp_path, "side module update")
    _git(tmp_path, "checkout", main_branch)
    _write_project_override(tmp_path, _BLOG_TEMPLATE_BODY)
    _commit_all(tmp_path, "copy the module template")
    _git(tmp_path, "merge", "--no-ff", "side", "-m", "merge the side module update")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert "differs (this copy is behind the module template)" in result.output


def test_directory_symlink_cycle_terminates(tmp_path: Path, monkeypatch) -> None:
    """A linked directory cycle does not hang the listing."""
    _write_project(tmp_path)
    templates = tmp_path / "templates"
    templates.mkdir()
    try:
        (templates / "loop").symlink_to(templates, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are unavailable")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0


def test_override_marking_is_skipped_without_git_history(
    tmp_path: Path, monkeypatch
) -> None:
    """An uncommitted override is listed even when no Git history exists."""
    _write_project(tmp_path)
    _write_project_override(tmp_path, "different from the module\n")
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(status, [])

    assert result.exit_code == 0
    assert f"templates/{_BLOG_TEMPLATE}" in result.output
    assert "behind the module template" not in result.output
