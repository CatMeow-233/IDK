from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from leanc.lang.clang_ast import FUNCTION_DECL, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL
from leanc.rules.clang_tree import POINTER_CAST, children, spelled_type
from leanc.rules.declared_types import FUNCTION_END, POINTER, UNKNOWN_POINTER, DeclaredTypes, is_a_definition, members
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.rules.pointer_bytes import COPIERS, library_name, start_of

__all__ = ["PointerReads", "pointers_beside_others", "pointers_between_units", "pointers_read_as_others"]

NULL, FROM_A_NUMBER, NEXT_ARGUMENT, VOID = "NullToPointer", "IntegralToPointer", "VAArgExpr", "void"
STATIC, EXTERN, UNION, MEMBER_IN_USE, OPEN_PARAMETERS, RESULT = "static", "extern", "union", "referencedMemberDecl", "(", "result"
CASTS_TO_A_POINTER = frozenset({POINTER_CAST, FROM_A_NUMBER})
UNKNOWN, SHARED_AS, ANY_LENGTH = frozenset({UNKNOWN_POINTER}), " as ", "[]"
_LENGTH_RE = re.compile(r"\[\d+\]")


@dataclass(frozen=True)
class PointerReads:
    as_others: frozenset[str] = frozenset()
    beside_others: frozenset[str] = frozenset()
    between_units: frozenset[str] = frozenset()
    start_open: frozenset[str] = frozenset()

    def leave_the_names_of(self, pointers: frozenset[str]) -> bool:
        reads_nothing_else = not self.as_others or (len(pointers) == 1 and self.as_others <= pointers)
        units_agree = len({shared.partition(SHARED_AS)[0] for shared in self.between_units}) == len(self.between_units)
        return reads_nothing_else and units_agree and len(self.beside_others) <= 1 and bool(self.start_open)


@dataclass(frozen=True)
class _Casts:
    types: DeclaredTypes

    def _is_a_new_block(self, pointer: dict) -> bool:
        return pointer.get("castKind") == NULL or (pointer["kind"] == CALL and library_name(pointer) in OWN_ALLOCATORS)

    def _shows_bytes_of_pointers(self, pointer: str, node: dict) -> bool:
        return pointer.startswith(f"{VOID} ") or bool(self.types.pointee(pointer, node).pointers)

    def _read_after(self, cast: dict) -> frozenset[str]:
        [operand], target = children(cast), self.types.pointer(spelled_type(cast["type"]))
        start = start_of(operand)
        source = self.types.pointer(spelled_type(start["type"]))
        if source == target or POINTER not in target or self._is_a_new_block(start):
            return frozenset()
        if not target.endswith(POINTER):
            return UNKNOWN
        behind = self.types.pointers_behind(target, cast)
        makes_bytes_of_pointers = not target.startswith(f"{VOID} ") and self._shows_bytes_of_pointers(source, cast)
        return behind or (UNKNOWN if makes_bytes_of_pointers else frozenset())

    def _read_after_a_copy(self, call: dict) -> frozenset[str]:
        places = {self.types.pointer(spelled_type(start_of(argument)["type"])) for argument in children(call)[1:3]}
        return UNKNOWN if len(places) > 1 and any(self._shows_bytes_of_pointers(place, call) for place in places) else frozenset()

    def read_at(self, node: dict) -> frozenset[str]:
        if node.get("castKind") in CASTS_TO_A_POINTER:
            return self._read_after(node)
        if node["kind"] == NEXT_ARGUMENT:
            inside = self.types.held(node).pointers if self.types.meaning(node).record else frozenset()
            return inside | self.types.pointers_behind(self.types.pointer(spelled_type(node["type"])), node)
        return self._read_after_a_copy(node) if node["kind"] == CALL and library_name(node) in COPIERS else frozenset()


def pointers_read_as_others(written: Iterable[dict], types: DeclaredTypes) -> frozenset[str]:
    return frozenset().union(*map(_Casts(types).read_at, written))


def pointers_beside_others(written: Iterable[dict], types: DeclaredTypes, set_members: Iterable[str]) -> frozenset[str]:
    written = list(written)
    in_use = {node.get(MEMBER_IN_USE) for node in written}.union(set_members)
    unions = [node for node in written if is_a_definition(node) and node["tagUsed"] == UNION and in_use.intersection(member["id"] for member in members(node))]
    pointers = ((pointer, union) for union in unions for pointer in frozenset().union(*(part.pointers for part in types.held_by_the_members(union))))
    leads_on = (UNKNOWN_POINTER, FUNCTION_END)
    return frozenset(pointer for pointer, union in pointers if pointer.endswith(leads_on) or types.pointers_behind(pointer, union))


def _shared(node: dict) -> Iterator[tuple[str, str]]:
    if node["kind"] == VAR_DECL:
        yield node["name"], _LENGTH_RE.sub(ANY_LENGTH, spelled_type(node["type"]))
        return
    result, _, parameters = node["type"]["qualType"].partition(OPEN_PARAMETERS)
    yield f"{node['name']}:{RESULT}", node["type"]["qualType"] if parameters.startswith(POINTER) else spelled_type({"qualType": result.strip()})
    for number, parameter in enumerate(part for part in children(node) if part["kind"] == PARAMETER_DECL):
        yield f"{node['name']}:{number}", spelled_type(parameter["type"])


def _can_lead_to_a_pointer(pointer: str, node: dict, types: DeclaredTypes) -> bool:
    if is_a_definition(node):
        return any(part.pointers for part in types.held_by_the_members(node))
    is_open = pointer.startswith(f"{VOID} {POINTER}") or pointer.endswith(FUNCTION_END)
    return is_open or bool(types.pointers_behind(pointer, node) or types.held({**node, "type": {"qualType": pointer}}).pointers)


def pointers_between_units(written: Iterable[dict], types: DeclaredTypes) -> frozenset[str]:
    at_file_scope = (node for node in children(types.root) if node["kind"] == VAR_DECL and node.get(STORAGE_CLASS_KEY) != STATIC)
    in_a_block = (node for node in written if node["kind"] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == EXTERN)
    functions = (node for node in written if node["kind"] == FUNCTION_DECL and node.get(STORAGE_CLASS_KEY) != STATIC)
    external = (*at_file_scope, *in_a_block, *functions)
    shared = ((name, node, types.pointer(spelled)) for node in external for name, spelled in _shared(node))
    declared = (*shared, *types.meanings())
    return frozenset(f"{name}{SHARED_AS}{meaning}" for name, node, meaning in declared if _can_lead_to_a_pointer(meaning, node, types))
