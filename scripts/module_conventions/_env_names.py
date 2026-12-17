"""
The ENV-naming guard: QS_ product variables, _QS_ tooling variables.

Implements the naming plan's guard (``docs/planning/naming-conventions.md``
§Tooling) and the roadmap's ENV rules 1-4.  It is a repository-population scan,
not a Module Conventions rule number: it reads the corpus's shipped packages and
tooling populations and reports

1. a read of a retired ``QUICKSCALE_*`` or ``RUNTIME_*`` variable;
2. a read of a QuickScale-defined database variable naming ``_DATABASE_``
   instead of ``_DB_`` (``DATABASE_URL`` is the one platform-provided name and
   is exempt);
3. a module's read of another module's ``QS_<MODULE>_*`` variable;
4. a ``_QS_*`` environment read in shipped ``src/``, and a ``QS_*`` read in
   repo tooling (scripts, CI workflows, the Makefile, and the package tests)
   that is not a product variable.

Only environment *reads* are scanned: Python ``os.environ``/``getenv``/
``setdefault`` calls, the generated templates' Python, python-decouple and
shell reads, and the tooling's shell/Makefile/workflow references.  A retired
name declared for refusal (a manifest's ``retired_settings``, the deploy
command's legacy-variable list, the website migration's classification set) is
a declaration, not a fallback read, and stays allowed.  A name computed at run
time (an f-string suffix built from a module name, e.g. the shared
``suite_database`` helper) is not statically resolvable and is left to the
module-family allowance below.  The product-variable namespace comes from
actual reads plus module-level ``*_ENV``/``*_NAME`` constants and manifest
``_env_var`` defaults, so a placeholder token is not a product name.  Adoption
text in ``project_contract.yml`` and its ``data/contract_steps/*.yml`` release
files names retired variables on purpose, and the
bundled ``data/manifests/*/module.yml`` copies carry each module's
``retired_settings`` refusal text, so both are exempt from the non-Python
retired-name scan.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from scripts.module_conventions.core import (
    Corpus,
    Module,
    _attribute_chain,
    _literal,
    _parse,
    module_env_prefix,
)

#: ENV rule 4: the only platform-provided name exempt from the QuickScale rules.
PLATFORM_ENV_NAMES: frozenset[str] = frozenset({"DATABASE_URL"})

#: ENV rules 1 and 4: the deploy names retired by the rename's first slice.
RETIRED_ENV_NAMES: frozenset[str] = frozenset(
    {"RUNTIME_DATABASE_URL", "RUNTIME_DB_ROLE", "RUNTIME_DB_PASSWORD"}
)

#: ENV rule 1: the retired product prefix.
RETIRED_ENV_PREFIX = "QUICKSCALE_"

#: ENV rule 2: the database-name marker the target spelling retires.
DATABASE_NAME_MARKER = "_DATABASE_"

#: ENV rule 4: the repo-internal prefix.
TOOLING_ENV_PREFIX = "_QS_"

_ENV_TOKEN = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"(_QS_[A-Z0-9_]+|QS_[A-Z0-9_]+|QUICKSCALE_[A-Z0-9_]+"
    r"|RUNTIME_(?:DATABASE_URL|DB_ROLE|DB_PASSWORD))"
    r"(?![A-Za-z0-9_])"
)
_ENV_NAME_FULL = re.compile(r"^QS_[A-Z0-9_]+$")
_INTERNAL_ENV_TOKEN = re.compile(r"(?<![A-Za-z0-9_])(_QS_[A-Z0-9_]+)(?![A-Za-z0-9_])")
#: Shipped templates read variables through Python, decouple and shell syntax.
_TEMPLATE_READ_PATTERNS = (
    re.compile(
        r"""(?:os\.)?(?:environ\[|environ\.(?:get|setdefault)\(|getenv\()"""
        r"""\s*['"]([A-Z][A-Z0-9_]*)['"]"""
    ),
    re.compile(r"""config\(\s*['"]([A-Z][A-Z0-9_]*)['"]"""),
    re.compile(r"""\$\{?([A-Z][A-Z0-9_]*)"""),
)


def _environment_reads(text: str) -> list[tuple[int, str]] | None:
    """Return every literal environment read as ``(line, name)``, or None if unparsable."""
    try:
        tree = _parse(text)
    except SyntaxError:
        return None
    aliases = _environment_import_aliases(tree)
    reads: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        read = _environment_read(node, aliases)
        if read is not None:
            reads.append(read)
    return reads


def _environment_import_aliases(tree: ast.Module) -> tuple[set[str], set[str], set[str]]:
    """Return the names bound to ``os``, ``environ`` and ``getenv`` by the imports."""
    os_names = {"os"}
    environ_names = {"environ"}
    getenv_names = {"getenv"}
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


def _environment_read(
    node: ast.AST, aliases: tuple[set[str], set[str], set[str]]
) -> tuple[int, str] | None:
    """Return the ``(line, name)`` one AST node reads from the environment, if any."""
    os_names, environ_names, getenv_names = aliases
    if isinstance(node, ast.Subscript):
        chain = _attribute_chain(node.value)
        if chain is None or not _is_environ_path(chain, os_names, environ_names):
            return None
        name = _literal(node.slice)
        return (node.lineno, name) if isinstance(name, str) else None
    if not isinstance(node, ast.Call) or not node.args:
        return None
    if not _is_environment_call(node.func, os_names, environ_names, getenv_names):
        return None
    name = _literal(node.args[0])
    return (node.lineno, name) if isinstance(name, str) else None


def _is_environ_path(chain: tuple[str, ...], os_names: set[str], environ_names: set[str]) -> bool:
    """Return whether a chain names ``os.environ`` or one of its import aliases."""
    return (len(chain) == 1 and chain[0] in environ_names) or (
        len(chain) == 2 and chain[0] in os_names and chain[1] == "environ"
    )


def _is_environment_call(
    func: ast.expr,
    os_names: set[str],
    environ_names: set[str],
    getenv_names: set[str],
) -> bool:
    """Return whether a call reads an environment variable by name."""
    chain = _attribute_chain(func)
    if chain is None:
        return False
    if (len(chain) == 1 and chain[0] in getenv_names) or (
        len(chain) == 2 and chain[0] in os_names and chain[1] == "getenv"
    ):
        # ``getenv(name)`` / ``os.getenv(name)``.
        return True
    if len(chain) == 2 and chain[0] in environ_names:
        return chain[1] in {"get", "setdefault"}
    return (
        len(chain) == 3
        and chain[0] in os_names
        and chain[1] == "environ"
        and chain[2] in {"get", "setdefault"}
    )


def _declared_env_names(text: str) -> list[str]:
    """Return module-level string constants that name a product variable."""
    try:
        tree = _parse(text)
    except SyntaxError:
        return []
    names: list[str] = []
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        if value is None or not any(
            isinstance(target, ast.Name)
            and ("ENV" in target.id or target.id.endswith(("NAME", "NAMES")))
            for target in targets
        ):
            continue
        stack: list[ast.expr] = [value]
        while stack:
            current = stack.pop()
            if isinstance(current, ast.Constant) and isinstance(current.value, str):
                if _ENV_NAME_FULL.match(current.value):
                    names.append(current.value)
            elif isinstance(current, (ast.Tuple, ast.List, ast.Set)):
                stack.extend(current.elts)
    return names


def _template_env_reads(text: str) -> list[str]:
    """Return the environment-variable names a shipped template reads."""
    return [
        match.group(1) for pattern in _TEMPLATE_READ_PATTERNS for match in pattern.finditer(text)
    ]


def _manifest_env_defaults(module: Module) -> list[str]:
    """Return a module manifest's QuickScale-defined ``_env_var`` defaults."""
    config = module.manifest.get("config")
    if not isinstance(config, Mapping):
        return []
    names: list[str] = []
    for kind in ("mutable", "immutable"):
        options = config.get(kind)
        if not isinstance(options, Mapping):
            continue
        for key, option in options.items():
            if not isinstance(key, str) or not key.endswith("_env_var"):
                continue
            if not isinstance(option, Mapping):
                continue
            default = option.get("default")
            if isinstance(default, str) and default.startswith("QS_"):
                names.append(default)
    return names


def _product_env_names(corpus: Corpus) -> frozenset[str]:
    """Return every environment variable the shipped tree actually reads or declares."""
    names: set[str] = set()
    for _label, files, _is_module in _shipped_populations(corpus):
        for relative, text in files.items():
            if relative.endswith(".py"):
                reads = _environment_reads(text) or []
                names.update(name for _line, name in reads)
                names.update(_declared_env_names(text))
            else:
                names.update(_template_env_reads(text))
    for module in corpus.modules:
        names.update(_manifest_env_defaults(module))
    return frozenset(names)


def _module_env_prefixes(corpus: Corpus) -> tuple[str, ...]:
    """Return each shipped module's ``QS_<MODULE>_`` prefix."""
    return tuple(sorted({module_env_prefix(name) for name in corpus.module_dir_names}))


def _shipped_populations(corpus: Corpus) -> Iterator[tuple[str, Mapping[str, str], bool]]:
    """Yield ``(label, files, is_module)`` for every shipped population."""
    yield "core", corpus.core_files, False
    yield "cli", corpus.cli_files, False
    yield "product", corpus.product_files, False
    for module in corpus.modules:
        yield module.name, module.files, True


def _tooling_populations(
    corpus: Corpus,
) -> Iterator[tuple[str, Mapping[str, str], bool]]:
    """Yield ``(label, files, python_only)`` for every repo-tooling population."""
    yield "scripts", corpus.script_files, False
    yield ".github/workflows", corpus.workflow_files, False
    if corpus.makefile_text:
        yield "Makefile", {"Makefile": corpus.makefile_text}, False
    # Tests are tooling too; their non-Python fixture data is not scanned so a
    # captured old-name fixture stays readable.
    yield "tests", corpus.test_files, True
    for module in corpus.modules:
        yield f"quickscale_modules/{module.name}/tests", module.tests, True


@dataclass(frozen=True)
class _EnvRules:
    """The product namespace and module prefixes one scan compares against."""

    product_names: frozenset[str]
    module_prefixes: tuple[str, ...]


def _violation(
    name: str,
    *,
    shipped: bool,
    module: str | None,
    rules: _EnvRules,
) -> str | None:
    """Return the ENV-rule message for one referenced name, or None when accepted."""
    if name in PLATFORM_ENV_NAMES:
        return None
    if name.startswith(RETIRED_ENV_PREFIX):
        return f"reads retired {name}; QUICKSCALE_* is retired (ENV rule 1)"
    if name in RETIRED_ENV_NAMES:
        return f"reads retired deploy variable {name} (ENV rule 1)"
    if name.startswith("QS_") and DATABASE_NAME_MARKER in name:
        return f"reads {name}; database variables use _DB_, never _DATABASE_ (ENV rule 2)"
    if name.startswith(TOOLING_ENV_PREFIX):
        if shipped:
            return (
                f"reads repo-internal {name}; _QS_* is not readable from shipped src (ENV rule 4)"
            )
        return None
    if not name.startswith("QS_"):
        return None
    if module is not None:
        if name.startswith(module_env_prefix(module)):
            return None
        if name.startswith(rules.module_prefixes):
            return (
                f"reads {name}, another module's variable; module variables are "
                "QS_<MODULE>_* (ENV rule 3)"
            )
        if name in rules.product_names:
            return None
        return f"reads {name}, which no shipped declaration names (ENV rule 3)"
    if name in rules.product_names or name.startswith(rules.module_prefixes):
        return None
    if shipped:
        return f"reads {name}, which no shipped declaration names (ENV rule 1)"
    return f"reads {name}; tooling variables use _QS_* (ENV rule 4)"


def _python_file_violations(
    label: str,
    relative: str,
    text: str,
    *,
    shipped: bool,
    module: str | None,
    rules: _EnvRules,
    unparsable: str,
) -> list[str]:
    """Return one Python file's ENV findings, or its unparsable-source finding."""
    reads = _environment_reads(text)
    if reads is None:
        return [f"ENV: {label} {relative}: {unparsable}"]
    violations: list[str] = []
    for line, name in reads:
        message = _violation(name, shipped=shipped, module=module, rules=rules)
        if message is not None:
            violations.append(f"ENV: {label} {relative}:{line} {message}")
    return violations


def _is_shipped_token_reference(name: str) -> bool:
    """Return whether a non-Python shipped-file token needs the ENV-rule check."""
    return (
        name.startswith(RETIRED_ENV_PREFIX)
        or name in RETIRED_ENV_NAMES
        or name.startswith(TOOLING_ENV_PREFIX)
        or (name.startswith("QS_") and DATABASE_NAME_MARKER in name)
    )


def _shipped_text_violations(
    label: str,
    relative: str,
    text: str,
    module: str | None,
    rules: _EnvRules,
) -> list[str]:
    """Return one non-Python shipped file's ENV findings."""
    violations: list[str] = []
    for name in _template_env_reads(text):
        message = _violation(name, shipped=True, module=module, rules=rules)
        if message is not None:
            violations.append(f"ENV: {label} {relative} {message}")
    for match in _ENV_TOKEN.finditer(text):
        name = match.group(1)
        if not _is_shipped_token_reference(name):
            continue
        message = _violation(name, shipped=True, module=module, rules=rules)
        if message is not None:
            violations.append(f"ENV: {label} {relative} {message}")
    return violations


def _internal_token_violations(label: str, relative: str, text: str) -> list[str]:
    """Return every repo-internal reference found in a shipped file's text."""
    return [
        f"ENV: {label} {relative} references {match.group(1)}; "
        "_QS_* is not readable from shipped src (ENV rule 4)"
        for match in _INTERNAL_ENV_TOKEN.finditer(text)
    ]


def _shipped_file_violations(
    label: str,
    relative: str,
    text: str,
    is_module: bool,
    rules: _EnvRules,
) -> list[str]:
    """Return one shipped file's ENV findings."""
    module = label if is_module else None
    if relative.endswith(".py"):
        return _python_file_violations(
            label,
            relative,
            text,
            shipped=True,
            module=module,
            rules=rules,
            unparsable="unparsable module source",
        )
    violations: list[str] = []
    is_contract_declaration = relative.endswith(("project_contract.yml", "module.yml")) or (
        "/contract_steps/" in relative and relative.endswith(".yml")
    )
    if not is_contract_declaration:
        violations.extend(_shipped_text_violations(label, relative, text, module, rules))
    violations.extend(_internal_token_violations(label, relative, text))
    return violations


def _tooling_file_violations(
    label: str,
    relative: str,
    text: str,
    python_only: bool,
    rules: _EnvRules,
) -> list[str]:
    """Return one tooling file's ENV findings."""
    if relative.endswith(".py"):
        return _python_file_violations(
            label,
            relative,
            text,
            shipped=False,
            module=None,
            rules=rules,
            unparsable="unparsable tooling source",
        )
    if python_only:
        return []
    violations: list[str] = []
    for match in _ENV_TOKEN.finditer(text):
        message = _violation(match.group(1), shipped=False, module=None, rules=rules)
        if message is not None:
            violations.append(f"ENV: {label} {relative} {message}")
    return violations


def env_name_violations(corpus: Corpus) -> list[str]:
    """Return every ENV-naming violation over the shipped and tooling populations."""
    rules = _EnvRules(_product_env_names(corpus), _module_env_prefixes(corpus))
    violations: list[str] = []
    for label, files, is_module in _shipped_populations(corpus):
        for relative, text in files.items():
            violations.extend(_shipped_file_violations(label, relative, text, is_module, rules))
    for label, files, python_only in _tooling_populations(corpus):
        for relative, text in files.items():
            violations.extend(_tooling_file_violations(label, relative, text, python_only, rules))
    return sorted(set(violations))
