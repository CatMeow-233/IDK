from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property

from leanc.lang.clang_ast import FUNCTION_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    CALL, PARAMETER_DECL, REFERENCE, called_function, is_automatic, parts_of_the_object, taken_addresses,
)
from leanc.rules.clang_tree import INITIALISER_LIST, children, end_offset, has_source, nodes, source_offset, without_casts
from leanc.rules.declared_types import DeclaredTypes
from leanc.rules.initialisers import INITIALISED_MEMBER_OF_A_UNION
from leanc.rules.library_models import MOVING_ALLOCATOR
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.pointer_bytes import library_name

__all__ = ["UnionOwners", "UnionsWithPointers", "union_owners"]

BLOCKS_WITH_OPEN_BYTES = frozenset({"malloc", MOVING_ALLOCATOR})
ANYWHERE, CALLS = "", " calls "
_ONLY_ZEROS_RE = re.compile(r"[{}0\s]*")


@dataclass(frozen=True)
class UnionOwners:
    start_open: frozenset[str] = frozenset()
    calls: frozenset[str] = frozenset()
    owners: frozenset[str] = frozenset()

    @cached_property
    def leave_the_names(self) -> bool:
        called = defaultdict(set)
        for caller, _, callee in (call.partition(CALLS) for call in self.calls):
            called[caller].add(callee)
        return bool(self.start_open) and not any(_runs_inside_itself(owner, called) for owner in self.owners)


def _runs_inside_itself(function: str, called: defaultdict[str, set[str]]) -> bool:
    reached: set[str] = set()
    pending = [function]
    while pending:
        new = (called[pending.pop()] | called[ANYWHERE]) - reached
        reached |= new
        pending += new
    return function in reached


@dataclass(frozen=True)
class UnionsWithPointers:
    names: dict[str, str] = field(default_factory=dict)
    open_links: set[str] = field(default_factory=set)


@dataclass(frozen=True)
class _Reader:
    types: DeclaredTypes
    unions: UnionsWithPointers

    def _holds_a_union(self, node: dict) -> bool:
        return self.types.may_hold(node, self.unions.names)

    def starts_open(self, node: dict) -> bool:
        if node["kind"] == CALL:
            return library_name(node) in BLOCKS_WITH_OPEN_BYTES
        if node["kind"] != VAR_DECL or not is_automatic(node):
            return False
        starts = (part for part in children(node) if part["kind"] == INITIALISER_LIST)
        return ("init" not in node or any(map(self._leaves_a_union_open, starts))) and self._holds_a_union(node)

    def shows_an_own_object(self, function: dict, inside: list[dict]) -> bool:
        shown = [part for taken in taken_addresses(function) for part in parts_of_the_object(children(taken)[0])]
        named = {part["referencedDecl"]["id"] for part in shown if part["kind"] == REFERENCE}
        own = (node for node in inside if node["kind"] in (VAR_DECL, PARAMETER_DECL) and node["id"] in named and is_automatic(node))
        return any(map(self._holds_a_union, (*own, *(part for part in shown if part["kind"] == COMPOUND_LITERAL))))

    def _leaves_a_union_open(self, start: dict) -> bool:
        if _ONLY_ZEROS_RE.fullmatch(self.types.code, source_offset(start), end_offset(start)) is not None:
            return False
        given = {part[INITIALISED_MEMBER_OF_A_UNION]["id"] for part in nodes(start) if INITIALISED_MEMBER_OF_A_UNION in part and has_source(part)}
        return not given or not given.isdisjoint(self.unions.open_links)


def union_owners(types: DeclaredTypes, unions: UnionsWithPointers) -> UnionOwners:
    reader = _Reader(types, unions)
    start_open, calls, owners = set(), set(), set()
    for declaration in children(types.root):
        function = declaration["name"] if declaration["kind"] == FUNCTION_DECL else ANYWHERE
        inside = list(nodes(declaration))
        called = {id(without_casts(children(node)[0])) for node in inside if node["kind"] == CALL and called_function(node)}
        if function and reader.shows_an_own_object(declaration, inside):
            owners.add(function)
        for node in inside:
            if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL:
                calls.add(f"{function if id(node) in called else ANYWHERE}{CALLS}{node['referencedDecl']['name']}")
            if reader.starts_open(node):
                start_open.add(library_name(node) if node["kind"] == CALL else node["name"])
    return UnionOwners(*map(frozenset, (start_open, calls, owners)))
