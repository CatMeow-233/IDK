from __future__ import annotations

from typing import NamedTuple

from leanc.rules.byte_flows import Types, members_of_unions
from leanc.rules.clang_nodes import LOAD, STEPS, follows_a_pointer, functions_of_several_units, parts_of_the_object
from leanc.rules.clang_tree import BIT_FIELD_MARK, BOOL, COMPOUND_ASSIGNMENT, FIELD_DECL, MEMBER, POINTER_CAST, Wrap, children, nodes, spelled_type
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import BYTE, CHECKED_VALUE, NO_TRUTH_VALUE, checked_byte, checked_place, checked_value
from leanc.rules.object_lifetimes import COMPOUND_LITERAL

__all__ = ["TruthValueChecks", "truth_value_checks", "truth_values_behind_pointers"]

PLAIN_VALUE = "prvalue"
IS_ZERO_OR_ONE = f"{CHECKED_VALUE} <= 1"


class TruthValueChecks(NamedTuple):
    in_this_unit: tuple[Wrap, ...] = ()
    in_shared_functions: tuple[Wrap, ...] = ()
    where_bytes_come_in: tuple[Wrap, ...] = ()


def truth_values_behind_pointers(root: dict) -> frozenset[str]:
    types = Types(root)
    casts = (node for node in nodes(root) if node.get("castKind") == POINTER_CAST)
    pointed_to = (kind.rstrip("*") for cast in casts for part in (cast, *children(cast)) for kind in types.behind(part))
    return frozenset({BOOL.name}.intersection(pointed_to))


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
    of_unions, may_hold_any_byte = members_of_unions(code.root).keys(), bool(truth_values_behind_pointers(code.root))
    shared = {id(node) for function in functions_of_several_units(code.root) for node in nodes(function)}
    checks = TruthValueChecks([], [], [])
    for node, place in used:
        members = {part["referencedMemberDecl"] for part in parts_of_the_object(place) if "referencedMemberDecl" in part}
        if members & bit_fields:
            continue
        if members & of_unions if members else may_hold_any_byte:
            checks.in_this_unit.append(_check(node, place))
        elif not members and id(place) in shared:
            checks.in_shared_functions.append(_check(node, place))
        else:
            checks.where_bytes_come_in.append(_check(node, place))
    return TruthValueChecks(*map(tuple, checks))
