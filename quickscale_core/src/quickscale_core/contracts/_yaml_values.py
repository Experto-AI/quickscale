"""YAML mapping-value comparison for generated-project contract checks.

The node tree is read without constructing Python objects, so a
Compose-accepted scalar such as an unquoted date is never converted and cannot
abort the check.  A malformed document still fails closed with a controlled
result.
"""

from __future__ import annotations

from typing import cast

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode

_MAP_TAG = "tag:yaml.org,2002:map"
_STRING_TAG = "tag:yaml.org,2002:str"


def _mapping_child(node: Node | None, key: str) -> Node | None:
    """Return the value node for *key* in a plain mapping node, or ``None``."""
    if not isinstance(node, MappingNode) or node.tag != _MAP_TAG:
        return None
    for key_node, value_node in node.value:
        if isinstance(key_node, ScalarNode) and key_node.value == key:
            return cast(Node, value_node)
    return None


def yaml_value_problem(source: str, yaml_path: str, expected: str | None) -> str | None:
    """Return why the YAML value at *yaml_path* differs, or ``None``.

    A commented-out or differently owned mapping entry is absent from the
    parsed document, so it cannot satisfy the check with a stray literal.  The
    value must be a plain string-tagged scalar equal to *expected*, and every
    enclosing mapping must be a plain mapping; an explicit tag such as
    ``!reset`` is refused because Compose would reinterpret it.  Composition
    reads the raw scalars without constructing Python objects; a syntax error
    is refused rather than raised.
    """
    if expected is None:
        return "the YAML value check declares no expected value"
    try:
        payload = yaml.compose(source, Loader=yaml.SafeLoader)
    except yaml.YAMLError as error:
        return f"target is not valid YAML: {error}"
    current = payload
    for segment in yaml_path.split("."):
        current = _mapping_child(current, segment)
        if current is None:
            return f"target has no YAML value at {yaml_path!r}"
    if not isinstance(current, ScalarNode):
        return f"target YAML value at {yaml_path!r} is not a scalar string"
    if current.tag != _STRING_TAG:
        return f"target YAML value at {yaml_path!r} is not a plain string value"
    if current.value != expected:
        return (
            f"target YAML value at {yaml_path!r} is {current.value!r}, not {expected!r}"
        )
    return None
