"""Direct controls for the package-call live-use predicate."""

from __future__ import annotations

import pytest

from quickscale_core.contracts._adoption_package_call import package_call_problem

_DECLARED = "quickscale_core.runtime.settings.compose_rest_framework"
_IMPORT = "from quickscale_core.runtime.settings import compose_rest_framework\n"


def _problem(source: str) -> str | None:
    return package_call_problem(source, _DECLARED)


def test_declaration_outside_the_facade_modules_is_refused() -> None:
    assert "does not name a facade symbol" in (
        package_call_problem("anything", "other_module.symbol") or ""
    )


@pytest.mark.parametrize(
    "source",
    [
        # Dict unpacking and starred elements leave truthiness open, so the
        # arm stays live; a plain non-empty dict is definitely live.
        _IMPORT + "if {**options}:\n    compose_rest_framework({})\n",
        _IMPORT + 'if {"a": 1}:\n    compose_rest_framework({})\n',
        _IMPORT + "if [*options]:\n    compose_rest_framework({})\n",
        # And with every operand true is live; its orelse arm is dead.
        _IMPORT + "if True and DEBUG:\n    compose_rest_framework({})\n",
        # Attribute TYPE_CHECKING tests are constant-dead.
        _IMPORT
        + "import typing\nif typing.TYPE_CHECKING:\n    compose_rest_framework({})\n",
    ],
)
def test_open_or_live_test_arms_still_prove_the_call(source: str) -> None:
    # The TYPE_CHECKING attribute case is the exception: it must fail.
    if "typing.TYPE_CHECKING" in source:
        assert _problem(source) is not None
    else:
        assert _problem(source) is None


def test_all_false_and_is_dead() -> None:
    source = _IMPORT + "if False and False:\n    compose_rest_framework({})\n"

    assert _problem(source) is not None


def test_dotted_call_through_a_computed_base_resolves_to_its_value() -> None:
    source = (
        "from quickscale_core.runtime import settings\n"
        "x = settings.compose_rest_framework\n"
    )

    assert _problem(source) is None


def test_annotation_use_on_a_function_argument_is_live() -> None:
    source = _IMPORT + "def build(value: compose_rest_framework) -> None:\n    pass\n"

    assert _problem(source) is None


def test_tuple_starred_and_attribute_targets_are_visited() -> None:
    tuple_target = _IMPORT + "first, second = pair()\ncompose_rest_framework({})\n"
    assert _problem(tuple_target) is None

    starred_target = _IMPORT + "first, *rest = items\ncompose_rest_framework({})\n"
    assert _problem(starred_target) is None

    # An attribute target reads its base object.
    attribute_target = _IMPORT + "compose_rest_framework.target = value\n"
    assert _problem(attribute_target) is None

    # A subscript target reads both its base and its slice.
    subscript_target = _IMPORT + "mapping[compose_rest_framework] = value\n"
    assert _problem(subscript_target) is None


def test_subscript_target_slice_use_is_live() -> None:
    source = _IMPORT + "registry[compose_rest_framework()] = value\n"

    assert _problem(source) is None


@pytest.mark.parametrize(
    "source",
    [
        _IMPORT + "values = [item for item in compose_rest_framework()]\n",
        _IMPORT + "values = [item for item in items if compose_rest_framework()]\n",
        _IMPORT + "values = [compose_rest_framework() for item in items]\n",
        _IMPORT + "values = {item: compose_rest_framework() for item in items}\n",
    ],
)
def test_comprehension_parts_can_prove_the_call(source: str) -> None:
    assert _problem(source) is None


def test_match_value_pattern_can_prove_the_call() -> None:
    source = (
        "from quickscale_core.runtime import settings\n"
        "match value:\n"
        "    case settings.compose_rest_framework:\n"
        "        pass\n"
    )

    assert _problem(source) is None


def test_match_mapping_key_can_prove_the_call() -> None:
    source = (
        "from quickscale_core.runtime import settings\n"
        "match value:\n"
        "    case {settings.compose_rest_framework: payload}:\n"
        "        pass\n"
    )

    assert _problem(source) is None


def test_match_or_alternative_can_prove_the_call() -> None:
    source = (
        "from quickscale_core.runtime import settings\n"
        "match value:\n"
        "    case (1 | settings.compose_rest_framework):\n"
        "        pass\n"
    )

    assert _problem(source) is None


def test_match_singleton_pattern_proves_nothing() -> None:
    source = _IMPORT + "match value:\n    case True:\n        pass\n"

    assert _problem(source) is not None


def test_match_subject_guard_and_body_can_prove_the_call() -> None:
    subject = _IMPORT + "match compose_rest_framework():\n    case _:\n        pass\n"
    assert _problem(subject) is None

    guard = (
        _IMPORT
        + "match value:\n    case _ if compose_rest_framework():\n        pass\n"
    )
    assert _problem(guard) is None

    body = _IMPORT + "match value:\n    case _:\n        compose_rest_framework()\n"
    assert _problem(body) is None


def test_ternary_test_and_keyword_value_can_prove_the_call() -> None:
    ternary = _IMPORT + "value = fallback if compose_rest_framework() else other\n"
    assert _problem(ternary) is None

    keyword = _IMPORT + "register(value=compose_rest_framework())\n"
    assert _problem(keyword) is None


def test_lambda_default_and_walrus_value_can_prove_the_call() -> None:
    lam = _IMPORT + "factory = lambda value=compose_rest_framework(): value\n"
    assert _problem(lam) is None

    walrus = _IMPORT + "if (value := compose_rest_framework()):\n    pass\n"
    assert _problem(walrus) is None


def test_decorator_and_class_header_uses_are_live() -> None:
    decorator = _IMPORT + "@compose_rest_framework\ndef build() -> None:\n    pass\n"
    assert _problem(decorator) is None

    class_decorator = _IMPORT + "@compose_rest_framework\nclass Config:\n    pass\n"
    assert _problem(class_decorator) is None

    base = _IMPORT + "class Config(compose_rest_framework):\n    pass\n"
    assert _problem(base) is None

    keyword = _IMPORT + "class Config(metaclass=compose_rest_framework):\n    pass\n"
    assert _problem(keyword) is None


def test_global_declaration_in_a_function_does_not_leak_to_the_class() -> None:
    source = (
        _IMPORT
        + "class Config:\n"
        + "    global compose_rest_framework\n"
        + "    def build(self) -> None:\n"
        + "        global compose_rest_framework\n"
        + "value = compose_rest_framework({})\n"
    )

    assert _problem(source) is None


def test_global_rebind_inside_a_class_drops_the_module_binding() -> None:
    source = (
        _IMPORT
        + "class Config:\n"
        + "    global compose_rest_framework\n"
        + "    compose_rest_framework = other\n"
        + "value = compose_rest_framework({})\n"
    )

    assert _problem(source) is not None


def test_augmented_assignment_reads_then_rebinds() -> None:
    bound = _IMPORT + "compose_rest_framework += 1\n"
    assert _problem(bound) is None

    value_use = _IMPORT + "total += compose_rest_framework\n"
    assert _problem(value_use) is None

    attribute_aug = _IMPORT + "registry.count += compose_rest_framework()\n"
    assert _problem(attribute_aug) is None


def test_except_handler_type_and_name_binding() -> None:
    handler_type = (
        _IMPORT + "try:\n    pass\nexcept compose_rest_framework:\n    pass\n"
    )
    assert _problem(handler_type) is None

    rebound = (
        _IMPORT
        + "try:\n    pass\nexcept Exception as compose_rest_framework:\n    pass\n"
        + "value = compose_rest_framework()\n"
    )
    assert _problem(rebound) is not None


def test_while_for_and_with_live_parts_can_prove_the_call() -> None:
    while_source = _IMPORT + "while compose_rest_framework():\n    break\n"
    assert _problem(while_source) is None

    for_source = _IMPORT + "for _item in compose_rest_framework():\n    pass\n"
    assert _problem(for_source) is None

    with_source = _IMPORT + "with compose_rest_framework():\n    pass\n"
    assert _problem(with_source) is None

    with_body = _IMPORT + "with manager():\n    compose_rest_framework()\n"
    assert _problem(with_body) is None


def test_with_target_rebinding_drops_the_binding() -> None:
    source = (
        _IMPORT
        + "with manager() as compose_rest_framework:\n    pass\n"
        + "value = compose_rest_framework()\n"
    )

    assert _problem(source) is not None


def test_annotated_assignment_and_delete_visit_their_parts() -> None:
    annotated = _IMPORT + "value: compose_rest_framework = factory\n"
    assert _problem(annotated) is None

    deleted = _IMPORT + "del compose_rest_framework\nvalue = compose_rest_framework()\n"
    assert _problem(deleted) is not None


def test_type_alias_value_can_prove_the_call() -> None:
    source = _IMPORT + "type Alias = compose_rest_framework\n"

    assert _problem(source) is None


def test_assert_statement_child_expression_can_prove_the_call() -> None:
    source = _IMPORT + "assert compose_rest_framework()\n"

    assert _problem(source) is None
