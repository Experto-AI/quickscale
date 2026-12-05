"""
Behavioral controls for the ``check_website_migration_smoke`` gate.

The split has closed, so the frozen pre-split surface pins are retired; the
gate's exact diagnostics and its private-sibling invariant now live with the
gate's own behavior tests, so a later change cannot silently drop, reorder, or
reword them.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path

import check_website_migration_smoke as smoke
import pytest

#: ``(module, facade module name)`` for every private sibling; a sibling must
#: never import its own facade back.
SPLIT_SIBLINGS = {
    "_website_migration_smoke_cases": "check_website_migration_smoke",
    "_website_migration_smoke_support": "check_website_migration_smoke",
}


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


def test_require_keeps_its_exact_diagnostic() -> None:
    """The shared assertion helper keeps its exception and text."""
    with pytest.raises(smoke.SmokeError) as excinfo:
        smoke._require(False, "synthetic smoke failure")
    assert str(excinfo.value) == "synthetic smoke failure"


def test_fixture_generation_guard_keeps_exact_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Generating a fixture without the lock guard keeps its exact wording."""
    monkeypatch.delenv("QS_SKIP_POETRY_LOCK", raising=False)
    with pytest.raises(smoke.SmokeError) as excinfo:
        smoke._generate_project(tmp_path, "guard-probe")
    assert str(excinfo.value) == (
        "smoke fixture generation must disable real Poetry lock execution"
    )


def test_project_app_guard_keeps_exact_message(tmp_path: Path) -> None:
    """Re-writing an existing project app keeps its exact wording."""
    app = tmp_path / "properties"
    app.mkdir()
    (app / "__init__.py").write_text("")
    with pytest.raises(smoke.SmokeError) as excinfo:
        smoke._write_project_app(tmp_path, "properties")
    assert str(excinfo.value) == f"project app properties already exists in {tmp_path}"


def test_main_dispatches_every_smoke_case(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The gate entrypoint runs every smoke case with the shared environment."""
    shim_dir = tmp_path / "shims"
    shim_dir.mkdir()
    monkeypatch.setattr(smoke, "_install_verification_shims", lambda _root, _spy_log: shim_dir)
    monkeypatch.setattr(smoke, "validate_supported_source_versions", lambda: ("0.90.0",))
    case_names = (
        "_case_fresh_first",
        "_case_supported_source_versions",
        "_case_iterate",
        "_case_project_apps",
        "_case_pre_port_surfaces",
        "_case_gap_handoff",
    )
    calls: list[tuple[str, str, dict[str, str], Path]] = []
    for name in case_names:

        def record(
            root: Path, environment: dict[str, str], spy_log: Path, _name: str = name
        ) -> None:
            assert os.environ["QS_SKIP_POETRY_LOCK"] == "1"
            calls.append((_name, root.name, dict(environment), spy_log))

        monkeypatch.setattr(smoke, name, record)

    monkeypatch.setenv("QS_SKIP_POETRY_LOCK", "caller-value")
    assert smoke.main() == 0
    assert os.environ["QS_SKIP_POETRY_LOCK"] == "caller-value"

    assert [call[0] for call in calls] == list(case_names)
    assert [call[1] for call in calls] == [
        "fresh-first",
        "source-versions",
        "iterate",
        "project-apps",
        "pre-port",
        "gap-handoff",
    ]
    for _, _, environment, spy_log in calls:
        assert environment["_QS_SMOKE_SPY_LOG"] == str(spy_log)
        assert environment["PATH"].split(os.pathsep)[0] == str(shim_dir)
