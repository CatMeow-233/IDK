from __future__ import annotations

import math
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.c_text import LITERAL, without_directives
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, RECORD_DECL, TYPEDEF_DECL, RefusedCode, Wrap, children, end_offset, has_source, nodes,
    shortened, source_offset, spelled_type,
)
from leanc.rules.initialisers import DESIGNATOR_STARTS, INITIALISED_MEMBER_OF_A_UNION, OPEN, without_digraphs
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = [
    "ADDED_MEMBER", "CAST", "LONG_ARRAY_IN_A_UNION", "MARK_OF_AN_ADDED_RECORD", "MOST_ELEMENTS_CBMC_SPLITS", "START_OF_A_STRUCT",
    "long_arrays_apart",
]

MOST_ELEMENTS_CBMC_SPLITS = 64
MAY_BE_LONG = MOST_ELEMENTS_CBMC_SPLITS + 1
ADDED_MEMBER = f"{INSERTED_PREFIX}union_"
MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT = f"{ADDED_MEMBER}mark_", f"{ADDED_MEMBER}start_"
UNION, CLOSE, POINTER, TYPE_OF, ATTRIBUTE, NEWLINE = "union", "}", "*", "typeof", "__attribute__", "\n"
DESIGNATED, RECORDS = ("=", ":"), ("struct ", "union ")
PACKED, PACKED_BY_A_PRAGMA, ALIGNED = "PackedAttr", "MaxFieldAlignmentAttr", "AlignedAttr"
SCOPES = frozenset({FUNCTION_DECL, "CompoundStmt", "ForStmt"})
NAME_OF_A_TYPEDEF, OWNED_RECORD, CAST_TO_A_UNION = "typeAliasDeclId", "ownedTagDecl", "ToUnion"
LONG_ARRAY_IN_A_UNION = (
    "CBMC can read an old value from an array of more than 64 elements in a union, and Lean C could not set such an array apart; define the "
    "union type and the types of its members on their own first, not inside an expression or a parameter list, and give an aligned array a "
    "length that is a multiple of its alignment"
)
CAST = (
    "CBMC cannot convert `{code}`: Lean C sets the member `{member}`, which holds an array of more than 64 elements, apart in the copy of "
    "the union that CBMC reads; name the member instead, as in `({union}){{.{member} = ...}}`"
)
_NUMBER_RE = re.compile(r"\d+")
_LENGTHS_RE = re.compile(r"(?:\[\d*\])+$")
_POINTERS_RE = re.compile(r"\([*^][^()]*?(?P<lengths>(?:\[\d*\])*)\)")
_PLACE_RE = re.compile(r":\d+:\d+(?=\)$)")
_PLAIN_TYPE_RE = re.compile(r"[\w$ ]+")
_DECLARATION_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|(?P<end>;)")
_NAMES_A_TYPE_RE = re.compile(r"\b(?:union|enum)\b[^;{]*\{|\bstruct\s+[^;{\s][^;{]*\{")
_UNION_RE = re.compile(rf"\b{UNION}\b")


def _members(record: dict) -> list[dict]:
    return [part for part in children(record) if part["kind"] == FIELD_DECL and (part.get("name") or not part.get(BIT_FIELD_MARK))]


def _declared_together(record: dict) -> Iterator[tuple[int, list[dict]]]:
    declared: dict[int, list[dict]] = {}
    for part in children(record):
        if part["kind"] == FIELD_DECL:
            declared.setdefault(source_offset(part), []).append(part)
    yield from declared.items()


def _is_a_definition(node: dict) -> bool:
    return node["kind"] == RECORD_DECL and bool(node.get("completeDefinition"))


def _is_a_union(record: dict) -> bool:
    return record["tagUsed"] == UNION


def _has(record: dict, *attributes: str) -> bool:
    return any(part["kind"] in attributes for part in children(record))


def _end(node: dict) -> int:
    return end_offset(node) if has_source(node) else 0


def _type_as_named(node: dict) -> str:
    described = node["type"]
    return spelled_type({"qualType": described["qualType"]} if NAME_OF_A_TYPEDEF in described else described)


class _Declared(NamedTuple):
    known_from: int
    end_of_the_scope: float
    node: dict


class _Meaning(NamedTuple):
    most_elements: int
    record: dict | None = None


@dataclass
class _Types:
    root: dict
    code: str
    declared: dict[str, list[_Declared]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        defined: dict[str, dict] = {}
        pending: list[tuple[dict, float]] = [(self.root, math.inf)]
        while pending:
            node, end = pending.pop()
            if _is_a_definition(node):
                defined[node["id"]] = node
                begin = source_offset(node) if has_source(node) else 0
                self._declare(f"{node['tagUsed']} {node['name']}" if node.get("name") else self._place(begin), begin, end, node)
            elif node["kind"] == TYPEDEF_DECL:
                owned = (defined.get((part.get(OWNED_RECORD) or {}).get("id")) for part in nodes(node))
                own = next((record for record in owned if record and node["type"]["qualType"] == f"{record['tagUsed']} {node['name']}"), None)
                self._declare(node["name"], _end(node) + 1, end, own if own is not None and not own.get("name") else node)
            inner = end_offset(node) if node["kind"] in SCOPES and has_source(node) else end
            pending.extend((child, inner) for child in reversed(children(node)))

    def _place(self, begin: int) -> str:
        return f":{self.code.count(NEWLINE, 0, begin) + 1}:{begin - self.code.rfind(NEWLINE, 0, begin)}"

    def _declare(self, name: str, known_from: int, end: float, node: dict) -> None:
        self.declared.setdefault(name, []).append(_Declared(known_from, end, node))

    def meaning(self, node: dict) -> _Meaning:
        most = 0
        while True:
            name, at = _type_as_named(node), _end(node)
            if TYPE_OF in name:
                return _Meaning(MAY_BE_LONG)
            pointers = _POINTERS_RE.search(name)
            lengths = pointers["lengths"] if pointers else "".join(_LENGTHS_RE.findall(name))
            element = name.removesuffix(lengths).strip()
            most = max(most, *map(int, _NUMBER_RE.findall(name if ATTRIBUTE in name else lengths)), 0)
            if pointers or element.endswith(POINTER) or ATTRIBUTE in name:
                return _Meaning(most)
            place = _PLACE_RE.search(element)
            known = [found for found in self.declared.get(place[0] if place else element, ()) if found.known_from <= at <= found.end_of_the_scope]
            if not known:
                is_open = element.startswith(RECORDS) or (place is None and _PLAIN_TYPE_RE.fullmatch(element) is None)
                return _Meaning(max(most, MAY_BE_LONG) if is_open else most)
            node = known[-1].node
            if node["kind"] == RECORD_DECL:
                return _Meaning(most, node)

    def holds_a_long_array(self, member: dict) -> bool:
        most, record = self.meaning(member)
        inside = [] if record is None or _is_a_union(record) else _members(record)
        return most > MOST_ELEMENTS_CBMC_SPLITS or any(map(self.holds_a_long_array, inside))


@dataclass
class _Unit:
    types: _Types
    code: str
    apart: set[str] = field(default_factory=set)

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
        return next(filter(None, map(self.name_in_the_union, _members(record) if record else ())), "")

    def mark(self, member: dict) -> str:
        return f"char {MARK_OF_AN_ADDED_RECORD}{self.name_in_the_union(member)} : 1;"

    def members_beside_the_arrays(self, member: dict) -> str:
        most, struct = self.types.meaning(member)
        if most or struct is None or _has(struct, PACKED, PACKED_BY_A_PRAGMA):
            return ""
        copied, up_to_the_last_short_one = [], 0
        for begin, together in _declared_together(struct):
            written = self.written(begin, self.end_of_the_declaration(begin))
            is_long = any(map(self.types.holds_a_long_array, together))
            if _NAMES_A_TYPE_RE.search(written) or (is_long and (len(together) > 1 or _has(together[0], ALIGNED))):
                break
            copied.append(f"{UNION} {{ {self.mark(together[0])} {written} }};" if is_long else written)
            up_to_the_last_short_one = up_to_the_last_short_one if is_long else len(copied)
        copied = copied[:up_to_the_last_short_one]
        own_mark = [] if any(MARK_OF_AN_ADDED_RECORD in part for part in copied) else [self.mark(member)]
        return " ".join([*copied, *own_mark]) if copied else ""

    def read_a_union(self, union: dict) -> Iterator[Wrap]:
        is_packed = _has(union, PACKED_BY_A_PRAGMA)
        for begin, together in _declared_together(union):
            if any(map(self.types.holds_a_long_array, together)):
                self.apart.update(member["id"] for member in together)
                name = self.name_in_the_union(together[0]) + "_packed" * is_packed
                beside = "" if is_packed or len(together) > 1 else self.members_beside_the_arrays(together[0])
                start = f" struct {{ {beside} }} {START_OF_A_STRUCT}{name};" if beside else ""
                closing = f" char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }};{start}"
                yield Wrap(begin, self.end_of_the_declaration(begin), f"{UNION} {{ ", closing)

    def with_its_own_braces(self, initialiser: dict) -> Iterator[Wrap]:
        member = initialiser.get(INITIALISED_MEMBER_OF_A_UNION, {}).get("id")
        for value in filter(has_source, children(initialiser)) if member in self.apart else ():
            begin = source_offset(value)
            is_named = self.code.startswith(DESIGNATOR_STARTS, begin) or self.code[:begin].rstrip().endswith(DESIGNATED)
            if not is_named:
                braces = 1 + (value["kind"] == INITIALISER_LIST and not self.code.startswith(OPEN, begin))
                yield Wrap(begin, end_offset(value), OPEN * braces, CLOSE * braces)

    def refuse_a_cast_to_a_member_apart(self, cast: dict) -> None:
        union, [operand] = self.types.meaning(cast).record, children(cast)
        for member in _members(union) if union else ():
            if member["id"] in self.apart and spelled_type(member["type"]) == spelled_type(operand["type"]):
                code = shortened(self.written(source_offset(cast), end_offset(cast)))
                named = CAST.format(code=code, member=member["name"], union=cast["type"]["qualType"])
                raise RefusedCode(named, source_offset(cast))


def long_arrays_apart(root: dict, text: str) -> tuple[Wrap, ...]:
    code = without_directives(without_digraphs(text.encode("utf-8").decode("latin-1")))
    if _UNION_RE.search(code) is None:
        return ()
    unit = _Unit(_Types(root, code), code)
    apart = [wrap for node in nodes(root) if _is_a_definition(node) and _is_a_union(node) for wrap in unit.read_a_union(node)]
    if not apart:
        return ()
    for cast in (node for node in nodes(root) if node.get("castKind") == CAST_TO_A_UNION):
        unit.refuse_a_cast_to_a_member_apart(cast)
    initialisers = (node for node in nodes(root) if node["kind"] == INITIALISER_LIST)
    return (*apart, *(wrap for initialiser in initialisers for wrap in unit.with_its_own_braces(initialiser)))
