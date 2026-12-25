from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Set
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.clang_nodes import (
    CALL, LOAD, STEPS, callee_name, follows_a_pointer, functions_of_several_units, parts_of_the_object, taken_addresses,
)
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, BOOL, CASTS, COMPOUND_ASSIGNMENT, FIELD_DECL, MEMBER, PARENTHESES, POINTER_CAST, Wrap, children, nodes, spelled_type, typedefs_of,
    without_casts,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import BYTE, CHECKED_VALUE, NO_TRUTH_VALUE, checked_byte, checked_place, checked_value
from leanc.rules.object_lifetimes import COMPOUND_LITERAL

__all__ = ["TruthValueChecks", "bytes_in_truth_values", "truth_value_checks", "truth_values_behind_pointers"]

UNION = "union"
PLAIN_VALUE = "prvalue"
RECORD_TYPE, WITHOUT_A_NAME = "RecordType", ""
IS_ZERO_OR_ONE = f"{CHECKED_VALUE} <= 1"
ZERO, ONLY_ZERO_OR_ONE = "0", frozenset({"0", "1"})
COPIES = frozenset({"memcpy", "memmove", "__builtin_memcpy", "__builtin_memmove"})
SETTERS = frozenset({"memset", "__builtin_memset"})
ALLOCATIONS, REALLOCATION = frozenset({"malloc", "calloc", "aligned_alloc", "alloca", "__builtin_alloca"}), "realloc"
STORE_NO_OTHER_BYTE = frozenset({"free", REALLOCATION, "bzero", "memcmp", "fwrite", "write"})
_FIRST_WORD_RE = re.compile(r"\w*")
_KIND_RE = re.compile(r"[^*(\[]*")
_UNNAMED_RE = re.compile(r"\((?:unnamed|anonymous)\b")


class TruthValueChecks(NamedTuple):
    in_this_unit: tuple[Wrap, ...] = ()
    in_shared_functions: tuple[Wrap, ...] = ()
    where_bytes_come_in: tuple[Wrap, ...] = ()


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


def _kinds(spelled: str, typedefs: Mapping[str, Set[str]]) -> set[str]:
    if _UNNAMED_RE.search(spelled) is not None:
        return {WITHOUT_A_NAME}
    named = _KIND_RE.match(spelled)[0].strip()
    return {named, *(_KIND_RE.match(meaning)[0].strip() for meaning in typedefs.get(named, ()))}


def _kinds_with_a_truth_value(root: dict, typedefs: Mapping[str, Set[str]]) -> set[str]:
    by_a_typedef = ((node["decl"]["id"], spelled_type(node["type"])) for node in nodes(root) if node["kind"] == RECORD_TYPE)
    named = {record: name for record, name in by_a_typedef if _UNNAMED_RE.search(name) is None}
    parts: dict[str, set[str]] = {}
    for record in (node for node in nodes(root) if node["kind"] == RECORD_DECL):
        name = f"{record['tagUsed']} {record['name']}" if record.get("name") else named.get(record["id"], WITHOUT_A_NAME)
        spelled = (spelled_type(part["type"]) for part in nodes(record) if part["kind"] == FIELD_DECL and not part.get(BIT_FIELD_MARK))
        parts.setdefault(name, set()).update(*(_kinds(field, typedefs) for field in spelled if "*" not in field))
    found = {BOOL.name}
    while more := {kind for kind, kinds in parts.items() if not kinds.isdisjoint(found)} - found:
        found |= more
    return found


class _Bytes:
    def __init__(self, root: dict) -> None:
        self.root = root
        self.typedefs = typedefs_of(root)
        self.kinds = _kinds_with_a_truth_value(root, self.typedefs)

    def holds_a_truth_value(self, node: dict) -> bool:
        spelled = spelled_type(node.get("type"))
        return ")(" not in spelled and not self.kinds.isdisjoint(_kinds(spelled, self.typedefs))

    def _are_of_one_kind(self, one: dict, other: dict) -> bool:
        spelled = [spelled_type(part.get("type")) for part in (one, other)]
        both = _kinds(spelled[0], self.typedefs) & _kinds(spelled[1], self.typedefs)
        return max(kind.count("*") for kind in spelled) < 2 and bool(both - {WITHOUT_A_NAME})

    def _arguments_that_get_no_other_byte(self, call: dict) -> list[dict]:
        name, arguments = callee_name(call), children(call)[1:]
        if name in STORE_NO_OTHER_BYTE:
            return arguments
        if name in SETTERS:
            return arguments[:1] if _number(arguments[1]) in ONLY_ZERO_OR_ONE else []
        if name not in COPIES:
            return []
        return arguments[:2] if self._are_of_one_kind(*map(without_casts, arguments[:2])) else arguments[1:2]

    def _conversions(self) -> Iterator[dict]:
        calls = (node for node in nodes(self.root) if node["kind"] == CALL)
        arguments = (argument for call in calls for argument in self._arguments_that_get_no_other_byte(call))
        harmless = {id(part) for argument in arguments for part in nodes(argument, _under_a_cast)}
        converted = (node for node in nodes(self.root) if node.get("castKind") == POINTER_CAST)
        return (node for node in converted if id(node) not in harmless and not self._points_to_a_new_object_or_none(node))

    def _points_to_a_new_object_or_none(self, pointer: dict) -> bool:
        source = without_casts(pointer)
        if source["kind"] != CALL:
            return _number(source) == ZERO
        name, arguments = callee_name(source), children(source)[1:]
        return name in ALLOCATIONS or (name == REALLOCATION and self._are_of_one_kind(without_casts(arguments[0]), pointer))

    def _parts_of_unions(self) -> Iterator[dict]:
        members = _members_of_unions(self.root)
        places = (children(taken)[0] for taken in taken_addresses(self.root))
        yield from (place for place in places if any(part.get("referencedMemberDecl") in members for part in parts_of_the_object(place)))
        for node in nodes(self.root):
            if node.get("referencedMemberDecl") in members and BOOL.name not in _kinds(spelled_type(node["type"]), self.typedefs):
                yield node

    def come_in(self) -> bool:
        if any(map(self.holds_a_truth_value, self._parts_of_unions())):
            return True
        pairs = ((node, children(node)[0]) for node in self._conversions())
        return any(any(map(self.holds_a_truth_value, pair)) and not self._are_of_one_kind(*pair) for pair in pairs)


def _under_a_cast(node: dict) -> list[dict]:
    return children(node) if node["kind"] in CASTS or node["kind"] == PARENTHESES else []


def _number(node: dict) -> str:
    return str(without_casts(node).get("value"))


def bytes_in_truth_values(root: dict) -> frozenset[str]:
    return frozenset({BOOL.name} if _Bytes(root).come_in() else ())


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
