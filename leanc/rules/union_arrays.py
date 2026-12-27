from __future__ import annotations

import math
import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.c_text import LITERAL, without_directives
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, is_automatic
from leanc.rules.clang_tree import (
    FIELD_DECL, INITIALISER_LIST, POINTER_CAST, RECORD_DECL, TYPEDEF_DECL, RefusedCode, Wrap, children, end_offset, has_source, hidden_definitions, nodes,
    shortened, source_offset, spelled_type,
)
from leanc.rules.initialisers import DESIGNATOR_STARTS, INITIALISED_MEMBER_OF_A_UNION, OPEN, without_digraphs
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.library_models import MOVING_ALLOCATOR, OWN_ALLOCATORS
from leanc.rules.pointer_bytes import library_name, start_of

__all__ = ["ADDED_MEMBER", "CAST", "MARK_OF_AN_ADDED_RECORD", "MISREAD_UNION", "START_OF_A_STRUCT", "UnionText", "UnionTexts", "union_texts"]

ADDED_MEMBER = f"{INSERTED_PREFIX}union_"
MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT = f"{ADDED_MEMBER}mark_", f"{ADDED_MEMBER}start_"
ROOM, ALIGNMENT, INSIDE, HIDDEN = f"{ADDED_MEMBER}room_", f"{ADDED_MEMBER}alignment_", "of_", "at_"
UNION, CLOSE, POINTER, TYPE_OF, ATTRIBUTE, NEWLINE = "union", "}", "*", "typeof", "__attribute__", "\n"
DESIGNATED, RECORDS, ARRAY_END, FUNCTION_END = ("=", ":"), ("struct ", "union "), "]", ")"
PACKED, PACKED_BY_A_PRAGMA, ALIGNED = "PackedAttr", "MaxFieldAlignmentAttr", "AlignedAttr"
SCOPES = frozenset({FUNCTION_DECL, "CompoundStmt", "ForStmt"})
NAME_OF_A_TYPEDEF, OWNED_RECORD, CAST_TO_A_UNION = "typeAliasDeclId", "ownedTagDecl", "ToUnion"
BLOCKS_WITH_OPEN_BYTES = frozenset({"malloc", MOVING_ALLOCATOR})
CASTS_TO_A_POINTER = frozenset({POINTER_CAST, "IntegralToPointer"})
UNKNOWN_POINTER = "?"
MISREAD_UNION = (
    "CBMC can read a wrong value from a union that has an array, or pointers of different types, among its members, and Lean C could not set these "
    "members apart; define the union type and the types of its members on their own first, not inside an expression or a parameter list, give each "
    "member a declaration of its own, and give an aligned member a size that is a multiple of its alignment"
)
CAST = (
    "CBMC cannot convert `{code}`: Lean C sets the members of this union apart in the copy that CBMC reads; name the member instead, as in "
    "`({union}){{.{member} = ...}}`"
)
_LENGTHS_RE = re.compile(r"(?:\[\d*\])+$")
_POINTERS_RE = re.compile(r"\([*^][^()]*?(?P<lengths>(?:\[\d*\])*)\)")
_POINTEE_RE = re.compile(r"[^*^(\[]*")
_PLACE_RE = re.compile(r":\d+:\d+(?=\)$)")
_DECLARATION_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|(?P<end>;)")
_NEXT_RE = re.compile(r"[\s;]*")
_ONLY_ZEROS_RE = re.compile(r"[{}0\s]*")
_NAMES_A_TYPE_RE = re.compile(r"\b(?:union|enum)\b[^;{]*\{|\bstruct\s+[^;{\s][^;{]*\{")


def _members(record: dict) -> list[dict]:
    return [part for part in children(record) if part["kind"] == FIELD_DECL]


def _declared_together(record: dict) -> dict[int, list[dict]]:
    declared: dict[int, list[dict]] = {}
    for member in _members(record):
        declared.setdefault(source_offset(member), []).append(member)
    return declared


def _is_a_definition(node: dict) -> bool:
    return node["kind"] == RECORD_DECL and bool(node.get("completeDefinition"))


def _is_a_union(record: dict) -> bool:
    return record["tagUsed"] == UNION


def _has(record: dict, *attributes: str) -> bool:
    return any(part["kind"] in attributes for part in children(record))


def _end(node: dict) -> int:
    return end_offset(node) if has_source(node) else 0


def _as_one_member(fields: list[str], name: str) -> str:
    struct = f"struct {{ char {MARK_OF_AN_ADDED_RECORD}{INSIDE}{name}[0]; {' '.join(fields)} }}"
    room = f"char {ROOM}{name}[(sizeof({struct}) + 7ul) / 8ul * 8ul];"
    return f"{UNION} {{ {struct}; {room} long {ALIGNMENT}{name}; char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }};"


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


class _Held(NamedTuple):
    arrays: bool = False
    pointers: frozenset[str] = frozenset()
    arrays_of_pointers: bool = False


UNKNOWN = _Meaning(True, UNKNOWN_POINTER)


@dataclass
class _Types:
    root: dict
    code: str
    declared: dict[str, list[_Declared]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        defined: dict[str, dict] = {}
        pending: list[tuple[dict, _Scope]] = [(self.root, _Scope())]
        while pending:
            node, scope = pending.pop()
            if _is_a_definition(node):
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
        return self.pointer(f"{alias} {around}") if around.startswith(POINTER) and not alias.endswith((ARRAY_END, FUNCTION_END)) else UNKNOWN_POINTER

    def meaning(self, node: dict) -> _Meaning:
        is_an_array, used_at = False, _end(node)
        while True:
            name, named_at = _type_as_named(node), _end(node)
            if TYPE_OF in name:
                return UNKNOWN
            pointers = _POINTERS_RE.search(name)
            lengths = pointers["lengths"] if pointers else "".join(_LENGTHS_RE.findall(name))
            element = name.replace(lengths, "", 1) if pointers else name.removesuffix(lengths).strip()
            is_an_array = is_an_array or bool(lengths) or ATTRIBUTE in name
            if pointers or element.endswith(POINTER):
                return _Meaning(is_an_array, self.pointer(element))
            known = [found for found in self._named(element) if found.is_meant(named_at, used_at)]
            if not known:
                return UNKNOWN if element.startswith(RECORDS) else _Meaning(is_an_array)
            node = known[-1].node
            if node["kind"] == RECORD_DECL:
                return _Meaning(is_an_array, record=node)

    def held(self, node: dict) -> _Held:
        is_an_array, pointer, record = self.meaning(node)
        inside = [] if record is None else self.held_by_the_members(record)
        pointers = frozenset({pointer} - {""}).union(*(part.pointers for part in inside))
        arrays_of_pointers = is_an_array and bool(pointers) or any(part.arrays_of_pointers for part in inside)
        return _Held(is_an_array or any(part.arrays for part in inside), pointers, arrays_of_pointers)

    def held_by_the_members(self, record: dict) -> list[_Held]:
        return [self.held(member) for member in _members(record)]


@dataclass(frozen=True)
class UnionText:
    apart: tuple[Wrap, ...]
    pointers: frozenset[str] = frozenset()
    beside_pointers: tuple[Wrap, ...] | None = None

    def text(self, read_by_a_cast: frozenset[str], starts_open: bool) -> tuple[Wrap, ...]:
        nothing_else_is_read = not read_by_a_cast or (len(self.pointers) == 1 and read_by_a_cast <= self.pointers)
        return self.beside_pointers if self.beside_pointers is not None and nothing_else_is_read and starts_open else self.apart


@dataclass(frozen=True)
class UnionTexts:
    unions: tuple[UnionText, ...] = ()
    read_by_a_cast: frozenset[str] = frozenset()
    start_open: frozenset[str] = frozenset()

    @property
    def pointers(self) -> frozenset[str]:
        return frozenset().union(*(union.pointers for union in self.unions if union.beside_pointers is not None))

    def text(self, read_by_a_cast: frozenset[str], start_open: frozenset[str]) -> tuple[Wrap, ...]:
        return tuple(wrap for union in self.unions for wrap in union.text(read_by_a_cast, bool(start_open)))


@dataclass
class _Unit:
    types: _Types
    code: str

    def written(self, begin: int, end: int) -> str:
        return " ".join(self.code[begin:end].encode("latin-1").decode("utf-8").split())

    def end_of_the_declaration(self, begin: int) -> int:
        depth = 0
        for token in _DECLARATION_TOKEN_RE.finditer(self.code, begin):
            depth += (token["open"] is not None) - (token["close"] is not None)
            if token["end"] and depth == 0:
                return token.end()
        raise RefusedCode(f"the end of the declaration `{shortened(self.code[begin:])}` cannot be found", begin)

    def name_in_the_union(self, member: dict) -> str:
        if member.get("name"):
            return member["name"]
        record = self.types.meaning(member).record
        inside = next(filter(None, map(self.name_in_the_union, _members(record) if record else ())), "")
        return f"{INSIDE}{inside}"

    def _is_a_pointer(self, member: dict) -> bool:
        is_an_array, pointer, _ = self.types.meaning(member)
        return bool(pointer) and not is_an_array

    def pointers_beside(self, member: dict) -> str:
        struct, name = self.types.meaning(member).record, self.name_in_the_union(member)
        if struct is None or _is_a_union(struct) or _has(struct, PACKED, PACKED_BY_A_PRAGMA):
            return ""
        shown, others = [], []
        for begin, together in _declared_together(struct).items():
            written = self.written(begin, self.end_of_the_declaration(begin))
            if _NAMES_A_TYPE_RE.search(written) or any(_has(part, ALIGNED) for part in together):
                break
            if not all(map(self._is_a_pointer, together)):
                others.append(written)
                continue
            shown += [_as_one_member(others, f"{name}_{len(shown)}")] if others else []
            shown.append(written)
            others = []
        return " ".join([f"char {MARK_OF_AN_ADDED_RECORD}{name}[0];", *shown]) if shown else ""

    def with_its_own_braces(self, initialiser: dict) -> Iterator[Wrap]:
        for value in filter(has_source, children(initialiser)):
            begin = source_offset(value)
            is_named = self.code.startswith(DESIGNATOR_STARTS, begin) or self.code[:begin].rstrip().endswith(DESIGNATED)
            if not is_named:
                braces = 1 + (value["kind"] == INITIALISER_LIST and not self.code.startswith(OPEN, begin))
                yield Wrap(begin, end_offset(value), OPEN * braces, CLOSE * braces)

    def read_a_union(self, union: dict, initialisers: dict[str, list[dict]]) -> UnionText | None:
        held = self.types.held_by_the_members(union)
        with_pointers = [part.pointers for part in held if part.pointers]
        pointers, has_arrays = frozenset().union(*with_pointers), any(part.arrays for part in held)
        if not has_arrays and not pointers:
            return None
        is_packed = _has(union, PACKED_BY_A_PRAGMA)
        apart, beside = [], []
        for begin, together in _declared_together(union).items():
            name = self.name_in_the_union(together[0]) + "_packed" * is_packed
            wrap = self.set_apart(begin, name)
            braces = [brace for member in together for value in initialisers.get(member["id"], ()) for brace in self.with_its_own_braces(value)]
            apart += [wrap, *braces]
            if has_arrays and not all(map(self._is_a_pointer, together)):
                start = self.pointers_beside(together[0])
                beside += [replace(wrap, closing=f"{wrap.closing} struct {{ {start} }} {START_OF_A_STRUCT}{name};") if start else wrap, *braces]
        are_apart = UNKNOWN_POINTER not in pointers and 1 in (len(pointers), len(with_pointers))
        may_be_shown = are_apart and not is_packed and not any(part.arrays_of_pointers for part in held)
        return UnionText(tuple(apart), pointers, tuple(beside) if may_be_shown else None)

    def set_apart(self, begin: int, name: str) -> Wrap:
        return Wrap(begin, self.end_of_the_declaration(begin), f"{UNION} {{ ", f" char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }};")

    def read_a_hidden_union(self, begin: int) -> list[Wrap]:
        found, end = [], self.code.index(OPEN, begin) + 1
        while not self.code.startswith(CLOSE, begin := _NEXT_RE.match(self.code, end).end()):
            found.append(self.set_apart(begin, f"{HIDDEN}{len(found)}"))
            end = found[-1].end
        return found

    def refuse_a_cast(self, cast: dict, unions: Mapping[str, UnionText]) -> None:
        union, [operand] = self.types.meaning(cast).record, children(cast)
        if union is not None and union["id"] not in unions:
            return
        members = _members(union) if union else []
        member = next((member["name"] for member in members if spelled_type(member["type"]) == spelled_type(operand["type"])), "member")
        code = shortened(self.written(source_offset(cast), end_offset(cast)))
        raise RefusedCode(CAST.format(code=code, member=member, union=cast["type"]["qualType"]), source_offset(cast))

    def holds_a_union(self, node: dict, unions: Collection[str]) -> bool:
        record = self.types.meaning(node).record
        return record is not None and (record["id"] in unions or any(self.holds_a_union(member, unions) for member in _members(record)))

    def starts_open(self, node: dict, unions: Collection[str]) -> bool:
        if node["kind"] == CALL:
            return library_name(node) in BLOCKS_WITH_OPEN_BYTES
        if node["kind"] == PARAMETER_DECL or not is_automatic(node) or not self.holds_a_union(node, unions):
            return False
        start = next((part for part in children(node) if part["kind"] == INITIALISER_LIST), None)
        return "init" not in node or (start is not None and _ONLY_ZEROS_RE.fullmatch(self.code, source_offset(start), end_offset(start)) is None)

    def read_by_a_cast(self, node: dict) -> frozenset[str]:
        [operand], target = children(node), spelled_type(node["type"])
        start = start_of(operand)
        is_a_new_block = start["kind"] == CALL and library_name(start) in OWN_ALLOCATORS
        if POINTER not in target or target.endswith(FUNCTION_END) or is_a_new_block:
            return frozenset()
        if not target.endswith(POINTER):
            return frozenset({UNKNOWN_POINTER})
        if self.types.pointer(target) == self.types.pointer(spelled_type(operand["type"])):
            return frozenset()
        return self.types.held({**node, "type": {"qualType": target.removesuffix(POINTER).strip()}}).pointers


def union_texts(root: dict, text: str) -> UnionTexts:
    code = without_directives(without_digraphs(text.encode("utf-8").decode("latin-1")))
    unit = _Unit(_Types(root, code), code)
    written = list(nodes(root))
    initialisers: dict[str, list[dict]] = {}
    for node in written:
        if node["kind"] == INITIALISER_LIST and INITIALISED_MEMBER_OF_A_UNION in node:
            initialisers.setdefault(node[INITIALISED_MEMBER_OF_A_UNION].get("id"), []).append(node)
    unions = {node["id"]: unit.read_a_union(node, initialisers) for node in written if _is_a_definition(node) and _is_a_union(node)}
    apart = {union: read for union, read in unions.items() if read is not None}
    hidden = [wrap for begin, _ in hidden_definitions(root, code) if code.startswith(UNION, begin) for wrap in unit.read_a_hidden_union(begin)]
    shown = {member["id"] for node in written if node["kind"] == RECORD_DECL for member in _members(node)}
    hidden += [brace for member, values in initialisers.items() if member not in shown for value in values for brace in unit.with_its_own_braces(value)]
    for cast in (node for node in written if node.get("castKind") == CAST_TO_A_UNION):
        unit.refuse_a_cast(cast, apart)
    read_by_a_cast = (unit.read_by_a_cast(node) for node in written if node.get("castKind") in CASTS_TO_A_POINTER)
    start_open = frozenset(library_name(node) if node["kind"] == CALL else node["name"] for node in written if unit.starts_open(node, apart))
    return UnionTexts((*apart.values(), *([UnionText(tuple(hidden))] if hidden else [])), frozenset().union(*read_by_a_cast), start_open)
