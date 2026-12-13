"""Candidate wheels supersede committed wheel pins during repin sync.

A wheel-pinned project (the migrated-site shape) must be able to upgrade
its ``quickscale-core``/``quickscale-ui`` pins when a wheelhouse stages a
newer candidate wheel, in both the project pyproject and the embedded
module pyprojects.  Without a superseding candidate the committed wheel
stays, and an older candidate never downgrades it.
"""

from pathlib import Path

import pytest

from quickscale_cli.utils._dependency_io import DependencySyncError
from quickscale_cli.utils._dependency_sync_ops import sync_project_module_dependencies


def _make_project(tmp_path: Path, wheels: dict[str, bytes]) -> Path:
    project = tmp_path / "myproject"
    project.mkdir()
    (project / "myproject").mkdir()
    (project / "myproject" / "__init__.py").write_text("")
    wheels_dir = project / ".quickscale" / "wheels"
    wheels_dir.mkdir(parents=True)
    for filename, payload in wheels.items():
        (wheels_dir / filename).write_bytes(payload)
    return project


def _write_module(project: Path, pyproject_content: str) -> None:
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    manifest = 'name: backups\nversion: "0.90.0"\ndependencies:\n  - quickscale-core\n'
    (module_dir / "module.yml").write_text(manifest)
    (module_dir / "pyproject.toml").write_text(pyproject_content)


def _wheelhouse(tmp_path: Path, filename: str) -> Path:
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / filename).write_bytes(b"candidate")
    return wheelhouse


def _module_pyproject(core_entry: str) -> str:
    return (
        "[project]\n"
        'name = "quickscale-module-backups"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        f"quickscale-core = {core_entry}\n"
    )


def _project_pyproject(core_entry: str) -> str:
    return (
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'Django = "^6.0"\n'
        f"quickscale-core = {core_entry}\n"
    )


def test_repin_supersedes_existing_wheel_pin_with_newer_candidate(
    tmp_path, monkeypatch
) -> None:
    """A newer staged candidate wheel replaces the committed wheel pin."""
    existing = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{existing}"}}')
    )
    _write_module(project, _module_pyproject('">=0.90.0,<0.91.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == ["quickscale-core"]
    content = (project / "pyproject.toml").read_text()
    assert f'quickscale-core = {{path = ".quickscale/wheels/{candidate}"}}' in content
    assert (project / ".quickscale" / "wheels" / candidate).read_bytes() == b"candidate"


def test_repin_keeps_newer_existing_wheel_over_older_candidate(
    tmp_path, monkeypatch
) -> None:
    """An older staged candidate never downgrades a committed wheel pin."""
    existing = "quickscale_core-0.90.0-py3-none-any.whl"
    candidate = "quickscale_core-0.89.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    original = f'{{path = ".quickscale/wheels/{existing}"}}'
    (project / "pyproject.toml").write_text(_project_pyproject(original))
    _write_module(project, _module_pyproject('">=0.90.0,<0.91.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    assert f"quickscale-core = {original}" in (project / "pyproject.toml").read_text()
    # The rejected candidate is never staged into the project wheel cache.
    assert not (project / ".quickscale" / "wheels" / candidate).exists()


def test_repin_same_wheel_candidate_is_a_noop(tmp_path, monkeypatch) -> None:
    """A candidate naming the pinned wheel file changes neither pin nor bytes."""
    existing = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"baseline"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{existing}"}}')
    )
    _write_module(project, _module_pyproject('">=0.90.0,<0.91.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, existing)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    pinned = project / ".quickscale" / "wheels" / existing
    assert pinned.read_bytes() == b"baseline"


def test_add_only_sync_preserves_existing_wheel_pins(tmp_path, monkeypatch) -> None:
    """Without repin mode, neither project nor module wheel pins move or stage."""
    existing = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    original = f'{{path = ".quickscale/wheels/{existing}"}}'
    (project / "pyproject.toml").write_text(_project_pyproject(original))
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{existing}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(project, {"backups": {}})

    assert result.updated_package_dependencies == []
    assert f"quickscale-core = {original}" in (project / "pyproject.toml").read_text()
    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert existing in module_content
    assert candidate not in module_content


def test_prerelease_candidate_never_downgrades_a_final_pin(
    tmp_path, monkeypatch
) -> None:
    """A 0.91.0rc1 candidate does not replace the committed 0.91.0 final."""
    existing = "quickscale_core-0.91.0-py3-none-any.whl"
    candidate = "quickscale_core-0.91.0rc1-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    original = f'{{path = ".quickscale/wheels/{existing}"}}'
    (project / "pyproject.toml").write_text(_project_pyproject(original))
    _write_module(project, _module_pyproject('">=0.91.0,<0.92.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    assert f"quickscale-core = {original}" in (project / "pyproject.toml").read_text()
    assert not (project / ".quickscale" / "wheels" / candidate).exists()


def test_final_candidate_supersedes_a_prerelease_pin(tmp_path, monkeypatch) -> None:
    """The 0.91.0 final supersedes a committed 0.91.0rc1 pin."""
    existing = "quickscale_core-0.91.0rc1-py3-none-any.whl"
    candidate = "quickscale_core-0.91.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{existing}"}}')
    )
    _write_module(project, _module_pyproject('">=0.91.0,<0.92.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == ["quickscale-core"]
    assert candidate in (project / "pyproject.toml").read_text()


def test_local_label_candidate_never_downgrades_a_final_pin(
    tmp_path, monkeypatch
) -> None:
    """A +local candidate orders after the final, so it never replaces it downward."""
    existing = "quickscale_core-0.91.0-py3-none-any.whl"
    candidate = "quickscale_core-0.91.0+local.1-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    original = f'{{path = ".quickscale/wheels/{existing}"}}'
    (project / "pyproject.toml").write_text(_project_pyproject(original))
    _write_module(project, _module_pyproject('">=0.91.0,<0.92.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    assert not (project / ".quickscale" / "wheels" / candidate).exists()


def test_plain_rc_never_downgrades_an_rc_post_pin(tmp_path, monkeypatch) -> None:
    """0.91.0rc1.post1 pins are never replaced by the plain 0.91.0rc1."""
    existing = "quickscale_core-0.91.0rc1.post1-py3-none-any.whl"
    candidate = "quickscale_core-0.91.0rc1-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    original = f'{{path = ".quickscale/wheels/{existing}"}}'
    (project / "pyproject.toml").write_text(_project_pyproject(original))
    _write_module(project, _module_pyproject('">=0.91.0,<0.92.0"'))
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    assert not (project / ".quickscale" / "wheels" / candidate).exists()


def test_module_unresolvable_dep_reuses_the_pinned_wheel(tmp_path, monkeypatch) -> None:
    """A module path dep reuses the pinned wheel instead of staging a rejected one."""
    existing = "quickscale_core-0.90.0-py3-none-any.whl"
    candidate = "quickscale_core-0.89.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"baseline"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{existing}"}}')
    )
    _write_module(
        project,
        _module_pyproject('{path = "../../quickscale_core", develop = true}'),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned = project / ".quickscale" / "wheels" / existing
    assert pinned.read_bytes() == b"baseline"
    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert f"../../.quickscale/wheels/{existing}" in module_content


def test_module_unresolvable_dep_never_overwrites_same_name_pin(
    tmp_path, monkeypatch
) -> None:
    """Same-name candidate bytes never replace the pinned artifact via a module."""
    existing = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"baseline"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{existing}"}}')
    )
    _write_module(
        project,
        _module_pyproject('{path = "../../quickscale_core", develop = true}'),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, existing)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned = project / ".quickscale" / "wheels" / existing
    assert pinned.read_bytes() == b"baseline"
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert f"../../.quickscale/wheels/{existing}" in module_content


def test_undeclared_ui_pin_repins_from_wheelhouse(tmp_path, monkeypatch) -> None:
    """Root lockstep pins repin even when no installed module declares UI."""
    existing_core = "quickscale_core-0.89.0-py3-none-any.whl"
    existing_ui = "quickscale_ui-0.89.0-py3-none-any.whl"
    candidate_core = "quickscale_core-0.90.0-py3-none-any.whl"
    candidate_ui = "quickscale_ui-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing_core: b"wheel", existing_ui: b"wheel"})
    (project / "pyproject.toml").write_text(
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        f'quickscale-core = {{path = ".quickscale/wheels/{existing_core}"}}\n'
        f'quickscale-ui = {{path = ".quickscale/wheels/{existing_ui}"}}\n'
    )
    _write_module(project, _module_pyproject('">=0.90.0,<0.91.0"'))
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / candidate_core).write_bytes(b"candidate")
    (wheelhouse / candidate_ui).write_bytes(b"candidate")
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(wheelhouse))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == ["quickscale-core", "quickscale-ui"]
    content = (project / "pyproject.toml").read_text()
    assert candidate_core in content
    assert candidate_ui in content


def test_resolvable_module_pin_never_overwrites_the_root_wheel(
    tmp_path, monkeypatch
) -> None:
    """A module wheel pin reuses the root-pinned artifact instead of staging over it."""
    root_wheel = "quickscale_core-0.91.0-py3-none-any.whl"
    module_wheel = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {root_wheel: b"baseline", module_wheel: b"old"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{root_wheel}"}}')
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{module_wheel}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, root_wheel)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned = project / ".quickscale" / "wheels" / root_wheel
    assert pinned.read_bytes() == b"baseline"
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert f"../../.quickscale/wheels/{root_wheel}" in module_content


def test_divergent_wheel_pins_refuse_repin_root_newest(tmp_path, monkeypatch) -> None:
    """Root-newest divergent pins refuse before any copy or pin change."""
    root_wheel = "quickscale_core-0.91.0-py3-none-any.whl"
    module_wheel = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {root_wheel: b"baseline", module_wheel: b"old"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{root_wheel}"}}')
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{module_wheel}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, module_wheel)))

    with pytest.raises(DependencySyncError, match="Conflicting quickscale-core"):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    assert (project / ".quickscale" / "wheels" / root_wheel).read_bytes() == b"baseline"
    assert (project / ".quickscale" / "wheels" / module_wheel).read_bytes() == b"old"
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert module_wheel in module_content
    assert root_wheel not in module_content


def test_divergent_wheel_pins_refuse_repin_module_newest(tmp_path, monkeypatch) -> None:
    """Module-newest divergent pins refuse before any copy or pin change."""
    root_wheel = "quickscale_core-0.89.0-py3-none-any.whl"
    module_wheel = "quickscale_core-0.91.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {root_wheel: b"baseline", module_wheel: b"old"})
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{root_wheel}"}}')
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{module_wheel}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    with pytest.raises(DependencySyncError, match="Conflicting quickscale-core"):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    assert (project / ".quickscale" / "wheels" / root_wheel).read_bytes() == b"baseline"
    assert (project / ".quickscale" / "wheels" / module_wheel).read_bytes() == b"old"
    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert module_wheel in module_content


def test_spec_root_pin_keeps_spec_when_candidate_rejected_by_module_wheel(
    tmp_path, monkeypatch
) -> None:
    """A spec-pinned root never takes a candidate a module wheel pin rejects."""
    module_wheel = "quickscale_core-0.91.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {module_wheel: b"old"})
    (project / "pyproject.toml").write_text(_project_pyproject('">=0.91.0,<0.92.0"'))
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{module_wheel}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    content = (project / "pyproject.toml").read_text()
    assert 'quickscale-core = ">=0.91.0,<0.92.0"' in content
    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert module_wheel in module_content


def test_same_name_byte_conflict_refuses_before_copy(tmp_path, monkeypatch) -> None:
    """A candidate with different bytes than a module-pinned artifact refuses."""
    root_wheel = "quickscale_core-0.89.0-py3-none-any.whl"
    module_wheel = "quickscale_core-0.91.0-py3-none-any.whl"
    project = _make_project(
        tmp_path, {root_wheel: b"root-old", module_wheel: b"module-original"}
    )
    (project / "pyproject.toml").write_text(
        _project_pyproject(f'{{path = ".quickscale/wheels/{root_wheel}"}}')
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{module_wheel}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, module_wheel)))

    with pytest.raises(DependencySyncError, match="wheel bytes"):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned = project / ".quickscale" / "wheels" / module_wheel
    assert pinned.read_bytes() == b"module-original"
    assert root_wheel in (project / "pyproject.toml").read_text()


def test_root_spec_rejection_keeps_module_wheel_pin(tmp_path, monkeypatch) -> None:
    """A root-rejected candidate never moves a module wheel pin that exists."""
    existing = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"old"})
    (project / "pyproject.toml").write_text(_project_pyproject('">=0.91.0,<0.92.0"'))
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{existing}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    result = sync_project_module_dependencies(
        project, {"backups": {}}, repin_existing=True
    )

    assert result.updated_package_dependencies == []
    assert (
        'quickscale-core = ">=0.91.0,<0.92.0"'
        in (project / "pyproject.toml").read_text()
    )
    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert existing in module_content
    assert candidate not in module_content


def test_root_spec_rejection_keeps_module_spec_when_unresolvable(
    tmp_path, monkeypatch
) -> None:
    """A root-rejected candidate never replaces an unresolvable module dep."""
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {})
    (project / "pyproject.toml").write_text(_project_pyproject('">=0.91.0,<0.92.0"'))
    _write_module(
        project,
        _module_pyproject('{path = "../../quickscale_core", develop = true}'),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    assert not (project / ".quickscale" / "wheels" / candidate).exists()
    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert candidate not in module_content
    assert 'quickscale-core = ">=0.91.0,<0.92.0"' in module_content


def test_spec_root_byte_conflict_refuses_before_copy(tmp_path, monkeypatch) -> None:
    """A spec-pinned root never overwrites a module-pinned same-name artifact."""
    pinned = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {pinned: b"module-original"})
    (project / "pyproject.toml").write_text(_project_pyproject('">=0.90.0,<0.91.0"'))
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{pinned}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, pinned)))

    with pytest.raises(DependencySyncError, match="wheel bytes"):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned_path = project / ".quickscale" / "wheels" / pinned
    assert pinned_path.read_bytes() == b"module-original"
    assert (
        'quickscale-core = ">=0.90.0,<0.91.0"'
        in (project / "pyproject.toml").read_text()
    )


def test_absent_root_byte_conflict_refuses_before_copy(tmp_path, monkeypatch) -> None:
    """An absent root entry never overwrites a module-pinned same-name artifact."""
    pinned = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {pinned: b"module-original"})
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nDjango = "^6.0"\n'
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{pinned}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, pinned)))

    with pytest.raises(DependencySyncError, match="wheel bytes"):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    pinned_path = project / ".quickscale" / "wheels" / pinned
    assert pinned_path.read_bytes() == b"module-original"
    assert "quickscale-core" not in (project / "pyproject.toml").read_text()


def _two_distribution_fixture(tmp_path: Path, ui_root_entry: str | None) -> Path:
    """A project whose core candidate publishes before its UI conflict is hit.

    The manifest declares core before UI, so a lazy per-dependency byte
    check would publish the core wheel and only then refuse the UI
    same-name byte conflict.
    """
    core_old = "quickscale_core-0.90.0-py3-none-any.whl"
    ui_pinned = "quickscale_ui-0.91.0-py3-none-any.whl"
    project = _make_project(
        tmp_path, {core_old: b"core-old", ui_pinned: b"ui-original"}
    )
    root_lines = [
        "[tool.poetry.dependencies]",
        'python = "^3.14"',
        'Django = "^6.0"',
        f'quickscale-core = {{path = ".quickscale/wheels/{core_old}"}}',
    ]
    if ui_root_entry is not None:
        root_lines.append(f"quickscale-ui = {ui_root_entry}")
    (project / "pyproject.toml").write_text("\n".join(root_lines) + "\n")
    module_dir = project / "modules" / "backups"
    module_dir.mkdir(parents=True)
    manifest = (
        'name: backups\nversion: "0.90.0"\ndependencies:\n'
        "  - quickscale-core\n  - quickscale-ui\n"
    )
    (module_dir / "module.yml").write_text(manifest)
    (module_dir / "pyproject.toml").write_text(
        "[project]\n"
        'name = "quickscale-module-backups"\n\n'
        "[tool.poetry.dependencies]\n"
        'python = "^3.14"\n'
        'quickscale-core = ">=0.90.0,<0.92.0"\n'
        f'quickscale-ui = {{path = "../../.quickscale/wheels/{ui_pinned}", develop = true}}\n'
    )
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    (wheelhouse / "quickscale_core-0.91.0-py3-none-any.whl").write_bytes(
        b"core-candidate"
    )
    (wheelhouse / ui_pinned).write_bytes(b"ui-candidate")
    return project


def _assert_no_wheel_was_published(project: Path) -> None:
    wheels = project / ".quickscale" / "wheels"
    assert not (wheels / "quickscale_core-0.91.0-py3-none-any.whl").exists()
    assert (
        wheels / "quickscale_core-0.90.0-py3-none-any.whl"
    ).read_bytes() == b"core-old"
    assert (
        wheels / "quickscale_ui-0.91.0-py3-none-any.whl"
    ).read_bytes() == b"ui-original"


def test_later_byte_conflict_refuses_before_any_copy_spec_root(
    tmp_path, monkeypatch
) -> None:
    """A UI byte conflict refuses before the earlier core wheel publishes."""
    project = _two_distribution_fixture(tmp_path, '">=0.91.0,<0.92.0"')
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(tmp_path / "wheelhouse"))
    root_before = (project / "pyproject.toml").read_text()
    module_before = (project / "modules" / "backups" / "pyproject.toml").read_text()

    with pytest.raises(
        DependencySyncError, match="Conflicting quickscale-ui wheel bytes"
    ):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    _assert_no_wheel_was_published(project)
    assert (project / "pyproject.toml").read_text() == root_before
    assert (
        project / "modules" / "backups" / "pyproject.toml"
    ).read_text() == module_before


def test_later_byte_conflict_refuses_before_any_copy_absent_root(
    tmp_path, monkeypatch
) -> None:
    """An absent UI root entry refuses before the earlier core wheel publishes."""
    project = _two_distribution_fixture(tmp_path, None)
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(tmp_path / "wheelhouse"))
    root_before = (project / "pyproject.toml").read_text()
    module_before = (project / "modules" / "backups" / "pyproject.toml").read_text()

    with pytest.raises(
        DependencySyncError, match="Conflicting quickscale-ui wheel bytes"
    ):
        sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    _assert_no_wheel_was_published(project)
    assert (project / "pyproject.toml").read_text() == root_before
    assert (
        project / "modules" / "backups" / "pyproject.toml"
    ).read_text() == module_before


def test_module_wheel_pin_repins_to_newer_candidate(tmp_path, monkeypatch) -> None:
    """Embedded module pyprojects follow the candidate wheel, not the old pin."""
    existing = "quickscale_core-0.89.0-py3-none-any.whl"
    candidate = "quickscale_core-0.90.0-py3-none-any.whl"
    project = _make_project(tmp_path, {existing: b"wheel"})
    (project / "pyproject.toml").write_text(
        '[tool.poetry.dependencies]\npython = "^3.14"\nDjango = "^6.0"\n'
    )
    _write_module(
        project,
        _module_pyproject(
            f'{{path = "../../.quickscale/wheels/{existing}", develop = true}}'
        ),
    )
    monkeypatch.setenv("QS_LOCAL_WHEELHOUSE", str(_wheelhouse(tmp_path, candidate)))

    sync_project_module_dependencies(project, {"backups": {}}, repin_existing=True)

    module_content = (project / "modules" / "backups" / "pyproject.toml").read_text()
    assert candidate in module_content
    assert existing not in module_content
