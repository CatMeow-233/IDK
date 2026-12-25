from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import NamedTuple

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CASTS, DEREFERENCE, LOAD, MEMBER, PARENTHESES, REFERENCE, STEPS, SUBSCRIPT,
    UNARY_OPERATOR, inner, nodes, type_text, without_parentheses,
)
from leanc.rules.clang_tree import ENUM_CONSTANT_DECL, IMPLICIT_CAST, INITIALISER_LIST, INT, INTEGERS, POINTER_CAST, spelled_type
from leanc.rules.inserted_checks import can_be_read, places_are_apart
from leanc.rules.memory_places import (
    ANY_MEMBER, NOT_AN_ORDINARY_OBJECT_RE, FunctionPlaces, Location, PlaceKind, is_variable, is_written_out, overlap,
)

__all__ = [
    "CONDITIONALS", "EXPRESSION_KINDS", "OPERATORS_WITH_A_FIXED_ORDER", "Access", "Pair", "apart", "pairs_to_compare", "start_of_the_value",
]

EXPRESSION_KINDS = ("Expr", "Operator")
CONDITIONALS = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
OPERATORS_WITH_A_FIXED_ORDER = frozenset({",", "&&", "||"})
VALUE = "prvalue"
POINTERS = "*"
INTEGER_LITERAL = "IntegerLiteral"
INTEGER_CAST = "IntegralCast"
KEPT_CASTS = frozenset({LOAD, ARRAY_DECAY, "NoOp", POINTER_CAST, INTEGER_CAST})
ARITHMETIC = frozenset({"+", "-", "*", "/", "%", "&", "|", "^", "<<", ">>"})
SIGNS = frozenset({"+", "-", "~"})
TYPE_NAME_RE = re.compile(r"[\w ]+[* ]*")


class Access(NamedTuple):
    location: Location
    is_write: bool
    node: dict
    place: dict | None = None
    member_of_the_argument: str | None = None
    is_certain: bool = True

    @property
    def is_compared_as_a_whole(self) -> bool:
        return self.member_of_the_argument is not None or not self.is_certain


Pair = tuple[Access, Access]


def _is_a_pointer_or_a_number(node: dict) -> bool:
    return POINTERS in type_text(node) or spelled_type(node.get("type")) in INTEGERS


def _keeps_its_value(step: dict) -> bool:
    number = INTEGERS.get(spelled_type(step.get("type")))
    return POINTERS in type_text(step) or (number is not None and (step.get("isPostfix") or number.bits >= INT.bits))


def _is_plain(node: dict, function: FunctionPlaces) -> bool:
    kind, opcode, cast = node[KIND_KEY], node.get("opcode"), node.get("castKind")
    if NOT_AN_ORDINARY_OBJECT_RE.search(type_text(node)):
        return False
    if kind == REFERENCE:
        named = node["referencedDecl"]
        is_a_number = named[KIND_KEY] == ENUM_CONSTANT_DECL and spelled_type(node.get("type")) in INTEGERS
        return is_a_number or (is_variable(node) and named[NAME_KEY] not in function.names.second_names)
    if kind in CASTS:
        is_spelled = kind == IMPLICIT_CAST or TYPE_NAME_RE.fullmatch(node["type"]["qualType"]) is not None
        return is_spelled and cast in KEPT_CASTS and (cast not in (LOAD, INTEGER_CAST) or _is_a_pointer_or_a_number(node))
    if kind == MEMBER:
        return node["referencedMemberDecl"] in function.names.addressable_members
    if kind == UNARY_OPERATOR:
        return opcode in (DEREFERENCE, ADDRESS_OF) or (_keeps_its_value(node) if opcode in STEPS else opcode in SIGNS)
    return kind in (PARENTHESES, SUBSCRIPT, INTEGER_LITERAL) or (kind == BINARY_OPERATOR and opcode in ARITHMETIC)


def _member(member: dict, holder: str) -> str:
    name = member.get(NAME_KEY)
    if name:
        return f"({holder}){'->' if member['isArrow'] else '.'}{name}"
    return f"*({holder})" if member["isArrow"] else holder


def _before_every_side_effect(node: dict) -> str:
    kind, opcode = node[KIND_KEY], node.get("opcode")
    if kind == REFERENCE:
        name = node["referencedDecl"][NAME_KEY]
        return name if is_variable(node) else f"({spelled_type(node['type'])}){name}"
    if kind == INTEGER_LITERAL:
        return f"({spelled_type(node['type'])}){node['value']}"
    parts = list(map(_before_every_side_effect, inner(node)))
    if kind == MEMBER:
        return _member(node, *parts)
    if kind == SUBSCRIPT:
        return "({})[{}]".format(*parts)
    if kind == BINARY_OPERATOR:
        return f"({parts[0]}) {opcode} ({parts[1]})"
    [operand] = parts
    if opcode in STEPS:
        return operand if node["isPostfix"] else f"({operand}) {opcode[0]} 1"
    if kind == UNARY_OPERATOR:
        return f"{opcode}({operand})"
    return operand if kind in (PARENTHESES, IMPLICIT_CAST) else f"({node['type']['qualType']})({operand})"


def _way_to_the_variable(place: dict) -> list[dict]:
    way = [place]
    while operands := inner(way[-1]):
        way.append(next((operand for operand in operands if POINTERS in type_text(operand)), operands[0]))
    return way


def _object_around(place: dict, function: FunctionPlaces) -> str | None:
    way = _way_to_the_variable(place)
    pointer = next((inner(node)[0] for node in way if node.get("castKind") == LOAD or node.get("opcode") in STEPS), None)
    variable = way[-1] if pointer is None else without_parentheses(pointer)
    if not is_variable(variable) or not all(_is_plain(node, function) for node in way):
        return None
    name = variable["referencedDecl"][NAME_KEY]
    return f"&{name}" if pointer is None else name


def _written_again(access: Access, function: FunctionPlaces) -> str | None:
    if access.place is None or (access.member_of_the_argument and not access.is_certain):
        return None
    if not access.is_certain:
        return _object_around(access.place, function)
    return _before_every_side_effect(access.place) if all(_is_plain(node, function) for node in nodes(access.place)) else None


def _names_its_place(access: Access) -> bool:
    steps = (node for node in nodes(access.place) if node[KIND_KEY] not in (REFERENCE, MEMBER, PARENTHESES) and node.get("castKind") != LOAD)
    return ANY_MEMBER not in access.location.path and all(node.get("opcode") == DEREFERENCE for node in steps)


def _surely_meet(pair: Pair) -> bool:
    one, other = pair
    if one.location.kind is PlaceKind.UNKNOWN or one.location[:2] != other.location[:2]:
        return False
    return one.is_compared_as_a_whole or other.is_compared_as_a_whole or all(map(_names_its_place, pair))


def apart(pair: Pair, function: FunctionPlaces) -> str | None:
    written = [_written_again(access, function) for access in pair]
    if None in written or _surely_meet(pair):
        return None
    members = [access.member_of_the_argument for access in pair]
    one, other = places = [f"({text}){member}" if member else text for text, member in zip(written, members)]
    nothing_is_read = "".join(f"!{can_be_read(place, text)} || " for place, text, member in zip(places, written, members) if member)
    are_apart = places_are_apart(one, other, *(access.is_compared_as_a_whole for access in pair))
    return None if one == other else nothing_is_read + are_apart


def _reads_of_the_address(access: Access, accesses: list[Access]) -> Iterable[Access]:
    parts = {id(node) for node in nodes(access.place)} if access.place is not None else set()
    holder = access.place if access.member_of_the_argument else None
    return (
        other
        for other in accesses
        if id(other.node) in parts or (holder is not None and other.place is holder and not other.member_of_the_argument)
    )


def pairs_to_compare(clashing: list[Pair], accesses: list[Access]) -> list[Pair]:
    found: dict[tuple[int, int], Pair] = {}
    inside = {id(access.node): {id(node) for node in nodes(access.node)} for access in accesses if access.is_write}
    pending = list(clashing)
    while pending:
        pair = pending.pop()
        key = (id(pair[0]), id(pair[1]))
        if key in found:
            continue
        found[key] = pair
        pending += [
            (write, read)
            for access in pair
            for read in _reads_of_the_address(access, accesses)
            for write in accesses
            if write.is_write and id(read.node) not in inside[id(write.node)] and overlap(write.location, read.location)
        ]
    return list(found.values())


def _is_a_whole_value(node: dict) -> bool:
    return node.get("valueCategory") == VALUE and node[KIND_KEY] != INITIALISER_LIST and node.get("castKind") != ARRAY_DECAY


def _fixes_no_order(node: dict) -> bool:
    kind = node[KIND_KEY]
    return kind.endswith(EXPRESSION_KINDS) and kind not in CONDITIONALS and node.get("opcode") not in OPERATORS_WITH_A_FIXED_ORDER


def start_of_the_value(node: dict, enclosing: Mapping[int, dict]) -> dict | None:
    around: dict | None = node
    while around is not None and _fixes_no_order(around) and not _is_a_whole_value(around):
        around = enclosing.get(id(around))
    return around if around is not None and _fixes_no_order(around) and is_written_out(around) else None
