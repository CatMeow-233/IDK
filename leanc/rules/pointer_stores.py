from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass

from leanc.rules.clang_nodes import CALL, DEREFERENCE, SUBSCRIPT, called_function, is_scalar, type_text
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, COMPOUND_ASSIGNMENT, FIELD_DECL, MEMBER, PARENTHESES, Wrap, children, end_offset, nodes, source_offset, spelled_type,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import INSERTED_PREFIX, copied
from leanc.rules.writable_literals import ASSIGNMENTS, ATOMIC_ACCESS, PART_OF_A_NUMBER, pointers_to, refuse_an_added_name, written_through

__all__ = ["UNNAMED_RECORD", "WHOLE_PLACE", "PointerStore", "pointer_stores"]

WHOLE_PLACE = "__VERIFIER_whole_place"
STORED_PLACE = f"{INSERTED_PREFIX}place"
UNNAMED_RECORD = ""
SIZE = copied(f"sizeof *{STORED_PLACE}")
TYPES_OF_ONE_BYTE = frozenset({"char", "signed char", "unsigned char", "_Bool"})
_TAG_RE = re.compile(r"(?:struct|union) (\w+)$")


@dataclass(frozen=True)
class PointerStore:
    begin: int
    end: int
    is_a_pointer: bool
    record: str | None = None
    is_hidden: bool = False

    def exact(self, shortened_records: Collection[str]) -> Wrap:
        opening, address, closing = ("", "", "") if self.is_a_pointer else ("(*", "&", ")")
        hides = int(self.is_hidden or self.record in shortened_records)
        declared = f"const void *{WHOLE_PLACE}(const void *, unsigned long, _Bool);"
        moved = f"(__typeof__({STORED_PLACE})){WHOLE_PLACE}((const void *){STORED_PLACE}, {SIZE}, {hides})"
        return Wrap(self.begin, self.end, f"{opening}({{ __auto_type {STORED_PLACE} = {address}(", f"); {declared} {moved}; }}){closing}")


def _record(place: dict) -> str | None:
    tagged = _TAG_RE.match(spelled_type(place["type"]))
    return tagged[1] if tagged else None if is_scalar(place) else UNNAMED_RECORD


def _store_to(place: dict, bit_fields: Collection[str]) -> PointerStore:
    is_hidden = False
    while place["kind"] == PARENTHESES or place.get("opcode") in PART_OF_A_NUMBER:
        [place] = children(place)
    if place.get("referencedMemberDecl") in bit_fields:
        [holder] = children(place)
        while holder["kind"] == MEMBER and not holder.get("name"):
            is_hidden, place, [holder] = True, holder, children(holder)
        return PointerStore(source_offset(holder), end_offset(holder), bool(place.get("isArrow")), is_hidden=is_hidden)
    is_whole = place["kind"] == SUBSCRIPT or place.get("opcode") == DEREFERENCE
    return PointerStore(source_offset(place), end_offset(place), False, _record(place) if is_whole else None)


def _stores(node: dict, bit_fields: Collection[str]) -> Iterator[PointerStore]:
    parts = children(node)
    if node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in ASSIGNMENTS:
        if spelled_type(parts[0]["type"]) not in TYPES_OF_ONE_BYTE and pointers_to(parts[0]):
            yield _store_to(parts[0], bit_fields)
    elif node["kind"] in (CALL, ATOMIC_ACCESS):
        is_a_call = node["kind"] == CALL
        called, arguments = (called_function(node), parts[1:]) if is_a_call else (node.get("name"), sorted(parts, key=source_offset))
        for pointer in written_through(called, arguments):
            pointee, star, _ = type_text(pointer).rpartition("*")
            if star and is_scalar({"type": {"qualType": pointee}}) and pointee.split()[-1] not in TYPES_OF_ONE_BYTE:
                yield PointerStore(source_offset(pointer), end_offset(pointer), True)


def pointer_stores(code: EvaluatedCode) -> tuple[PointerStore, ...]:
    refuse_an_added_name(code.text, WHOLE_PLACE)
    bit_fields = {node["id"] for node in nodes(code.root) if node["kind"] == FIELD_DECL and node.get(BIT_FIELD_MARK)}
    return tuple(store for node in code.executed for store in _stores(node, bit_fields))
