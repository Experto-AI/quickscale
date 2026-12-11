"""Environment-read classifiers for the website-migration settings facade.

The facade keeps the migration preflight's public surface; these private
helpers resolve the canonical environment reads in a donor settings module so
the preflight can accept the shipped settings shape without reading values.
"""

from __future__ import annotations

import ast

from .constants import _COMMAND_SELECTOR_READ_NAMES, _RUNTIME_URL_READ_NAMES


def _dotted_expression_name(node: ast.expr) -> str | None:
    """Resolve a plain dotted attribute chain to its source text, if static."""
    parts: list[str] = []
    current: ast.expr = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    parts.append(current.id)
    return ".".join(reversed(parts))


def _config_env_read_name(node: ast.Call) -> str | None:
    """Return the URL variable name for ``config(NAME, default=None)``, if any."""
    if not (isinstance(node.func, ast.Name) and node.func.id == "config"):
        return None
    if len(node.args) != 1 or not isinstance(node.args[0], ast.Constant):
        return None
    if node.args[0].value not in _RUNTIME_URL_READ_NAMES:
        return None
    if len(node.keywords) != 1 or node.keywords[0].arg != "default":
        return None
    default = node.keywords[0].value
    if not (isinstance(default, ast.Constant) and default.value is None):
        return None
    return str(node.args[0].value)


def _os_environ_selector_read_name(node: ast.Call) -> str | None:
    """Return the selector name for ``os.environ.get(SELECTOR, "")``, if any."""
    if not (isinstance(node.func, ast.Attribute) and node.func.attr == "get"):
        return None
    if _dotted_expression_name(node.func.value) != "os.environ":
        return None
    if len(node.args) != 2 or not isinstance(node.args[0], ast.Constant):
        return None
    if node.args[0].value not in _COMMAND_SELECTOR_READ_NAMES:
        return None
    if not isinstance(node.args[1], ast.Constant) or node.args[1].value != "":
        return None
    if node.keywords:
        return None
    return str(node.args[0].value)


_RUNTIME_ENV_HELPER_READS: dict[str, str] = {
    "non_db_command": "QS_NON_DB_COMMAND",
    "privileged_command": "QS_PRIVILEGED_COMMAND",
    "runtime_database_url": "QS_RUNTIME_DB_URL",
}


def _runtime_env_helper_read_env_var(
    node: ast.expr, helper_names: set[str]
) -> str | None:
    """Return the environment variable a package-owned helper call reads.

    The check proves the imported helper spelling and the decouple ``config``
    reader; it does not execute the module, so a dynamic rebinding of either
    name is outside this static proof.
    """
    if (
        not isinstance(node, ast.Call)
        or not isinstance(node.func, ast.Name)
        or node.func.id not in helper_names
        or node.keywords
    ):
        return None
    env_var = _RUNTIME_ENV_HELPER_READS.get(node.func.id)
    if env_var is None:
        return None
    if env_var == "QS_RUNTIME_DB_URL":
        if (
            len(node.args) != 1
            or not isinstance(node.args[0], ast.Name)
            or node.args[0].id != "config"
        ):
            return None
    elif node.args:
        return None
    return env_var


def _canonical_read_env_var(node: ast.expr) -> str | None:
    """Return the environment variable a canonical read reads, if it is one."""
    if not isinstance(node, ast.Call):
        return None
    config_name = _config_env_read_name(node)
    if config_name is not None:
        return config_name
    return _os_environ_selector_read_name(node)


def _gated_database_read_env_var(node: ast.expr, serving_names: set[str]) -> str | None:
    """Return DATABASE_URL for the shipped serving-gated read, if it is one.

    The current generated production settings read the superuser URL only when
    ``process_serves_requests()`` is false, so a serving process performs no
    direct lookup.  The migration preflight accepts that shipped shape while
    refusing a gated read of any other variable or a test that is not the
    facade's serving probe.
    """
    if not isinstance(node, ast.IfExp):
        return None
    test = node.test
    if not (
        isinstance(test, ast.Call)
        and isinstance(test.func, ast.Name)
        and test.func.id in serving_names
        and not test.args
        and not test.keywords
    ):
        return None
    if not (isinstance(node.body, ast.Constant) and node.body.value is None):
        return None
    env_var = _canonical_read_env_var(node.orelse)
    return env_var if env_var == "DATABASE_URL" else None


def _assignment_read_env_var_with_helpers(
    node: ast.expr,
    serving_names: set[str],
    helper_names: set[str],
) -> str | None:
    """Return the canonical read a module assignment performs, if any."""
    env_var = _assignment_read_env_var(node, serving_names)
    if env_var is not None:
        return env_var
    return _runtime_env_helper_read_env_var(node, helper_names)


def _assignment_read_env_var(node: ast.expr, serving_names: set[str]) -> str | None:
    """Return the environment variable a module assignment reads, if any."""
    canonical = _canonical_read_env_var(node)
    if canonical is not None:
        return canonical
    return _gated_database_read_env_var(node, serving_names)
