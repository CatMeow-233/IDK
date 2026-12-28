from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from functools import cached_property

from leanc.lang.clang_ast import FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    CALL, DEREFERENCE, LOAD, PARAMETER_DECL, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, called_function, is_automatic, parts_of_the_object, taken_addresses,
)
from leanc.rules.clang_tree import INITIALISER_LIST, POINTER_CAST, children, end_offset, has_source, nodes, source_offset, spelled_type, without_casts, without_parentheses
from leanc.rules.declared_types import POINTER, DeclaredTypes
from leanc.rules.initialisers import INITIALISED_MEMBER_OF_A_UNION
from leanc.rules.library_models import MOVING_ALLOCATOR
from leanc.rules.pointer_bytes import library_name, start_of

__all__ = ["NamedUnions", "PointerReads", "listed_pointers", "pointer_reads"]

BLOCKS_WITH_OPEN_BYTES = frozenset({"malloc", MOVING_ALLOCATOR})
OBJECTS_WITH_A_VALUE = frozenset({CALL, PARAMETER_DECL, "CompoundLiteralExpr"})
ANY_POINTER, NULL = "void *", "NullToPointer"
ANYWHERE, CALLS, BESIDE = "", " calls ", " | "
MEMBER_IN_USE = "referencedMemberDecl"
_ONLY_ZEROS_RE = re.compile(r"[{}0\s]*")


def listed_pointers(pointers: Collection[str]) -> str:
    return BESIDE.join(sorted(pointers))


@dataclass(frozen=True)
class PointerReads:
    as_others: frozenset[str] = frozenset()
    in_place: frozenset[str] = frozenset()
    start_open: frozenset[str] = frozenset()
    calls: frozenset[str] = frozenset()
    owners: frozenset[str] = frozenset()

    @property
    def may_leave_names(self) -> bool:
        return bool(self.start_open) and not self.has_an_owner_that_calls_itself

    def leave_the_names_of(self, pointers: Collection[str]) -> bool:
        reads_no_others = self.as_others <= set(pointers) if len(pointers) == 1 else not self.as_others
        return self.may_leave_names and reads_no_others and listed_pointers(pointers) not in self.in_place

    @cached_property
    def has_an_owner_that_calls_itself(self) -> bool:
        called = defaultdict(set)
        for caller, _, callee in (call.partition(CALLS) for call in self.calls):
            called[caller].add(callee)
        return any(self._calls_itself(owner, called) for owner in self.owners)

    def _calls_itself(self, owner: str, called: defaultdict[str, set[str]]) -> bool:
        reached: set[str] = set()
        pending = [owner]
        while pending:
            new = (called[pending.pop()] | called[ANYWHERE]) - reached
            reached |= new
            pending += new
        return owner in reached


@dataclass(frozen=True)
class NamedUnions:
    ids: set[str] = field(default_factory=set)
    second_pointers: defaultdict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    open_links: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _Reader:
    types: DeclaredTypes
    unions: NamedUnions

    def is_an_object(self, node: dict) -> bool:
        is_one = node["kind"] in OBJECTS_WITH_A_VALUE or (node["kind"] == VAR_DECL and is_automatic(node))
        return is_one and self.types.may_hold(node, self.unions.ids)

    def starts_open(self, node: dict) -> bool:
        if node["kind"] == CALL:
            return library_name(node) in BLOCKS_WITH_OPEN_BYTES
        starts = (part for part in children(node) if part["kind"] == INITIALISER_LIST) if node["kind"] == VAR_DECL else ()
        return node["kind"] == VAR_DECL and ("init" not in node or any(map(self._leaves_a_union_open, starts))) and self.is_an_object(node)

    def _leaves_a_union_open(self, start: dict) -> bool:
        if _ONLY_ZEROS_RE.fullmatch(self.types.code, source_offset(start), end_offset(start)) is not None:
            return False
        given = {part[INITIALISED_MEMBER_OF_A_UNION]["id"] for part in nodes(start) if INITIALISED_MEMBER_OF_A_UNION in part and has_source(part)}
        return not given or not given.isdisjoint(self.unions.open_links)

    def read_as_another(self, cast: dict) -> frozenset[str]:
        [operand], target = children(cast), self.types.pointer(spelled_type(cast["type"]))
        start = start_of(operand)
        source, read = self.types.pointer(spelled_type(start["type"])), self.types.pointee(target, cast).pointers
        is_a_place_of_any_pointer = source == ANY_POINTER and read == {ANY_POINTER} and start["kind"] != CALL and start.get("castKind") != NULL
        return read if source != target and (is_a_place_of_any_pointer or self.types.pointee(source, cast).pointers) else frozenset()

    def read_in_place(self, access: dict) -> set[str]:
        parts = nodes({"kind": "", "inner": children(access)}, lambda node: [] if node["kind"] == CALL else children(node))
        read = (without_parentheses(children(part)[0]) for part in parts if part.get("castKind") == LOAD)
        return {union for member in read for union in self.unions.second_pointers.get(member.get(MEMBER_IN_USE), ())}


def _follows_a_pointer(node: dict) -> bool:
    return node["kind"] == SUBSCRIPT or bool(node.get("isArrow")) or (node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE)


def pointer_reads(types: DeclaredTypes, unions: NamedUnions) -> PointerReads:
    reader = _Reader(types, unions)
    as_others, in_place, start_open, calls, owners = set(), set(), set(), set(), set()
    for declaration in children(types.root):
        function = declaration["name"] if declaration["kind"] == FUNCTION_DECL else ANYWHERE
        inside = list(nodes(declaration))
        called = {id(without_casts(children(node)[0])) for node in inside if node["kind"] == CALL and called_function(node)}
        not_read = {id(part) for taken in taken_addresses(declaration) for part in parts_of_the_object(children(taken)[0])}
        for node in inside:
            if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL:
                calls.add(f"{function if id(node) in called else ANYWHERE}{CALLS}{node['referencedDecl']['name']}")
            if node.get("castKind") == POINTER_CAST:
                as_others |= reader.read_as_another(node)
            if unions.second_pointers and _follows_a_pointer(node) and id(node) not in not_read:
                in_place |= reader.read_in_place(node)
            if reader.starts_open(node):
                start_open.add(library_name(node) if node["kind"] == CALL else node["name"])
            if function and reader.is_an_object(node):
                owners.add(function)
    return PointerReads(*map(frozenset, (as_others, in_place, start_open, calls, owners)))
