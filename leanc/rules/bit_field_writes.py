from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator

from leanc.rules.clang_nodes import BINARY_OPERATOR, STEPS, UNARY_OPERATOR, Unit, inner, nodes
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, COMPOUND_ASSIGNMENT, FIELD_DECL, MEMBER, RECORD_DECL, Wrap, children, constant_of, end_offset, source_offset, without_parentheses,
)
from leanc.rules.clang_tree import nodes as every_node
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.loop_callees import LOOPS

__all__ = ["written_with_their_structs"]

WHOLE = f"{INSERTED_PREFIX}whole"
WRITTEN_AS_IT_IS = f"); *{WHOLE} = *{WHOLE}; {WHOLE}; }})"
BITS_OF_A_BYTE, ASSIGNMENT, UNION = 8, "=", "union"


def _fields_in_one_more_byte(record: dict) -> Iterator[str]:
    starts = {0}
    for field in children(record):
        if field["kind"] != FIELD_DECL:
            continue
        width = (constant_of(field) or 0) if field.get(BIT_FIELD_MARK) else 0
        starts = {0} if width == 0 else {0, *starts}
        bits = -(-width // BITS_OF_A_BYTE) * BITS_OF_A_BYTE
        if any(start + width > bits for start in starts):
            yield field["id"]
        starts = {(start + width) % BITS_OF_A_BYTE for start in starts}


def _written_places(function: dict) -> Iterator[dict]:
    for node in nodes(function):
        is_a_step = node["kind"] == UNARY_OPERATOR and node["opcode"] in STEPS
        if is_a_step or node["kind"] == COMPOUND_ASSIGNMENT or (node["kind"] == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT):
            yield without_parentheses(inner(node)[0])


def _with_its_struct(place: dict) -> Wrap:
    [holder] = children(place)
    while holder["kind"] == MEMBER and not holder.get("name"):
        place, [holder] = holder, children(holder)
    opening = f"({{ __auto_type {WHOLE} = "
    begin, end = source_offset(holder), end_offset(holder)
    return Wrap(begin, end, f"{opening}&*(", WRITTEN_AS_IT_IS) if place.get("isArrow") else Wrap(begin, end, f"(*{opening}&(", f"{WRITTEN_AS_IT_IS})")


def written_with_their_structs(unit: Unit, run_by_loops: Collection[str]) -> list[Wrap]:
    records: Iterable[dict] = (node for part in unit.declarations for node in every_node(part) if node["kind"] == RECORD_DECL)
    fields = {field for record in records if record.get("tagUsed") != UNION for field in _fields_in_one_more_byte(record)}
    functions = [
        function for name, function in unit.functions.items()
        if fields and (name in run_by_loops or any(node["kind"] in LOOPS for node in nodes(function)))
    ]
    written = (place for function in functions for place in _written_places(function))
    return [_with_its_struct(place) for place in written if place["kind"] == MEMBER and place.get("referencedMemberDecl") in fields]
