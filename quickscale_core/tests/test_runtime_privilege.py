"""Contract tests for the one runtime-owned privilege classification.

The generated launchers select a one-shot command mode with environment
variables.  ``quickscale_core.runtime.privilege`` is the only reader of the two
privilege selectors and the only declaration of the sanctioned privileged
command set; every other package imports that owner.  These tests pin the mode
precedence the organizations boot guard relies on and the single-owner
architecture.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator
from pathlib import Path

import pytest

from quickscale_core import runtime
from quickscale_core.runtime.privilege import (
    MAINTENANCE_JOB_ENV_VAR,
    PRIVILEGED_COMMANDS,
    PRIVILEGE_MODE_BYPASS,
    PRIVILEGE_MODE_NON_DB,
    PRIVILEGE_MODE_PRIVILEGED,
    PRIVILEGE_MODE_SERVING,
    SERVING_PROCESS_ENV_VAR,
    bypass_rls_enabled,
    maintenance_credentials_available,
    maintenance_job_selected,
    mark_maintenance_job,
    privilege_mode,
    privileged_command_environment,
    require_maintenance_credentials,
    serving_process_selected,
)

_ROOT = Path(__file__).resolve().parents[2]
_PRIVILEGE_SOURCE = (
    _ROOT / "quickscale_core" / "src" / "quickscale_core" / "runtime" / "privilege.py"
)
_SOURCE_ROOTS = (
    _ROOT / "quickscale_core" / "src",
    _ROOT / "quickscale_cli" / "src",
    _ROOT / "quickscale_ui" / "src",
    _ROOT / "quickscale_devtools" / "src",
    *sorted((_ROOT / "quickscale_modules").glob("*/src")),
)
_SELECTORS = frozenset(
    {
        "QS_ALLOW_BYPASSRLS",
        "QS_MAINTENANCE_JOB",
        "QS_PRIVILEGED_COMMAND",
        "QS_SERVING_PROCESS",
    }
)
_EXPECTED_COMMANDS = ("createcachetable", "migrate")
_COMMAND_VALUES = frozenset(_EXPECTED_COMMANDS)


@pytest.fixture(autouse=True)
def _clear_privilege_selectors(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep each test's mode independent of the caller's environment."""
    for name in (
        "QS_PRIVILEGED_COMMAND",
        "QS_ALLOW_BYPASSRLS",
        "QS_NON_DB_COMMAND",
    ):
        monkeypatch.delenv(name, raising=False)
    # ``delenv`` records no undo for an absent key; an empty value is the
    # unselected state and is restored after a test that writes the selector.
    for name in ("QS_SERVING_PROCESS", "QS_MAINTENANCE_JOB"):
        monkeypatch.setenv(name, "")


def _python_sources() -> Iterator[Path]:
    for root in _SOURCE_ROOTS:
        if root.is_dir():
            yield from sorted(root.rglob("*.py"))


def _os_import_names(tree: ast.Module) -> tuple[set[str], set[str], set[str]]:
    """Return the local names of ``os``, ``os.environ`` and ``os.getenv``."""
    os_names: set[str] = set()
    environ_names: set[str] = set()
    getenv_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    os_names.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name == "environ":
                    environ_names.add(alias.asname or alias.name)
                elif alias.name == "getenv":
                    getenv_names.add(alias.asname or alias.name)
    return os_names, environ_names, getenv_names


def _is_environ_expr(
    node: ast.expr,
    os_names: set[str],
    environ_names: set[str],
) -> bool:
    if isinstance(node, ast.Name):
        return node.id in environ_names
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "environ"
        and isinstance(node.value, ast.Name)
        and node.value.id in os_names
    )


def _is_os_name(node: ast.expr, os_names: set[str]) -> bool:
    return isinstance(node, ast.Name) and node.id in os_names


def _module_string_constants(tree: ast.Module) -> dict[str, str]:
    constants: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            target = node.target
            value = node.value
        else:
            continue
        if (
            isinstance(target, ast.Name)
            and isinstance(value, ast.Constant)
            and isinstance(value.value, str)
        ):
            constants[target.id] = value.value
    return constants


def _selector_name(
    node: ast.expr,
    constants: dict[str, str],
) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value if node.value in _SELECTORS else None
    if isinstance(node, ast.Name):
        value = constants.get(node.id)
        return value if value in _SELECTORS else None
    return None


def _environment_selector_reads(path: Path) -> set[str]:
    """Return every privilege selector *path* reads from the process env."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    constants = _module_string_constants(tree)
    os_names, environ_names, getenv_names = _os_import_names(tree)
    reads: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            function = node.func
            is_getenv = (
                isinstance(function, ast.Name) and function.id in getenv_names
            ) or (
                isinstance(function, ast.Attribute)
                and function.attr == "getenv"
                and _is_os_name(function.value, os_names)
            )
            is_environ_get = (
                isinstance(function, ast.Attribute)
                and function.attr == "get"
                and _is_environ_expr(function.value, os_names, environ_names)
            )
            if is_getenv or is_environ_get:
                selector = (
                    node.args[0]
                    if node.args
                    else next(
                        (
                            keyword.value
                            for keyword in node.keywords
                            if keyword.arg == "key"
                        ),
                        None,
                    )
                )
                if selector is not None:
                    name = _selector_name(selector, constants)
                    if name is not None:
                        reads.add(name)
        elif (
            isinstance(node, ast.Subscript)
            and isinstance(node.ctx, ast.Load)
            and _is_environ_expr(node.value, os_names, environ_names)
        ):
            name = _selector_name(node.slice, constants)
            if name is not None:
                reads.add(name)
    return reads


def _literal_command_set(node: ast.expr) -> frozenset[str] | None:
    if not isinstance(node, (ast.Set, ast.List, ast.Tuple)):
        return None
    values = {
        element.value
        for element in node.elts
        if isinstance(element, ast.Constant) and isinstance(element.value, str)
    }
    if len(values) != len(node.elts):
        return None
    return frozenset(values)


def _privileged_set_declaration_paths() -> set[Path]:
    """Return the files that declare the privileged-command set literally."""
    paths: set[Path] = set()
    for path in _python_sources():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "frozenset"
                and len(node.args) == 1
                and _literal_command_set(node.args[0]) == _COMMAND_VALUES
            ):
                paths.add(path)
            elif (
                isinstance(node, (ast.Set, ast.List, ast.Tuple))
                and _literal_command_set(node) == _COMMAND_VALUES
            ):
                paths.add(path)
    return paths


class TestPrivilegeMode:
    """The shared decider preserves the launcher and boot-guard contract."""

    def test_runtime_facade_exports_the_owner(self) -> None:
        assert runtime.PRIVILEGED_COMMANDS is PRIVILEGED_COMMANDS
        assert runtime.privilege_mode is privilege_mode
        assert runtime.bypass_rls_enabled is bypass_rls_enabled
        assert runtime.SERVING_PROCESS_ENV_VAR is SERVING_PROCESS_ENV_VAR
        assert runtime.MAINTENANCE_JOB_ENV_VAR is MAINTENANCE_JOB_ENV_VAR
        assert runtime.serving_process_selected is serving_process_selected
        assert runtime.maintenance_job_selected is maintenance_job_selected
        assert (
            runtime.maintenance_credentials_available
            is maintenance_credentials_available
        )
        assert runtime.mark_maintenance_job is mark_maintenance_job
        assert (
            runtime.require_maintenance_credentials is require_maintenance_credentials
        )

    def test_privileged_command_set_names_both_sanctioned_commands(self) -> None:
        assert PRIVILEGED_COMMANDS == _COMMAND_VALUES

    @pytest.mark.parametrize("command", sorted(_COMMAND_VALUES))
    def test_sanctioned_commands_are_privileged(
        self,
        command: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", command)

        assert privilege_mode() == PRIVILEGE_MODE_PRIVILEGED

    def test_bypass_flag_is_its_own_mode(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        assert bypass_rls_enabled() is True
        assert privilege_mode() == PRIVILEGE_MODE_BYPASS

    def test_any_other_bypass_value_is_not_enabled(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "true")

        assert bypass_rls_enabled() is False
        assert privilege_mode() == PRIVILEGE_MODE_SERVING

    def test_non_db_selector_is_its_own_mode(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")

        assert privilege_mode() == PRIVILEGE_MODE_NON_DB

    def test_unset_selectors_are_serving(self) -> None:
        assert bypass_rls_enabled() is False
        assert privilege_mode() == PRIVILEGE_MODE_SERVING

    @pytest.mark.parametrize("command", ["shell", "dropdb", ""])
    def test_unrecognised_privileged_command_is_not_an_escape_hatch(
        self,
        command: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", command)

        assert privilege_mode() == PRIVILEGE_MODE_SERVING

    def test_sanctioned_command_wins_over_the_bypass_flag(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("QS_PRIVILEGED_COMMAND", "migrate")
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")

        assert privilege_mode() == PRIVILEGE_MODE_PRIVILEGED

    def test_bypass_wins_over_a_non_db_selector(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The boot guard already exempts a bypassed bootstrap command."""
        monkeypatch.setenv("QS_ALLOW_BYPASSRLS", "1")
        monkeypatch.setenv("QS_NON_DB_COMMAND", "collectstatic")

        assert privilege_mode() == PRIVILEGE_MODE_BYPASS

    def test_privileged_command_environment_selects_the_command(self) -> None:
        assert privileged_command_environment("migrate") == {
            "QS_PRIVILEGED_COMMAND": "migrate",
            "QS_RUNTIME_DB_URL": "",
        }

    def test_privileged_command_environment_refuses_an_unsanctioned_command(
        self,
    ) -> None:
        with pytest.raises(ValueError, match="not a sanctioned privileged command"):
            privileged_command_environment("shell")


class TestSinglePrivilegeOwner:
    """Only the runtime module reads the selectors or declares the command set."""

    def test_only_runtime_reads_the_privilege_selectors(self) -> None:
        offenders: dict[str, list[str]] = {}
        for path in _python_sources():
            if path == _PRIVILEGE_SOURCE:
                continue
            reads = _environment_selector_reads(path)
            if reads:
                offenders[str(path.relative_to(_ROOT))] = sorted(reads)

        assert offenders == {}
        assert _environment_selector_reads(_PRIVILEGE_SOURCE) == _SELECTORS

    def test_only_runtime_declares_the_privileged_command_set(self) -> None:
        declarations = {
            str(path.relative_to(_ROOT)) for path in _privileged_set_declaration_paths()
        }

        assert declarations == {str(_PRIVILEGE_SOURCE.relative_to(_ROOT))}

    @pytest.mark.parametrize(
        "source",
        [
            'import os\n\nVALUE = os.environ.get("QS_ALLOW_BYPASSRLS")\n',
            'import os\n\nVALUE = os.getenv("QS_ALLOW_BYPASSRLS")\n',
            'import os\n\nVALUE = os.environ["QS_ALLOW_BYPASSRLS"]\n',
            (
                "import os as operating_system\n\n"
                'VALUE = operating_system.environ.get("QS_ALLOW_BYPASSRLS")\n'
            ),
            'from os import getenv\n\nVALUE = getenv("QS_ALLOW_BYPASSRLS")\n',
            'from os import getenv as read_env\n\nVALUE = read_env("QS_ALLOW_BYPASSRLS")\n',
            (
                "from os import getenv as read_env\n\n"
                'VALUE = read_env(key="QS_ALLOW_BYPASSRLS")\n'
            ),
            'from os import environ\n\nVALUE = environ.get("QS_ALLOW_BYPASSRLS")\n',
            'from os import environ as env\n\nVALUE = env["QS_ALLOW_BYPASSRLS"]\n',
        ],
    )
    def test_scanner_detects_every_environment_read_form(
        self,
        source: str,
        tmp_path: Path,
    ) -> None:
        path = tmp_path / "probe.py"
        path.write_text(source, encoding="utf-8")

        assert _environment_selector_reads(path) == {"QS_ALLOW_BYPASSRLS"}

    def test_scanner_ignores_a_delegated_mode(self, tmp_path: Path) -> None:
        path = tmp_path / "probe.py"
        path.write_text(
            "from quickscale_core.runtime import privilege_mode\n\n"
            "MODE = privilege_mode()\n",
            encoding="utf-8",
        )

        assert _environment_selector_reads(path) == set()
