"""Contract check for stable paging over shipped module collections.

Coherence gap 58 (``paged-collection-stable-order``): PostgreSQL gives no
stable order among rows that tie under ``ORDER BY``, so an offset-paged
collection whose effective ordering ends on a non-unique key can repeat one
row on one page and skip another.  Every shipped view that paginates through
core's ``PlainListPagination`` declares an ordering here: a view accepting
``?ordering=`` uses core's ``StableOrderingFilter`` (which reuses DRF's
validation and appends ``pk``), a direct ``paginate_queryset`` call carries an
explicit ``order_by``, and the effective ordering ends on the primary key or
on a documented key a constraint makes unique in the collection's result
scope.

The rejecting control is a CRM-contact-style view ordering by two names
through DRF's raw ``OrderingFilter``; the accepting controls are the shipped
tree (CRM's tag name is unique per organization; orgs orders its membership
queryset by ``organization_id`` in its service) and the explicit fixtures
below.  A nested router action that pages its queryset is shape-checked by
Rule 9's HTTP API discovery; this contract proves the ordering of the paged
queryset, not the envelope the action answers.
"""

from __future__ import annotations

import ast
from typing import Any

from quickscale_core.contracts.module_discovery import (
    authoritative_module_names,
    discover_shipped_module_paths,
)

#: A final ordering term that is unique by definition.
UNIQUE_TERMS = frozenset({"pk", "id"})

#: DRF's raw ordering filter; a collection that accepts client ordering must
#: pair it with core's stable subclass instead.
DRF_ORDERING_FILTER = "rest_framework.filters.OrderingFilter"
CORE_STABLE_ORDERING_FILTERS = frozenset(
    {
        "quickscale_core.runtime.StableOrderingFilter",
        "quickscale_core.runtime.drf.StableOrderingFilter",
    }
)
#: (module, collection) -> (accepted final term, documented uniqueness).
#: A listed key is unique inside the collection's result scope even though it
#: is not the table primary key, so the declared ordering is accepted as is.
UNIQUE_ORDERING_EXCEPTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("crm", "TagViewSet"): (
        "name",
        "UniqueConstraint(name, organization) makes a tag name unique in the "
        "active organization (crm/models.py:41-45)",
    ),
}

#: (module, owner) -> (accepted final term, documented ordering source).  The
#: checker resolves the named service's return ordering and requires its final
#: term to match, so dropping the tie-breaker fails instead of passing on the
#: owner's name alone.
PAGED_QUERYSET_EXCEPTIONS: dict[tuple[str, str], tuple[str, str]] = {
    ("orgs", "OrgApiListCreateView"): (
        "organization_id",
        "services.user_organization_memberships returns the queryset ordered by "
        "organization__name, organization_id (orgs/services.py:293-301)",
    ),
}


def _module_sources() -> dict[str, dict[str, str]]:
    """Return each shipped module's source package, keyed by relative path."""
    module_paths = discover_shipped_module_paths()
    sources: dict[str, dict[str, str]] = {}
    for module_name in authoritative_module_names():
        module_path = module_paths.get(module_name)
        if module_path is None:
            continue
        package = module_path / "src" / f"quickscale_modules_{module_name}"
        sources[module_name] = {
            path.relative_to(package).as_posix(): path.read_text(encoding="utf-8")
            for path in sorted(package.rglob("*.py"))
            if "migrations" not in path.relative_to(package).parts
        }
    return sources


def _bindings(tree: ast.Module) -> dict[str, str]:
    """Map every imported local name to its canonical dotted target."""
    bindings: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.level:
                continue
            for alias in node.names:
                bindings[alias.asname or alias.name] = f"{node.module}.{alias.name}"
        elif isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.asname or alias.name.split(".")[0]
                bindings[root] = alias.name if alias.asname else root
    return bindings


def _dotted_name(node: ast.expr) -> str | None:
    """Return a name or attribute chain's dotted spelling."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        value = _dotted_name(node.value)
        return f"{value}.{node.attr}" if value is not None else None
    return None


def _resolve(node: ast.expr, bindings: dict[str, str]) -> str | None:
    """Resolve an expression to its canonical dotted target."""
    dotted = _dotted_name(node)
    if dotted is None:
        return None
    root, separator, rest = dotted.partition(".")
    target = bindings.get(root, root)
    return f"{target}.{rest}" if separator else target


def _class_attr(node: ast.ClassDef, name: str) -> ast.expr | None:
    """Return the last class-body assignment of *name*."""
    found: ast.expr | None = None
    for statement in node.body:
        if isinstance(statement, ast.Assign):
            if any(
                isinstance(target, ast.Name) and target.id == name
                for target in statement.targets
            ):
                found = statement.value
        elif (
            isinstance(statement, ast.AnnAssign)
            and isinstance(statement.target, ast.Name)
            and statement.target.id == name
        ):
            found = statement.value
    return found


def _constant_terms(value: ast.expr | None) -> list[str] | None:
    """Return a literal list of ordering terms, or ``None`` when not literal."""
    if not isinstance(value, (ast.List, ast.Tuple)):
        return None
    terms: list[str] = []
    for element in value.elts:
        if not isinstance(element, ast.Constant) or not isinstance(element.value, str):
            return None
        terms.append(element.value)
    return terms or None


def _call_terms(call: ast.Call) -> list[str] | None:
    """Return an ``order_by`` call's literal terms, or ``None``."""
    terms: list[str] = []
    for argument in call.args:
        if isinstance(argument, ast.Constant) and isinstance(argument.value, str):
            terms.append(argument.value)
        else:
            return None
    return terms or None


def _chain_order_terms(expression: ast.expr) -> list[str] | None:
    """Return the outer queryset chain's literal ``order_by`` terms.

    Traversal follows the call/attribute chain only, never a call's arguments,
    so an ordering on a related ``Prefetch`` queryset is not mistaken for the
    ordering of the queryset that is paged.
    """
    current: ast.expr = expression
    while True:
        if isinstance(current, ast.Call):
            if (
                isinstance(current.func, ast.Attribute)
                and current.func.attr == "order_by"
            ):
                return _call_terms(current)
            current = current.func
        elif isinstance(current, ast.Attribute):
            current = current.value
        else:
            return None


def _declares_pagination(
    name: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    seen: set[str],
) -> bool:
    """Return whether a class declares ``pagination_class`` in its ancestry."""
    entry = classes.get(name)
    if entry is None or name in seen:
        return False
    seen.add(name)
    node, _relative = entry
    if _class_attr(node, "pagination_class") is not None:
        return True
    return any(
        isinstance(base, ast.Name) and _declares_pagination(base.id, classes, seen)
        for base in node.bases
    )


def _effective_filter_backends(
    name: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    bindings_by_file: dict[str, dict[str, str]],
    seen: set[str],
) -> set[str]:
    """Return the resolved filter backends a class declares or inherits."""
    entry = classes.get(name)
    if entry is None or name in seen:
        return set()
    seen.add(name)
    node, relative = entry
    backends = _class_attr(node, "filter_backends")
    if backends is not None:
        if not isinstance(backends, (ast.List, ast.Tuple)):
            return {"<dynamic>"}
        resolved = {
            target
            for element in backends.elts
            if (target := _resolve(element, bindings_by_file[relative])) is not None
        }
        return resolved
    inherited: set[str] = set()
    for base in node.bases:
        if isinstance(base, ast.Name):
            inherited |= _effective_filter_backends(
                base.id, classes, bindings_by_file, seen
            )
    return inherited


def _get_queryset_terms(node: ast.ClassDef) -> list[str] | None:
    """Return the ordering terms in a view's ``get_queryset`` return."""
    for statement in node.body:
        if (
            isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef))
            and statement.name == "get_queryset"
        ):
            return _return_order_terms(statement)
    return None


def _has_direct_paginate(node: ast.ClassDef) -> bool:
    """Return whether a class makes a direct ``paginate_queryset`` call."""
    return any(
        isinstance(call, ast.Call)
        and isinstance(call.func, ast.Attribute)
        and call.func.attr == "paginate_queryset"
        for call in ast.walk(node)
    )


def _ordering_terms(node: ast.ClassDef, backends: set[str]) -> list[str] | None:
    """Return a collection's effective declared or queryset ordering terms.

    A class-level ``ordering`` is applied only by an ordering filter backend;
    a generic list view that declares ``ordering`` without one still pages on
    the queryset (and the model default), so its ``get_queryset`` return is
    the one the checker reads.  A related ``Prefetch`` order is not the page
    order and is never credited.
    """
    applies_declared = bool(
        backends & CORE_STABLE_ORDERING_FILTERS or DRF_ORDERING_FILTER in backends
    )
    if applies_declared:
        declared = _constant_terms(_class_attr(node, "ordering"))
        if declared is not None:
            return declared
    return _get_queryset_terms(node)


def _collection_violations(
    module_name: str,
    view_name: str,
    node: ast.ClassDef,
    relative: str,
    classes: dict[str, tuple[ast.ClassDef, str]],
    bindings_by_file: dict[str, dict[str, str]],
) -> list[str]:
    """Return the ordering violations for one collection class."""
    violations: list[str] = []
    backends = _effective_filter_backends(view_name, classes, bindings_by_file, set())
    stable = bool(backends & CORE_STABLE_ORDERING_FILTERS)
    if DRF_ORDERING_FILTER in backends:
        violations.append(
            f"{module_name}.{view_name}: accepts client ordering through DRF's "
            "OrderingFilter; use core's StableOrderingFilter"
        )
    if _class_attr(node, "ordering_fields") is not None and not stable:
        violations.append(
            f"{module_name}.{view_name}: declares ordering_fields without core's "
            "StableOrderingFilter"
        )

    terms = _ordering_terms(node, backends)
    exception = UNIQUE_ORDERING_EXCEPTIONS.get((module_name, view_name))
    if terms is None:
        if _has_direct_paginate(node):
            # The direct-call check resolves the queryset that is paged.
            return violations
        violations.append(
            f"{module_name}.{view_name}: declares no ordering ending on a unique key"
        )
        return violations
    final_term = terms[-1].lstrip("-")
    if final_term in UNIQUE_TERMS:
        return violations
    if exception is not None and final_term == exception[0]:
        return violations
    violations.append(
        f"{module_name}.{view_name}: ordering ends on {terms[-1]!r}, which is "
        "not unique; append 'pk'"
    )
    return violations


def _nearest_enclosing(
    node: ast.AST,
    parents: dict[ast.AST, ast.AST],
    types: tuple[type[Any], ...],
) -> ast.AST | None:
    """Return the nearest enclosing node of one of *types*."""
    current: ast.AST | None = node
    while current is not None:
        current = parents.get(current)
        if isinstance(current, types):
            return current
    return None


def _function_assignments(function: ast.AST, name: str) -> list[tuple[int, ast.expr]]:
    """Return a function's assignments to *name*, ordered by line."""
    found: list[tuple[int, ast.expr]] = []
    for node in ast.walk(function):
        if isinstance(node, ast.Assign):
            if any(
                isinstance(target, ast.Name) and target.id == name
                for target in node.targets
            ):
                found.append((node.lineno, node.value))
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.target.id == name
            and node.value is not None
        ):
            found.append((node.lineno, node.value))
    return sorted(found)


def _return_order_terms(function: ast.AST) -> list[str] | None:
    """Return the last literal ``order_by`` terms in a function's returns."""
    found: list[tuple[int, list[str]]] = []
    for node in ast.walk(function):
        if isinstance(node, ast.Return) and node.value is not None:
            terms = _chain_order_terms(node.value)
            if terms is not None:
                found.append((node.lineno, terms))
    if not found:
        return None
    return max(found, key=lambda item: item[0])[1]


def _resolved_terms(
    expression: ast.expr,
    function: ast.AST | None,
    functions: dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]],
    depth: int = 0,
) -> list[str] | None:
    """Return the ordering terms behind a ``paginate_queryset`` argument.

    Resolves a local name through its last assignment, a direct chain through
    its ``order_by`` call, and a module-level service call through that
    function's returned queryset, so the orgs acceptance proves the service's
    ordering rather than trusting the owner's name.
    """
    terms = _chain_order_terms(expression)
    if terms is not None or depth > 2:
        return terms
    if isinstance(expression, ast.Name):
        if function is None:
            return None
        assignments = _function_assignments(function, expression.id)
        if not assignments:
            return None
        return _resolved_terms(assignments[-1][1], function, functions, depth + 1)
    if isinstance(expression, ast.Call):
        callee = expression.func
        if isinstance(callee, ast.Attribute):
            name = callee.attr
        elif isinstance(callee, ast.Name):
            name = callee.id
        else:
            return None
        entry = functions.get(name)
        if entry is None:
            return None
        return _return_order_terms(entry[0])
    return None


def _paginate_call_violations(
    module_name: str,
    relative: str,
    tree: ast.Module,
    functions: dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]],
) -> list[str]:
    """Return ordering violations for direct ``paginate_queryset`` calls."""
    violations: list[str] = []
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }
    for node in ast.walk(tree):
        if not (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "paginate_queryset"
        ):
            continue
        queryset_argument = (
            node.args[0]
            if node.args
            else next(
                (
                    keyword.value
                    for keyword in node.keywords
                    if keyword.arg == "queryset"
                ),
                None,
            )
        )
        function = _nearest_enclosing(
            node, parents, (ast.FunctionDef, ast.AsyncFunctionDef)
        )
        owner = _nearest_enclosing(node, parents, (ast.ClassDef,))
        owner_name = (
            owner.name
            if isinstance(owner, ast.ClassDef)
            else (function.name if function is not None else relative)
        )
        exception = PAGED_QUERYSET_EXCEPTIONS.get((module_name, owner_name))
        if queryset_argument is None:
            violations.append(
                f"{module_name}.{owner_name}: paginate_queryset passes no queryset"
            )
            continue
        terms = _resolved_terms(queryset_argument, function, functions)
        if terms is not None and terms[-1].lstrip("-") in UNIQUE_TERMS:
            continue
        if (
            exception is not None
            and terms is not None
            and terms[-1].lstrip("-") == exception[0]
        ):
            continue
        rendered = terms[-1] if terms else "no explicit order_by"
        if exception is not None and terms is None:
            rendered = f"an unresolved ordering ({exception[1]})"
        violations.append(
            f"{module_name}.{owner_name}: paginate_queryset argument ends on "
            f"{rendered!r}; order explicitly by a unique key"
        )
    return violations


def _violations(sources: dict[str, dict[str, str]]) -> list[str]:
    """Return every collection-ordering violation in *sources*."""
    violations: list[str] = []
    for module_name, files in sources.items():
        parsed = {
            relative: ast.parse(text)
            for relative, text in files.items()
            if relative.endswith(".py")
        }
        bindings_by_file = {
            relative: _bindings(tree) for relative, tree in parsed.items()
        }
        classes: dict[str, tuple[ast.ClassDef, str]] = {}
        for relative, tree in parsed.items():
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    classes.setdefault(node.name, (node, relative))
        for view_name, (node, relative) in classes.items():
            if not _declares_pagination(view_name, classes, set()):
                continue
            violations.extend(
                _collection_violations(
                    module_name,
                    view_name,
                    node,
                    relative,
                    classes,
                    bindings_by_file,
                )
            )
        functions: dict[str, tuple[ast.FunctionDef | ast.AsyncFunctionDef, str]] = {}
        for relative, tree in parsed.items():
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    functions.setdefault(node.name, (node, relative))
        for relative, tree in parsed.items():
            violations.extend(
                _paginate_call_violations(module_name, relative, tree, functions)
            )
    return violations


def test_shipped_collections_end_on_a_unique_key() -> None:
    """Every shipped paged collection declares a unique final ordering term."""
    sources = _module_sources()
    violations = _violations(sources)

    assert violations == []


def test_shipped_collections_are_the_audited_population() -> None:
    """The contract check covers the twelve first-class collections."""
    sources = _module_sources()
    discovered: set[str] = set()
    for files in sources.values():
        classes: dict[str, tuple[ast.ClassDef, str]] = {}
        for relative, text in files.items():
            if not relative.endswith(".py"):
                continue
            for node in ast.walk(ast.parse(text)):
                if isinstance(node, ast.ClassDef):
                    classes.setdefault(node.name, (node, relative))
        discovered |= {
            name for name in classes if _declares_pagination(name, classes, set())
        }

    assert {
        "PlanListView",
        "CreditTransactionListView",
        "TagViewSet",
        "CompanyViewSet",
        "ContactViewSet",
        "StageViewSet",
        "DealViewSet",
        "ContactNoteViewSet",
        "DealNoteViewSet",
        "AdminFormListAPIView",
        "AdminSubmissionListAPIView",
        "OrgApiListCreateView",
    } <= discovered


def test_rejecting_control_orders_by_two_names() -> None:
    """A contact-style ordering and DRF's raw filter fail the check."""
    views = """
from rest_framework.filters import OrderingFilter
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    filter_backends = [OrderingFilter]
    ordering_fields = ["last_name", "first_name"]
    ordering = ["last_name", "first_name"]
"""
    violations = _violations({"demo": {"views.py": views}})

    assert any("ordering ends on 'first_name'" in v for v in violations)
    assert any("StableOrderingFilter" in v for v in violations)


def test_accepting_control_orders_by_a_unique_key() -> None:
    """A unique tie-breaker and core's filter pass the check."""
    views = """
from rest_framework.filters import SearchFilter
from quickscale_core.runtime import StableOrderingFilter
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    filter_backends = [SearchFilter, StableOrderingFilter]
    ordering_fields = ["last_name", "first_name"]
    ordering = ["last_name", "first_name", "pk"]
"""
    violations = _violations({"demo": {"views.py": views}})

    assert violations == []


def test_nested_paginate_call_requires_an_explicit_unique_order() -> None:
    """A direct positional paginate call over an unordered relation is rejected."""
    views = """
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    ordering = ["pk"]

    def notes(self, request, pk=None):
        notes = contact.notes.all()
        paginator = DemoPagination()
        page = paginator.paginate_queryset(notes, request, view=self)
"""
    violations = _violations({"crm": {"views.py": views}})

    assert any("paginate_queryset argument" in v for v in violations)

    accepted = views.replace(
        "notes = contact.notes.all()",
        'notes = contact.notes.all().order_by("-created_at", "pk")',
    )
    assert _violations({"crm": {"views.py": accepted}}) == []


def test_nested_action_paginated_ordering_is_accepted() -> None:
    """A nested action paging its ordered queryset passes this ordering contract."""
    views = """
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    ordering = ["pk"]

    @action(detail=True, methods=["get", "post"])
    def notes(self, request, pk=None):
        contact = self.get_object()
        if request.method == "GET":
            notes = contact.notes.all().order_by("-created_at", "pk")
            paginator = DemoPagination()
            page = paginator.paginate_queryset(notes, request, view=self)
            serializer = NoteSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)
        serializer = NoteSerializer(data=request.data)
        return Response(serializer.data, status=201)
"""
    assert _violations({"crm": {"views.py": views}}) == []


def test_keyword_paginate_call_is_checked() -> None:
    """The queryset keyword form cannot slip past the direct-call check."""
    views = """
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    ordering = ["pk"]

    def notes(self, request, pk=None):
        notes = contact.notes.all()
        paginator = DemoPagination()
        page = paginator.paginate_queryset(queryset=notes, request=request, view=self)
"""
    violations = _violations({"crm": {"views.py": views}})

    assert any("paginate_queryset argument" in v for v in violations)


def test_class_ordering_without_an_ordering_backend_is_not_credited() -> None:
    """A generic list view pages on its queryset, not a dead ``ordering``."""
    views = """
from rest_framework.generics import ListAPIView


class DemoPagination:
    pass


class AdminSubmissionListAPIView(ListAPIView):
    pagination_class = DemoPagination
    ordering = ["pk"]

    def get_queryset(self):
        return FormSubmission.objects.all()
"""
    violations = _violations({"forms": {"views.py": views}})

    assert any("declares no ordering" in v for v in violations)


def test_raw_ordering_filter_is_rejected_even_beside_the_stable_filter() -> None:
    """Backend order lets a raw filter replace the stable filter's ordering."""
    views = """
from rest_framework.filters import OrderingFilter
from quickscale_core.runtime import StableOrderingFilter
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class ContactViewSet(ModelViewSet):
    pagination_class = DemoPagination
    filter_backends = [StableOrderingFilter, OrderingFilter]
    ordering_fields = ["last_name", "first_name"]
    ordering = ["last_name", "first_name", "pk"]
"""
    violations = _violations({"crm": {"views.py": views}})

    assert any("StableOrderingFilter" in v for v in violations)


def test_named_service_ordering_is_verified() -> None:
    """The orgs exception proves the service's final term; it is not a name pass."""
    views = """
from rest_framework.views import APIView


class OrgPagination:
    pass


class OrgApiListCreateView(APIView):
    pagination_class = OrgPagination

    def get(self, request):
        memberships = services.user_organization_memberships(user=request.user)
        paginator = OrgPagination()
        return paginator.paginate_queryset(memberships, request, view=self)
"""
    services = """
def user_organization_memberships(*, user):
    return Membership.objects.filter(user=user).order_by(
        "organization__name", "organization_id"
    )
"""
    assert _violations({"orgs": {"views.py": views, "services.py": services}}) == []

    broken = services.replace(', "organization_id"', "")
    violations = _violations({"orgs": {"views.py": views, "services.py": broken}})
    assert any("organization__name" in v for v in violations)


def test_documented_unique_keys_are_accepted() -> None:
    """The tag and orgs acceptance controls pass without a pk tie-breaker."""
    tags = """
from quickscale_core.runtime import StableOrderingFilter
from rest_framework.viewsets import ModelViewSet


class DemoPagination:
    pass


class TagViewSet(ModelViewSet):
    pagination_class = DemoPagination
    filter_backends = [StableOrderingFilter]
    ordering_fields = ["name", "created_at"]
    ordering = ["name"]
"""
    orgs = """
from rest_framework.views import APIView


class OrgPagination:
    pass


class OrgApiListCreateView(APIView):
    pagination_class = OrgPagination

    def get(self, request):
        memberships = services.user_organization_memberships(user=request.user)
        paginator = OrgPagination()
        return paginator.paginate_queryset(memberships, request, view=self)
"""
    services = """
def user_organization_memberships(*, user):
    return Membership.objects.filter(user=user).order_by(
        "organization__name", "organization_id"
    )
"""
    assert _violations({"crm": {"views.py": tags}}) == []
    assert _violations({"orgs": {"views.py": orgs, "services.py": services}}) == []


def test_related_prefetch_ordering_is_not_credited() -> None:
    """An ordering on a prefetched child queryset is not the page ordering."""
    views = """
from rest_framework.generics import ListAPIView


class DemoPagination:
    pass


class AdminSubmissionListAPIView(ListAPIView):
    pagination_class = DemoPagination

    def get_queryset(self):
        return FormSubmission.objects.all().prefetch_related(
            Prefetch(
                "values",
                queryset=FormFieldValue.objects.all().order_by("pk"),
            )
        )
"""
    violations = _violations({"forms": {"views.py": views}})

    assert any("declares no ordering" in v for v in violations)
