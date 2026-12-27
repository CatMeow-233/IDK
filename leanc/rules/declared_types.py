from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from math import prod
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.clang_tree import FIELD_DECL, RECORD_DECL, TYPEDEF_DECL, children, end_offset, has_source, nodes, source_offset, spelled_type

__all__ = ["ARRAY_END", "FUNCTION_END", "POINTER", "UNKNOWN_POINTER", "DeclaredTypes", "Held", "is_a_definition", "members"]

POINTER, UNKNOWN_POINTER, ATTRIBUTE, NEWLINE, ARRAY_END, FUNCTION_END = "*", "?", "__attribute__", "\n", "]", ")"
RECORDS, NAMES_THAT_HIDE_A_TYPE = ("struct ", "union "), ("typeof", "_Atomic")
SCOPES = frozenset({FUNCTION_DECL, "CompoundStmt", "ForStmt"})
NAME_OF_A_TYPEDEF, OWNED_RECORD = "typeAliasDeclId", "ownedTagDecl"
_LENGTH_RE = re.compile(r"\[(\d*)\]")
_LENGTHS_RE = re.compile(r"(?:\[\d*\])+$")
_POINTERS_RE = re.compile(r"\([*^][^()]*?(?P<lengths>(?:\[\d*\])*)\)")
_POINTEE_RE = re.compile(r"[^*^(\[]*")
_PLACE_RE = re.compile(r":\d+:\d+(?=\)$)")


def members(record: dict) -> list[dict]:
    return [part for part in children(record) if part["kind"] == FIELD_DECL]


def is_a_definition(node: dict) -> bool:
    return node["kind"] == RECORD_DECL and bool(node.get("completeDefinition"))


def _end(node: dict) -> int:
    return end_offset(node) if has_source(node) else 0


def _type_as_named(node: dict) -> str:
    described = node["type"]
    return spelled_type({"qualType": described["qualType"]} if NAME_OF_A_TYPEDEF in described else described)


class _Scope(NamedTuple):
    begin: int = 0
    end: float = math.inf


class _Declared(NamedTuple):
    known_from: int
    scope: _Scope
    node: dict

    def is_meant(self, named_at: int, used_at: int) -> bool:
        return self.scope.begin <= named_at <= self.scope.end and self.known_from <= used_at


class _Meaning(NamedTuple):
    is_an_array: bool
    pointer: str = ""
    record: dict | None = None
    number: str = ""
    elements: int = 1


class Held(NamedTuple):
    arrays: bool = False
    pointers: frozenset[str] = frozenset()
    arrays_of_pointers: bool = False


UNKNOWN = _Meaning(True, UNKNOWN_POINTER)


@dataclass
class DeclaredTypes:
    root: dict
    code: str
    declared: dict[str, list[_Declared]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        defined: dict[str, dict] = {}
        pending: list[tuple[dict, _Scope]] = [(self.root, _Scope())]
        while pending:
            node, scope = pending.pop()
            if is_a_definition(node):
                defined[node["id"]] = node
                begin = source_offset(node) if has_source(node) else 0
                self._declare(f"{node['tagUsed']} {node['name']}" if node.get("name") else self._place(begin), begin, scope, node)
            elif node["kind"] == TYPEDEF_DECL:
                owned = (defined.get((part.get(OWNED_RECORD) or {}).get("id")) for part in nodes(node))
                own = next((record for record in owned if record and node["type"]["qualType"] == f"{record['tagUsed']} {node['name']}"), None)
                self._declare(node["name"], _end(node) + 1, scope, own or node)
            inner = _Scope(source_offset(node), end_offset(node)) if node["kind"] in SCOPES and has_source(node) else scope
            pending.extend((child, inner) for child in reversed(children(node)))

    def _place(self, begin: int) -> str:
        return f":{self.code.count(NEWLINE, 0, begin) + 1}:{begin - self.code.rfind(NEWLINE, 0, begin)}"

    def _declare(self, name: str, known_from: int, scope: _Scope, node: dict) -> None:
        self.declared.setdefault(name, []).append(_Declared(known_from, scope, node))

    def _named(self, name: str) -> list[_Declared]:
        place = _PLACE_RE.search(name)
        return self.declared.get(place[0] if place else name, [])

    def pointer(self, name: str) -> str:
        pointee = _POINTEE_RE.match(name)[0]
        around, pointee = "".join(name[len(pointee) :].split()), pointee.strip()
        declared = [found.node for found in self._named(pointee)]
        meant = {node["id"] if node["kind"] == RECORD_DECL else _type_as_named(node) for node in declared}
        if len(meant) > 1:
            return UNKNOWN_POINTER
        if not declared or declared[0]["kind"] == RECORD_DECL:
            tag = declared[0].get("name") if declared else None
            return f"{declared[0]['tagUsed']} {tag} {around}" if tag else f"{pointee} {around}"
        [alias] = meant
        return UNKNOWN_POINTER if alias.endswith((ARRAY_END, FUNCTION_END)) else self.pointer(f"{alias} {around}")

    def meaning(self, node: dict) -> _Meaning:
        is_an_array, elements, used_at = False, 1, _end(node)
        while True:
            name, named_at = _type_as_named(node), _end(node)
            if any(hides in name for hides in NAMES_THAT_HIDE_A_TYPE):
                return UNKNOWN
            pointers = _POINTERS_RE.search(name)
            lengths = pointers["lengths"] if pointers else "".join(_LENGTHS_RE.findall(name))
            element = name.replace(lengths, "", 1) if pointers else name.removesuffix(lengths).strip()
            is_an_array = is_an_array or bool(lengths) or ATTRIBUTE in name
            elements *= prod(int(length or 0) for length in _LENGTH_RE.findall(lengths))
            if pointers or element.endswith(POINTER):
                return _Meaning(is_an_array, self.pointer(element))
            known = [found for found in self._named(element) if found.is_meant(named_at, used_at)]
            if not known:
                return UNKNOWN if element.startswith(RECORDS) else _Meaning(is_an_array, number=element, elements=elements)
            node = known[-1].node
            if node["kind"] == RECORD_DECL:
                return _Meaning(is_an_array, record=node)

    def held(self, node: dict) -> Held:
        is_an_array, pointer, record, *_ = self.meaning(node)
        inside = [] if record is None else self.held_by_the_members(record)
        pointers = frozenset({pointer} - {""}).union(*(part.pointers for part in inside))
        arrays_of_pointers = is_an_array and bool(pointers) or any(part.arrays_of_pointers for part in inside)
        return Held(is_an_array or any(part.arrays for part in inside), pointers, arrays_of_pointers)

    def held_by_the_members(self, record: dict) -> list[Held]:
        return [self.held(member) for member in members(record)]

    def pointee(self, pointer: str, node: dict) -> Held:
        return self.held({**node, "type": {"qualType": pointer.removesuffix(POINTER).strip()}}) if pointer.endswith(POINTER) else Held()

    def pointers_behind(self, pointer: str, node: dict) -> frozenset[str]:
        found, pending = set(), [pointer]
        while pending:
            inside = self.pointee(pending.pop(), node).pointers - found
            found |= inside
            pending.extend(inside)
        return frozenset(found)
