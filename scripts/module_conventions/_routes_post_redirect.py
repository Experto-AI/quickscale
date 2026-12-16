"""
Rule 53's post-redirect-get mechanics.

Implementation detail of :mod:`scripts.module_conventions.rules_routes`; that
module re-exports the rule entry point, so existing import paths keep working.

The detector scans the success handlers of class-based Django views (``post``
and ``form_valid``) and refuses a direct page render from them: a successful
HTML POST must answer with a redirect, so a browser refresh cannot resubmit
the command.  A render that carries a literal 4xx/5xx status, and a return
through ``form_invalid``, are deliberate error responses and stay accepted.
Redirect and render helpers defined in the same module resolve through
their import bindings to the response they return, and a render assigned
to a variable and returned from the handler is classified too; a response
built by a helper outside the module, or returned by a function-based
view, is outside the detector, as is a package-root alias followed into
a submodule and a call-site import shadowing a file-level namespace.
DRF views are rule 9's population, and the admin and MarkdownX surfaces
keep their own contracts (rule 53 lists them).
"""

from __future__ import annotations

import ast
from pathlib import Path

from scripts.module_conventions._routes_authorization import _effective_methods
from scripts.module_conventions._routes_view_index import (
    _dotted_name,
    _view_class_index,
    _view_framework,
)
from scripts.module_conventions.core import (
    Corpus,
    Module,
    _keyword,
    _literal,
    _parse,
    _scope_nodes,
)

#: The handlers that answer a successful HTML POST: a ``post`` method runs the
#: command itself, and ``form_valid`` is the success entry point Django's
#: form views dispatch to after validation.
SUCCESS_HANDLERS = ("post", "form_valid")

_REDIRECT_CANONICAL = frozenset(
    {
        "django.shortcuts.redirect",
        "django.http.HttpResponseRedirect",
        "django.http.HttpResponsePermanentRedirect",
        "django.http.response.HttpResponseRedirect",
        "django.http.response.HttpResponsePermanentRedirect",
    }
)
_RENDER_CANONICAL = frozenset(
    {
        "django.shortcuts.render",
        "django.template.response.TemplateResponse",
        "django.template.response.SimpleTemplateResponse",
    }
)
_BINDABLE_NAMES: dict[str, frozenset[str]] = {
    "django.shortcuts": frozenset({"redirect", "render"}),
    "django.http": frozenset({"HttpResponseRedirect", "HttpResponsePermanentRedirect"}),
    "django.http.response": frozenset({"HttpResponseRedirect", "HttpResponsePermanentRedirect"}),
    "django.template.response": frozenset({"TemplateResponse", "SimpleTemplateResponse"}),
}

#: Files whose POST surfaces are not module HTML pages: Django admin views
#: (the framework owns their flow) and storage's staff-guarded MarkdownX
#: editor endpoints, whose client is the editor's XHR helper.
_EXCLUDED_FILE_NAMES = frozenset({"admin.py", "markdownx_urls.py"})


def _is_excluded_file(rel: str) -> bool:
    """Return whether *rel* is an admin or editor-AJAX surface file."""
    name = Path(rel).name
    return name in _EXCLUDED_FILE_NAMES or name.startswith("_admin")


def _bindings_from_import_from(
    node: ast.ImportFrom, names: dict[str, str], namespaces: dict[str, str]
) -> None:
    """Record the redirect/render bindings one ``from`` import creates."""
    if not node.module:
        return
    bindable = _BINDABLE_NAMES.get(node.module)
    if bindable is not None:
        for alias in node.names:
            if alias.name in bindable:
                names[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    if node.module == "django":
        for alias in node.names:
            if alias.name in {"http", "shortcuts"}:
                namespaces[alias.asname or alias.name] = f"django.{alias.name}"
    if node.module == "django.http":
        for alias in node.names:
            if alias.name == "response":
                namespaces[alias.asname or alias.name] = "django.http.response"


def _bindings_from_import(node: ast.Import, namespaces: dict[str, str]) -> None:
    """Record the response namespaces one plain ``import`` creates."""
    for alias in node.names:
        if alias.name in _BINDABLE_NAMES or alias.name == "django.http.response":
            root = alias.asname or alias.name.split(".")[0]
            namespaces[root] = alias.name if alias.asname else root
        elif alias.name == "django":
            namespaces[alias.asname or "django"] = "django"


def _response_bindings(tree: ast.Module) -> tuple[dict[str, str], dict[str, str]]:
    """Resolve a file's redirect/render names and response namespaces."""
    names: dict[str, str] = {}
    namespaces: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            _bindings_from_import_from(node, names, namespaces)
        elif isinstance(node, ast.Import):
            _bindings_from_import(node, namespaces)
    return names, namespaces


def _canonical_response(
    func: ast.expr,
    names: dict[str, str],
    namespaces: dict[str, str],
) -> str | None:
    """Return the canonical redirect/render target a call func resolves to."""
    if isinstance(func, ast.Name):
        return names.get(func.id)
    dotted = _dotted_name(func)
    if dotted is None:
        return None
    if dotted in _REDIRECT_CANONICAL or dotted in _RENDER_CANONICAL:
        return dotted
    root, _, rest = dotted.partition(".")
    if rest:
        resolved = f"{namespaces.get(root, root)}.{rest}"
        if resolved in _REDIRECT_CANONICAL or resolved in _RENDER_CANONICAL:
            return resolved
    return None


def _int_constants(tree: ast.Module) -> dict[str, int]:
    """Collect a file's module-level integer assignments."""
    constants: dict[str, int] = {}
    for node in tree.body:
        targets: list[ast.expr] = []
        value: ast.expr | None = None
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
            value = node.value
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
            value = node.value
        if isinstance(value, ast.Constant) and isinstance(value.value, int):
            if not isinstance(value.value, bool):
                for target in targets:
                    if isinstance(target, ast.Name):
                        constants[target.id] = value.value
    return constants


def _status_value(node: ast.expr | None, constants: dict[str, int]) -> int | None:
    """Read a literal or file-constant HTTP status from *node*."""
    literal = _literal(node)
    if isinstance(literal, int) and not isinstance(literal, bool):
        return literal
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None


#: Positional ``status`` argument index per render callable, matching the
#: installed Django signatures: ``render(request, template, context=None,
#: content_type=None, status=None)`` and ``TemplateResponse(request, ...)``
#: carry it fifth, while ``SimpleTemplateResponse(template, ...)`` (no
#: request argument) carries it fourth.
_POSITIONAL_STATUS_INDEX: dict[str, int] = {
    "django.shortcuts.render": 4,
    "django.template.response.TemplateResponse": 4,
    "django.template.response.SimpleTemplateResponse": 3,
}


def _render_status(
    call: ast.Call,
    canonical: str | None,
    constants: dict[str, int],
) -> int | None:
    """Return the status a render call carries, when the detector can read it."""
    status = _status_value(_keyword(call, "status"), constants)
    if status is not None:
        return status
    index = _POSITIONAL_STATUS_INDEX.get(canonical or "")
    if index is not None and len(call.args) > index:
        return _status_value(call.args[index], constants)
    return None


def _import_target_candidates(
    node: ast.ImportFrom, rel: str, known_files: frozenset[str], package_name: str
) -> dict[str, str]:
    """
    Map one ``from`` import's aliases to module-local files it binds.

    Relative imports resolve against the importing file's directory.
    Absolute imports resolve only when their root segment is this
    module's own package (``quickscale_modules_<name>``); an external
    package whose path merely ends like a local file never resolves.
    """
    bindings: dict[str, str] = {}
    if node.level:
        base = Path(rel).parent
        for _ in range(node.level - 1):
            base = base.parent
        parts = node.module.split(".") if node.module else []
        stems = [base.joinpath(*parts)] if parts else [base]
    elif node.module:
        parts = node.module.split(".")
        if parts[0] != package_name:
            return bindings
        stems = [Path(*parts[1:])] if len(parts) > 1 else [Path()]
    else:
        return bindings
    for alias in node.names:
        if alias.name == "*":
            continue
        for stem in stems:
            for candidate in (f"{stem}.py", f"{stem}/__init__.py"):
                normalized = str(Path(candidate))
                if normalized in known_files:
                    bindings[alias.asname or alias.name] = normalized
                    break
            else:
                continue
            break
    return bindings


def _local_import_bindings(
    tree: ast.Module, rel: str, known_files: frozenset[str], package_name: str
) -> dict[str, tuple[str, str]]:
    """Map local helper names to (defining file, original name) via imports."""
    bindings: dict[str, tuple[str, str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        targets = _import_target_candidates(node, rel, known_files, package_name)
        for alias in node.names:
            local_name = alias.asname or alias.name
            target_rel = targets.get(local_name)
            if target_rel is not None:
                bindings[local_name] = (target_rel, alias.name)
    return bindings


def _module_file_candidate(stem: Path, known_files: frozenset[str]) -> str | None:
    """Return the module file named by *stem*, when the module ships it."""
    for candidate in (f"{stem}.py", f"{stem}/__init__.py"):
        normalized = str(Path(candidate))
        if normalized in known_files:
            return normalized
    return None


def _local_namespace_bindings(
    tree: ast.Module, rel: str, known_files: frozenset[str], package_name: str
) -> dict[str, str]:
    """
    Map local namespace names to the same-module files they import.

    Covers ``from . import _responses``,
    ``from quickscale_modules_<name> import _responses`` (root verified
    against the scanned module's package), ``from .sub import _mod``,
    and ``import quickscale_modules_<name>._responses as _responses``.
    """
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level:
                base = Path(rel).parent
                for _ in range(node.level - 1):
                    base = base.parent
                parts = node.module.split(".") if node.module else []
                stem_dir = base.joinpath(*parts) if parts else base
            elif node.module and node.module.split(".")[0] == package_name:
                parts = node.module.split(".")[1:]
                stem_dir = Path(*parts) if parts else Path()
            else:
                continue
            for alias in node.names:
                if alias.name == "*":
                    continue
                candidate = _module_file_candidate(stem_dir / alias.name, known_files)
                if candidate is not None:
                    bindings[alias.asname or alias.name] = candidate
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if not alias.asname:
                    continue
                parts = alias.name.split(".")
                if len(parts) < 2 or parts[0] != package_name:
                    continue
                candidate = _module_file_candidate(Path(*parts[1:]), known_files)
                if candidate is not None:
                    bindings[alias.asname] = candidate
    return bindings


class _ModuleScan:
    """One module's parsed files and response-helper indexes."""

    def __init__(self, module: Module) -> None:
        self.module = module
        self.trees: dict[str, ast.Module] = {}
        self.response_names: dict[str, dict[str, str]] = {}
        self.response_namespaces: dict[str, dict[str, str]] = {}
        self.constants: dict[str, dict[str, int]] = {}
        self.functions_by_rel: dict[str, dict[str, ast.FunctionDef | ast.AsyncFunctionDef]] = {}
        for rel, text in module.files.items():
            if not rel.endswith(".py") or rel.startswith("migrations/"):
                continue
            tree = _parse(text)
            self.trees[rel] = tree
            names, namespaces = _response_bindings(tree)
            self.response_names[rel] = names
            self.response_namespaces[rel] = namespaces
            self.constants[rel] = _int_constants(tree)
            functions: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {}
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions[node.name] = node
            self.functions_by_rel[rel] = functions
        known_files = frozenset(self.trees)
        package_name = f"quickscale_modules_{module.name}"
        self.package_name = package_name
        self.import_bindings: dict[str, dict[str, tuple[str, str]]] = {
            rel: _local_import_bindings(tree, rel, known_files, package_name)
            for rel, tree in self.trees.items()
        }
        self.namespace_bindings: dict[str, dict[str, str]] = {
            rel: _local_namespace_bindings(tree, rel, known_files, package_name)
            for rel, tree in self.trees.items()
        }
        self.classes, self.view_names, self.view_bindings, _ = _view_class_index(module)
        self.methods_cache: dict[
            str, dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]]
        ] = {}

    def effective_methods(
        self, class_name: str
    ) -> dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]]:
        """Return a class's effective methods, cached per module scan."""
        if class_name not in self.methods_cache:
            self.methods_cache[class_name] = _effective_methods(class_name, self.classes)
        return self.methods_cache[class_name]

    def module_function(
        self, name: str, rel: str
    ) -> tuple[ast.FunctionDef | ast.AsyncFunctionDef, str] | None:
        """
        Resolve a module-level helper call to its defining function.

        A same-file definition wins; otherwise the call resolves only
        through an import binding to a file of this module (aliases
        included).  A bare name imported from elsewhere, or defined in a
        sibling the importing file never imported, does not resolve.
        """
        local = self.functions_by_rel.get(rel, {}).get(name)
        if local is not None:
            return local, rel
        binding = self.import_bindings.get(rel, {}).get(name)
        if binding is not None:
            target_rel, original_name = binding
            target = self.functions_by_rel.get(target_rel, {}).get(original_name)
            if target is not None:
                return target, target_rel
        return None

    def _return_classifications(
        self,
        value: ast.expr,
        assignments: dict[str, list[ast.Call]],
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[str, int | None]]:
        """Classify one returned expression, resolving assigned responses."""
        if isinstance(value, ast.Call):
            return self.classify_call(value, rel, enclosing_class, seen)
        if isinstance(value, ast.Name):
            found: list[tuple[str, int | None]] = []
            for assigned in assignments.get(value.id, []):
                found.extend(self.classify_call(assigned, rel, enclosing_class, seen))
            return found
        return []

    def _return_results(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[ast.Return, list[tuple[str, int | None]]]]:
        """
        Return each ``return`` paired with its response classifications.

        Assignments are tracked in line order: a returned variable
        classifies as the calls assigned to it earlier in the function
        (the Forms pattern of building the response, mutating it, then
        returning it).  A straight-line assignment replaces any earlier
        value; assignments inside a conditional or loop accumulate
        flow-insensitively, so a render assigned on any branch counts.
        """
        assignments: dict[str, list[ast.Call]] = {}
        results: list[tuple[ast.Return, list[tuple[str, int | None]]]] = []
        conditional_ids: set[int] = set()
        for child in _scope_nodes(node):
            if isinstance(child, (ast.If, ast.Try, ast.For, ast.AsyncFor, ast.While)):
                conditional_ids.update(id(descendant) for descendant in ast.walk(child))
        ordered = sorted(_scope_nodes(node), key=lambda child: getattr(child, "lineno", 0))
        for child in ordered:
            assigned_names: list[str] = []
            assigned_value: ast.Call | None = None
            if isinstance(child, ast.Assign) and isinstance(child.value, ast.Call):
                assigned_names = [
                    target.id for target in child.targets if isinstance(target, ast.Name)
                ]
                assigned_value = child.value
            elif (
                isinstance(child, ast.AnnAssign)
                and isinstance(child.target, ast.Name)
                and isinstance(child.value, ast.Call)
            ):
                assigned_names = [child.target.id]
                assigned_value = child.value
            if assigned_value is not None:
                for assigned_name in assigned_names:
                    if id(child) in conditional_ids:
                        assignments.setdefault(assigned_name, []).append(assigned_value)
                    else:
                        assignments[assigned_name] = [assigned_value]
            if isinstance(child, ast.Return) and child.value is not None:
                results.append(
                    (
                        child,
                        self._return_classifications(
                            child.value, assignments, rel, enclosing_class, seen
                        ),
                    )
                )
        return results

    def classify_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[str, int | None]]:
        """Return the (kind, status) of every response a function returns."""
        found: list[tuple[str, int | None]] = []
        for _return, kinds in self._return_results(node, rel, enclosing_class, seen | {id(node)}):
            found.extend(kinds)
        return found

    def _classify_super_call(self, call: ast.Call, rel: str) -> list[tuple[str, int | None]] | None:
        """Classify a ``super()`` call, or return ``None`` if it is not one."""
        func = call.func
        if not (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Call)):
            return None
        # ``super().form_valid(form)`` is Django FormView's own redirect.
        inner = func.value.func
        is_super = (isinstance(inner, ast.Name) and inner.id == "super") or (
            isinstance(inner, ast.Attribute) and inner.attr == "__class__"
        )
        if is_super and func.attr == "form_valid":
            return [("redirect", None)]
        if is_super and func.attr == "render_to_response":
            return [("render", _render_status(call, None, self.constants.get(rel, {})))]
        return []

    def _classify_self_call(
        self,
        call: ast.Call,
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[str, int | None]] | None:
        """Classify a ``self.<method>(...)`` call, or ``None`` if it is not one."""
        func = call.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "self"
        ):
            return None
        if func.attr == "form_invalid":
            return [("form_invalid", None)]
        if func.attr == "render_to_response":
            return [("render", _render_status(call, None, self.constants.get(rel, {})))]
        if enclosing_class is not None:
            target = self.effective_methods(enclosing_class).get(func.attr)
            if target is not None and id(target[0]) not in seen:
                node, target_rel = target
                return self.classify_function(node, target_rel, enclosing_class, seen)
        return []

    def _classify_namespace_call(
        self,
        call: ast.Call,
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[str, int | None]] | None:
        """
        Classify a same-module namespace helper call.

        Handles ``<namespace>.<helper>(...)`` where the namespace is
        bound by a same-package import, and the fully qualified
        ``<package>.<submodule>.<helper>(...)`` spelling.  Returns
        ``None`` for calls that are neither.
        """
        func = call.func
        if not isinstance(func, ast.Attribute):
            return None
        candidates: list[tuple[str, str]] = []
        if isinstance(func.value, ast.Name):
            target_rel = self.namespace_bindings.get(rel, {}).get(func.value.id)
            if target_rel is None:
                return None
            candidates.append((target_rel, func.attr))
        else:
            dotted = _dotted_name(func)
            if dotted is None:
                return None
            parts = dotted.split(".")
            if len(parts) < 3 or parts[0] != self.package_name:
                return None
            stem = "/".join(parts[1:-1])
            candidates.extend(
                (candidate, parts[-1]) for candidate in (f"{stem}.py", f"{stem}/__init__.py")
            )
        for target_rel, helper_name in candidates:
            target = self.functions_by_rel.get(target_rel, {}).get(helper_name)
            if target is not None and id(target) not in seen:
                return self.classify_function(target, target_rel, enclosing_class, seen)
        return []

    def classify_call(
        self,
        call: ast.Call,
        rel: str,
        enclosing_class: str | None,
        seen: frozenset[int],
    ) -> list[tuple[str, int | None]]:
        """Classify one returned call as a redirect, a render, or an error return."""
        func = call.func
        super_result = self._classify_super_call(call, rel)
        if super_result is not None:
            return super_result
        self_result = self._classify_self_call(call, rel, enclosing_class, seen)
        if self_result is not None:
            return self_result
        canonical = _canonical_response(
            func,
            self.response_names.get(rel, {}),
            self.response_namespaces.get(rel, {}),
        )
        if canonical in _REDIRECT_CANONICAL:
            return [("redirect", None)]
        if canonical in _RENDER_CANONICAL:
            return [("render", _render_status(call, canonical, self.constants.get(rel, {})))]
        if isinstance(func, ast.Name):
            target = self.module_function(func.id, rel)
            if target is not None and id(target[0]) not in seen:
                node, target_rel = target
                return self.classify_function(node, target_rel, enclosing_class, seen)
        namespace_result = self._classify_namespace_call(call, rel, enclosing_class, seen)
        if namespace_result is not None:
            return namespace_result
        return []

    def violations(self) -> list[str]:
        """Return rule 53's violations for this module."""
        violations: list[str] = []
        reported: set[tuple[str, int, str]] = set()
        for view_name in sorted(self.view_names):
            framework = _view_framework(view_name, self.classes, self.view_bindings, {view_name})
            if framework != "django":
                continue
            for handler_name in SUCCESS_HANDLERS:
                entry = self.effective_methods(view_name).get(handler_name)
                if entry is None:
                    continue
                node, rel = entry
                if _is_excluded_file(rel):
                    continue
                for child, classifications in self._return_results(
                    node, rel, view_name, frozenset({id(node)})
                ):
                    for kind, status in classifications:
                        if kind != "render" or (status is not None and status >= 400):
                            continue
                        key = (rel, child.lineno, handler_name)
                        if key in reported:
                            continue
                        reported.add(key)
                        violations.append(
                            f"rule 53: {self.module.name}: {rel}:{child.lineno}: "
                            f"{view_name}.{handler_name} renders a page directly after "
                            "a successful HTML POST; redirect after success and keep "
                            "deliberate errors as error-status renders or "
                            "form_invalid responses"
                        )
        return violations


def rule_53_post_redirect(corpus: Corpus) -> list[str]:
    """Rule 53: a successful HTML POST redirects; it never renders directly."""
    violations: list[str] = []
    for module in corpus.modules:
        violations.extend(_ModuleScan(module).violations())
    return violations
