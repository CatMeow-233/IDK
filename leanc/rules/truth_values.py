from __future__ import annotations

import re
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.clang_nodes import LOAD, STEPS, follows_a_pointer, functions_of_several_units, parts_of_the_object
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, BOOL, COMPOUND_ASSIGNMENT, FIELD_DECL, MEMBER, POINTER_CAST, Wrap, children, nodes, spelled_type, typedefs_of,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import BYTE, CHECKED_VALUE, NO_TRUTH_VALUE, checked_byte, checked_place, checked_value
from leanc.rules.object_lifetimes import COMPOUND_LITERAL

__all__ = ["TruthValueChecks", "truth_value_checks", "truth_values_behind_pointers"]

UNION = "union"
PLAIN_VALUE = "prvalue"
IS_ZERO_OR_ONE = f"{CHECKED_VALUE} <= 1"
_FIRST_WORD_RE = re.compile(r"\w*")


class TruthValueChecks(NamedTuple):
    in_this_unit: tuple[Wrap, ...] = ()
    in_shared_functions: tuple[Wrap, ...] = ()


def _first_word(spelled: str) -> str:
    return _FIRST_WORD_RE.match(spelled)[0]


def truth_values_behind_pointers(root: dict) -> frozenset[str]:
    typedefs = typedefs_of(root)

    def points_to_one(node: dict) -> bool:
        word = _first_word(spelled_type(node.get("type")))
        return BOOL.name in {word, *map(_first_word, typedefs.get(word, ()))}

    casts = (node for node in nodes(root) if node.get("castKind") == POINTER_CAST)
    return frozenset({BOOL.name} if any(points_to_one(part) for cast in casts for part in (cast, *children(cast))) else ())


def _members_of_unions(root: dict) -> set[str]:
    unions = (node for node in nodes(root) if node["kind"] == RECORD_DECL and node.get("tagUsed") == UNION)
    return {part["id"] for union in unions for part in children(union) if part["kind"] == FIELD_DECL}


def _used_place(node: dict) -> dict | None:
    if node.get("castKind") == LOAD or node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in STEPS:
        return children(node)[0]
    return node if node["kind"] == MEMBER and node.get("valueCategory") == PLAIN_VALUE else None


def _ends_with_its_expression(part: dict) -> bool:
    return part["kind"] == COMPOUND_LITERAL or (part["kind"] == MEMBER and part.get("valueCategory") == PLAIN_VALUE)


def _is_read_through_a_pointer(place: dict) -> bool:
    parts = list(parts_of_the_object(place))
    return any(map(follows_a_pointer, parts)) and not any(map(_ends_with_its_expression, parts))


def _check(node: dict, place: dict) -> Wrap:
    if place is not node and node.get("castKind") != LOAD:
        return checked_place(place, BOOL.name, f"*({BYTE} *){IS_ZERO_OR_ONE}", NO_TRUTH_VALUE)
    if _is_read_through_a_pointer(place):
        return checked_byte(place, IS_ZERO_OR_ONE, NO_TRUTH_VALUE)
    return checked_value(place, BOOL.name, f"*({BYTE} *)&{IS_ZERO_OR_ONE}", NO_TRUTH_VALUE)


def truth_value_checks(code: EvaluatedCode) -> TruthValueChecks:
    placed = ((node, _used_place(node)) for node in code.executed)
    used = [(node, place) for node, place in placed if place is not None and spelled_type(place.get("type")) == BOOL.name]
    if not used:
        return TruthValueChecks()
    bit_fields = {node["id"] for node in nodes(code.root) if node["kind"] == FIELD_DECL and node.get(BIT_FIELD_MARK)}
    of_unions, may_hold_any_byte = _members_of_unions(code.root), bool(truth_values_behind_pointers(code.root))
    shared = {id(node) for function in functions_of_several_units(code.root) for node in nodes(function)}
    in_this_unit, in_shared_functions = [], []
    for node, place in used:
        members = {part["referencedMemberDecl"] for part in parts_of_the_object(place) if "referencedMemberDecl" in part}
        if members & bit_fields:
            continue
        if members & of_unions if members else may_hold_any_byte:
            in_this_unit.append(_check(node, place))
        elif not members and id(place) in shared:
            in_shared_functions.append(_check(node, place))
    return TruthValueChecks(tuple(in_this_unit), tuple(in_shared_functions))
