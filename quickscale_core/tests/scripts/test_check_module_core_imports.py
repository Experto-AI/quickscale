"""Tests for the ``scripts/check_module_core_imports.py`` import-linter gate.

These tests are colocated with the rest of the ``quickscale_core`` test
suite so normal ``make test-unit`` / ``make test`` flows exercise them.
The script lives under ``scripts/`` because it is a CI/build-time tool,
not a runtime dependency, but the Python API it exposes is unit-testable
in isolation.

review-driven additions:
  - CR-005: Ensure ``_is_quickscale_modules`` matches actual underscore-
    prefixed module packages (``quickscale_modules_backups`` etc.).
  - CR-006: Verify ``main()`` exits nonzero when a required scan root
    (``quickscale_modules/`` or ``quickscale_core/src/quickscale_core/``)
    is absent.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest


# ---------------------------------------------------------------------------
# Module import helper
# ---------------------------------------------------------------------------

SCRIPTS_DIR = Path(__file__).resolve().parents[3] / "scripts"
CHECKER_PATH = SCRIPTS_DIR / "check_module_core_imports.py"


def _load_checker() -> Any:
    """Import ``check_module_core_imports.py`` as a module by file path."""
    spec = importlib.util.spec_from_file_location(
        "check_module_core_imports", CHECKER_PATH
    )
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        raise RuntimeError("Could not load check_module_core_imports.py from scripts/")
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("check_module_core_imports", module)
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


# ---------------------------------------------------------------------------
# CR-005: _is_quickscale_modules — actual package matching
# ---------------------------------------------------------------------------


class TestIsQuickscaleModules:
    """``_is_quickscale_modules`` must detect dotted forms (quickscale_modules.name)
    AND actual installed package names (quickscale_modules_backups)."""

    @staticmethod
    def _is_qm(module: str | None) -> bool:
        """Wrapper to avoid descriptor-binding issues with staticmethod lookup."""
        return checker._ModulesImportLinterVisitor._is_quickscale_modules(module)

    @pytest.mark.parametrize(
        "module",
        [
            "quickscale_modules",
            "quickscale_modules.auth",
            "quickscale_modules.backups",
            "quickscale_modules.social",
            "quickscale_modules.storage",
            "quickscale_modules.notifications",
        ],
    )
    def test_dotted_form_matches(self, module: str) -> None:
        assert self._is_qm(module), f"Dotted form {module!r} should match"

    @pytest.mark.parametrize(
        "module",
        [
            "quickscale_modules_auth",
            "quickscale_modules_backups",
            "quickscale_modules_social",
            "quickscale_modules_storage",
            "quickscale_modules_notifications",
            "quickscale_modules_listings",
            "quickscale_modules_blog",
            "quickscale_modules_forms",
            "quickscale_modules_crm",
        ],
    )
    def test_underscore_package_matches(self, module: str) -> None:
        """CR-005 regression: underscore-prefixed actual packages must match."""
        assert self._is_qm(module), f"Underscore package {module!r} should match"

    @pytest.mark.parametrize(
        "module",
        [
            None,
            "",
            "quickscale",
            "quickscale_core",
            "quickscale_core.runtime",
            "quickscale_cli",
            "os",
            "django",
            "some_other_package",
        ],
    )
    def test_non_quickscale_modules_does_not_match(self, module: str | None) -> None:
        assert not self._is_qm(module), f"Non-module {module!r} should not match"


# ---------------------------------------------------------------------------
# CR-005: AST visitor — actual import statements
# ---------------------------------------------------------------------------


class TestModulesImportLinterVisitor:
    """Integration-level tests that the linter visitor detects real
    ``import quickscale_modules_<name>`` statements."""

    def _collect(self, source: str) -> list[tuple[int, str]]:
        import ast

        tree = ast.parse(source)
        visitor = checker._ModulesImportLinterVisitor()
        visitor.visit(tree)
        return visitor.violations

    def test_dotted_import_caught(self) -> None:
        violations = self._collect("import quickscale_modules.auth")
        assert len(violations) == 1
        assert violations[0][1] == "quickscale_modules.auth"

    def test_underscore_package_import_caught(self) -> None:
        """CR-005 regression: ``import quickscale_modules_backups`` is caught."""
        violations = self._collect("import quickscale_modules_backups")
        assert len(violations) == 1
        assert violations[0][1] == "quickscale_modules_backups"

    def test_underscore_package_from_import_caught(self) -> None:
        """CR-005 regression: ``from quickscale_modules_backups import ...``."""
        violations = self._collect("from quickscale_modules_backups import something")
        assert len(violations) == 1
        assert violations[0][1] == "quickscale_modules_backups"

    def test_multiple_underscore_imports_caught(self) -> None:
        violations = self._collect(
            "import quickscale_modules_auth, quickscale_modules_backups"
        )
        assert len(violations) == 2

    def test_core_import_not_caught(self) -> None:
        violations = self._collect("import quickscale_core.runtime")
        assert len(violations) == 0

    def test_stdlib_import_not_caught(self) -> None:
        violations = self._collect("import os\nimport sys\nfrom pathlib import Path")
        assert len(violations) == 0


# ---------------------------------------------------------------------------
# CR-006: Missing-root fail-hard behavior
# ---------------------------------------------------------------------------


class TestMainMissingRoot:
    """``main()`` must return nonzero when either required scan root is absent."""

    def test_both_roots_missing_returns_nonzero(self, tmp_path: Path) -> None:
        """When neither modules nor core source exists, main returns 1."""
        exit_code = checker.main([str(tmp_path)])
        assert exit_code != 0, "Expected nonzero exit when both scan roots are missing"

    def test_modules_root_missing_returns_nonzero(self, tmp_path: Path) -> None:
        """When only core source exists but modules is absent, main returns 1."""
        core_src = tmp_path / "quickscale_core" / "src" / "quickscale_core"
        core_src.mkdir(parents=True)
        (core_src / "__init__.py").write_text("# core\n", encoding="utf-8")

        exit_code = checker.main([str(tmp_path)])
        assert exit_code != 0, "Expected nonzero exit when modules root is missing"

    def test_core_src_missing_returns_nonzero(self, tmp_path: Path) -> None:
        """When only modules exists but core src is absent, main returns 1."""
        mod_dir = tmp_path / "quickscale_modules" / "test_mod" / "src"
        mod_dir.mkdir(parents=True)

        exit_code = checker.main([str(tmp_path)])
        assert exit_code != 0, "Expected nonzero exit when core source root is missing"

    def test_both_roots_present_returns_zero(self, tmp_path: Path) -> None:
        """When both roots exist with no violations, main returns 0."""
        core_src = tmp_path / "quickscale_core" / "src" / "quickscale_core"
        core_src.mkdir(parents=True)
        (core_src / "__init__.py").write_text("# core\n", encoding="utf-8")

        mod_dir = tmp_path / "quickscale_modules" / "test_mod" / "src"
        mod_dir.mkdir(parents=True)
        mod_pkg = mod_dir / "quickscale_modules_test_mod"
        mod_pkg.mkdir(parents=True)
        (mod_pkg / "__init__.py").write_text(
            "import quickscale_core.runtime\n", encoding="utf-8"
        )

        exit_code = checker.main([str(tmp_path)])
        assert exit_code == 0, (
            f"Expected zero exit when both roots present, got {exit_code}"
        )


class TestSourceInspectionFailures:
    """Read and AST failures in both scan directions must fail closed."""

    @pytest.mark.parametrize(
        ("direction", "failure_kind"),
        [
            ("module", "read"),
            ("module", "parse"),
            ("core", "read"),
            ("core", "parse"),
        ],
    )
    def test_source_failure_reports_path_and_returns_nonzero(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
        direction: str,
        failure_kind: str,
    ) -> None:
        core_src = tmp_path / "quickscale_core" / "src" / "quickscale_core"
        core_src.mkdir(parents=True)
        core_file = core_src / "broken.py"
        core_file.write_text("import os\n", encoding="utf-8")

        module_src = tmp_path / "quickscale_modules" / "test_mod" / "src"
        module_src.mkdir(parents=True)
        module_file = module_src / "broken.py"
        module_file.write_text("import os\n", encoding="utf-8")

        target = module_file if direction == "module" else core_file
        if failure_kind == "parse":
            target.write_text("def broken(:\n", encoding="utf-8")
        else:
            original_read_text = Path.read_text

            def _fail_target_read(path: Path, *args: object, **kwargs: object) -> str:
                if path == target:
                    raise OSError("simulated unreadable source")
                return original_read_text(path, *args, **kwargs)

            monkeypatch.setattr(Path, "read_text", _fail_target_read)

        exit_code = checker.main([str(tmp_path)])

        captured = capsys.readouterr()
        assert exit_code != 0
        assert str(target) in captured.err
        expected = "read failed" if failure_kind == "read" else "AST parse failed"
        assert expected in captured.err


# ---------------------------------------------------------------------------
# Retired split-control diagnostics — behavior owned here
# ---------------------------------------------------------------------------


def _write_demo_module_source(root: Path, body: str) -> None:
    source = root / "quickscale_modules" / "demo" / "src"
    source.mkdir(parents=True)
    (source / "demo.py").write_text(body, encoding="utf-8")


def _write_demo_core_source(root: Path, body: str) -> None:
    source = root / "quickscale_core" / "src" / "quickscale_core"
    source.mkdir(parents=True)
    (source / "__init__.py").write_text(body, encoding="utf-8")


def test_missing_scan_roots_keep_exact_messages(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A repository without either scan root keeps its exact diagnostics."""
    assert checker.main([str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        f"ERROR: Required scan root not found: {tmp_path / 'quickscale_modules'}; "
        "cannot perform forward direction scan.",
        f"ERROR: Required scan root not found: "
        f"{tmp_path / 'quickscale_core' / 'src' / 'quickscale_core'}; "
        "cannot perform reverse direction scan.",
        "ERROR: One or more required scan roots were not found; gate cannot verify the boundary.",
    ]
    assert captured.out == ""


def test_clean_repository_keeps_exact_success_output(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A boundary-respecting repository keeps its exact success text."""
    _write_demo_module_source(
        tmp_path, "from quickscale_core.runtime import settings\n"
    )
    _write_demo_core_source(tmp_path, "import django\n")
    assert checker.main([str(tmp_path)]) == 0
    assert capsys.readouterr().out == (
        "All imports respect the core↔module boundary:\n"
        "  • Module code imports only from the public runtime facades.\n"
        "  • Core source has zero imports from quickscale_modules.\n"
    )


def test_forward_violation_keeps_exact_lines_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A disallowed module import keeps its exact lines and exit code."""
    _write_demo_module_source(
        tmp_path, "from quickscale_core.dr_engine import adapter\n"
    )
    _write_demo_core_source(tmp_path, "import django\n")
    assert checker.main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "[demo] Core import boundary violations:\n"
        "  demo.py:1  quickscale_core.dr_engine\n"
        "\n"
        "1 import boundary violation(s) found.\n"
        "Module code must import from one of: "
        "quickscale_core.runtime, quickscale_core.runtime.manifest\n"
        "All module code must use the public quickscale_core.runtime facade.\n"
        "Core source must not import from quickscale_modules at all.\n"
    )


def test_reverse_violation_keeps_exact_lines_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A core import of a module keeps its exact lines and exit code."""
    _write_demo_module_source(tmp_path, "import django\n")
    _write_demo_core_source(tmp_path, "from quickscale_modules.auth import views\n")
    assert checker.main([str(tmp_path)]) == 1
    assert capsys.readouterr().out == (
        "Core source import boundary violations (quickscale_modules prohibited):\n"
        "  __init__.py:1  quickscale_modules.auth\n"
        "\n"
        "1 import boundary violation(s) found.\n"
        "Module code must import from one of: "
        "quickscale_core.runtime, quickscale_core.runtime.manifest\n"
        "All module code must use the public quickscale_core.runtime facade.\n"
        "Core source must not import from quickscale_modules at all.\n"
    )


def test_unreadable_source_keeps_fail_closed_diagnostic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An undecodable file keeps its exact fail-closed wording."""
    source = tmp_path / "quickscale_modules" / "demo" / "src"
    source.mkdir(parents=True)
    broken = source / "demo.py"
    broken.write_bytes(b"\xff\xfe\x00not utf-8")
    _write_demo_core_source(tmp_path, "import django\n")
    assert checker.main([str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert captured.err.splitlines() == [
        f"ERROR: Unable to inspect {broken}: read failed: "
        "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte",
        "ERROR: 1 source file(s) could not be inspected; gate cannot verify the boundary.",
    ]


def test_syntax_error_source_keeps_fail_closed_diagnostic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A syntactically invalid file keeps its exact fail-closed wording."""
    source = tmp_path / "quickscale_modules" / "demo" / "src"
    source.mkdir(parents=True)
    broken = source / "demo.py"
    broken.write_text("def broken(:\n", encoding="utf-8")
    _write_demo_core_source(tmp_path, "import django\n")
    assert checker.main([str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert captured.err.splitlines()[0].startswith(
        f"ERROR: Unable to inspect {broken}: AST parse failed:"
    )
    assert captured.err.splitlines()[-1] == (
        "ERROR: 1 source file(s) could not be inspected; gate cannot verify the boundary."
    )
