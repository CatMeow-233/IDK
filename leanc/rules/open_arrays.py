from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.array_flows import IN_FRONT_OF_MORE, flow, open_array_of
from leanc.rules.clang_nodes import COMPOUND_ASSIGNMENT, STEPS, SUBSCRIPT, nodes
from leanc.rules.clang_tree import FIELD_DECL, spelled_type
from leanc.rules.member_arrays import type_name
from leanc.rules.pointer_places import MemoryPlaces
from leanc.rules.pointer_sources import SUMS, is_a_pointer

__all__ = ["open_arrays_in_front_of_more"]

BEGIN_OF_THE_LENGTHS = "["
_LENGTH_OF_AN_OPEN_ARRAY_RE = re.compile(r"[^\[]*\[[01]?\]")


def _structs_in_front_of_more(root: dict, places: MemoryPlaces) -> Iterator[str]:
    for node in nodes(root):
        spelled = places.texts.elements.written_out(spelled_type(node.get("type")))
        if node["kind"] in (FIELD_DECL, SUBSCRIPT) or (node["kind"] == VAR_DECL and BEGIN_OF_THE_LENGTHS in spelled):
            yield spelled.partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        elif is_a_pointer(node) and (node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in SUMS | STEPS):
            yield places.texts.pointed_to(node)


def open_arrays_in_front_of_more(root: dict, places: MemoryPlaces) -> Iterator[str]:
    elements, found = places.texts.elements, set(_structs_in_front_of_more(root, places))
    structs = filter(None, places.records) if any(map(elements.is_unknown, found)) else filter(elements.is_a_record, found)
    for struct in set(map(type_name, structs)):
        last_members = (elements.written_out(spelled_type(fields[-1]["type"])) for fields in places.members(struct))
        if any(map(_LENGTH_OF_AN_OPEN_ARRAY_RE.match, last_members)):
            yield flow(IN_FRONT_OF_MORE, open_array_of(struct))
