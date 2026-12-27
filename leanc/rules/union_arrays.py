from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from leanc.rules.c_text import LITERAL, without_directives
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, RECORD_DECL, TYPEDEF_DECL, RefusedCode, Wrap, children, end_offset, has_source,
    hidden_definitions, nodes, shortened, source_offset, spelled_type, typedefs_of,
)
from leanc.rules.initialisers import DESIGNATOR_STARTS, INITIALISED_MEMBER_OF_A_UNION, OPEN, without_digraphs
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = ["ADDED_MEMBER", "MARK_OF_AN_ADDED_RECORD", "START_OF_A_STRUCT", "long_arrays_apart"]

MOST_ELEMENTS_CBMC_SPLITS = 64
ADDED_MEMBER = f"{INSERTED_PREFIX}union_"
MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT = f"{ADDED_MEMBER}mark_", f"{ADDED_MEMBER}start_"
UNION, CLOSE, POINTER, TYPE_OF, NEWLINE = "union", "}", "*", "typeof", "\n"
DESIGNATED, RECORDS = ("=", ":"), ("struct ", "union ")
PACKED, PACKED_BY_A_PRAGMA = "PackedAttr", "MaxFieldAlignmentAttr"
HIDDEN = (
    "CBMC can read an old value from an array of more than 64 elements in a union, and Lean C does not see the members of the union "
    "`{code}`, which is defined inside an expression or a parameter list; define the type on its own first"
)
_LENGTHS_RE = re.compile(r"(?:\[\d*\])+$")
_POINTERS_RE = re.compile(r"\([*^][^()]*?(?P<lengths>(?:\[\d*\])*)\)")
_PLACE_RE = re.compile(r"(:\d+:\d+)\)$")
_SCOPE_RE = re.compile(r"[\w$]+::")
_BRACKETS_RE = re.compile(r"\[([^\]]*)\]")
_DECLARATION_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|(?P<end>;)")
_HELD_TYPE_RE = re.compile(r"(?<![\w$])(?:(?:struct|union)\s+)?[A-Za-z_]\w*+(?!\s*[*{])")
_DEFINED_RECORD_RE = re.compile(r"\b(?:struct|union)\s+[A-Za-z_]\w*(?=\s*\{)")
_UNION_RE = re.compile(rf"\b{UNION}\b")


def _members(record: dict) -> list[dict]:
    return [part for part in children(record) if part["kind"] == FIELD_DECL and (part.get("name") or not part.get(BIT_FIELD_MARK))]


def _is_a_union(record: dict) -> bool:
    return record["tagUsed"] == UNION


def _has(record: dict, *attributes: str) -> bool:
    return any(part["kind"] in attributes for part in children(record))


@dataclass(frozen=True)
class _Meaning:
    most_elements: int
    records: tuple[dict, ...]


@dataclass
class _Types:
    root: dict
    code: str
    records: dict[str, list[dict]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.typedefs = typedefs_of(self.root)
        defined = {}
        for node in nodes(self.root):
            if node["kind"] == RECORD_DECL and node.get("completeDefinition"):
                defined[node["id"]] = node
                name = f"{node['tagUsed']} {node['name']}" if node.get("name") else self._place(source_offset(node))
                self.records.setdefault(name, []).append(node)
            elif node["kind"] == TYPEDEF_DECL:
                for owned in {(part.get("ownedTagDecl") or {}).get("id") for part in nodes(node)} & defined.keys():
                    self.records.setdefault(node["name"], []).append(defined[owned])

    def _place(self, begin: int) -> str:
        return f":{self.code.count(NEWLINE, 0, begin) + 1}:{begin - self.code.rfind(NEWLINE, 0, begin)}"

    def meaning(self, spelled: str) -> _Meaning:
        pending, seen, most, records = [spelled], set(), 0, {}
        while pending:
            name = pending.pop()
            if name in seen:
                continue
            seen.add(name)
            pointers = _POINTERS_RE.search(name)
            lengths = pointers["lengths"] if pointers else "".join(_LENGTHS_RE.findall(name))
            most = max([most, *(int(length) for length in _BRACKETS_RE.findall(lengths) if length)])
            element = name.removesuffix(lengths).strip()
            if pointers or element.endswith(POINTER):
                continue
            place = _PLACE_RE.search(element)
            element = place[1] if place else _SCOPE_RE.sub("", element)
            is_a_record = bool(place) or element.startswith(RECORDS)
            if element.startswith(TYPE_OF) or (is_a_record and element not in self.records):
                most = max(most, MOST_ELEMENTS_CBMC_SPLITS + 1)
            records.update((record["id"], record) for record in self.records.get(element, ()))
            pending += self.typedefs.get(element, ())
        return _Meaning(most, tuple(records.values()))

    def hold_a_long_array(self, spelled: str, *, below_unions: bool = False) -> bool:
        meaning = self.meaning(spelled)
        inside = (record for record in meaning.records if below_unions or not _is_a_union(record))
        return meaning.most_elements > MOST_ELEMENTS_CBMC_SPLITS or any(
            self.hold_a_long_array(spelled_type(member["type"]), below_unions=below_unions) for record in inside for member in _members(record)
        )

    def hidden_union_with_a_long_array(self) -> tuple[int, str] | None:
        hidden = list(hidden_definitions(self.root, self.code))
        long = {" ".join(name.split()) for _, text in hidden if _spells_a_long_array(text) for name in _DEFINED_RECORD_RE.findall(text)}
        unions = ((offset, text) for offset, text in hidden if _UNION_RE.search(text))
        return next(((offset, text) for offset, text in unions if _spells_a_long_array(text) or self._holds_one_of(text, long)), None)

    def _holds_one_of(self, definition: str, long: set[str]) -> bool:
        held = {" ".join(name.split()) for name in _HELD_TYPE_RE.findall(definition)}
        known = (name for name in held if name in self.records or name in self.typedefs)
        return not held.isdisjoint(long) or any(self.hold_a_long_array(name, below_unions=True) for name in known)


def _spells_a_long_array(definition: str) -> bool:
    lengths = filter(None, map(str.strip, _BRACKETS_RE.findall(definition)))
    return any(not length.isdecimal() or int(length) > MOST_ELEMENTS_CBMC_SPLITS for length in lengths)


@dataclass
class _Unit:
    types: _Types
    code: str
    apart: set[str] = field(default_factory=set)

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
        inside = (part for record in self.types.meaning(spelled_type(member["type"])).records for part in _members(record))
        return next(filter(None, map(self.name_in_the_union, inside)), "")

    def members_before_the_array(self, member: dict) -> str:
        meaning = self.types.meaning(spelled_type(member["type"]))
        if meaning.most_elements or len(meaning.records) != 1 or _has(meaning.records[0], PACKED, PACKED_BY_A_PRAGMA):
            return ""
        [struct] = meaning.records
        array = next(part for part in _members(struct) if self.types.hold_a_long_array(spelled_type(part["type"])))
        begin = self.code.index(OPEN, source_offset(struct)) + len(OPEN)
        before = self.code[begin : source_offset(array)]
        return "" if OPEN in before else " ".join(before.encode("latin-1").decode("utf-8").split())

    def read_a_union(self, union: dict) -> Iterator[Wrap]:
        declared: dict[int, list[dict]] = {}
        for member in _members(union):
            declared.setdefault(source_offset(member), []).append(member)
        for begin, together in declared.items():
            if any(self.types.hold_a_long_array(spelled_type(member["type"])) for member in together):
                self.apart.update(member["id"] for member in together)
                name = self.name_in_the_union(together[0]) + "_packed" * _has(union, PACKED_BY_A_PRAGMA)
                mark = f"char {MARK_OF_AN_ADDED_RECORD}{name} : 1; }}"
                before = self.members_before_the_array(together[0]) if len(together) == 1 else ""
                beside = f" struct {{ {before} {mark} {START_OF_A_STRUCT}{name};" if before else ""
                yield Wrap(begin, self.end_of_the_declaration(begin), f"{UNION} {{ ", f" {mark};{beside}")

    def with_its_own_braces(self, initialiser: dict) -> Iterator[Wrap]:
        member = initialiser.get(INITIALISED_MEMBER_OF_A_UNION, {}).get("id")
        for value in filter(has_source, children(initialiser)) if member in self.apart else ():
            begin = source_offset(value)
            is_named = self.code.startswith(DESIGNATOR_STARTS, begin) or self.code[:begin].rstrip().endswith(DESIGNATED)
            if not is_named:
                braces = 1 + (value["kind"] == INITIALISER_LIST and not self.code.startswith(OPEN, begin))
                yield Wrap(begin, end_offset(value), OPEN * braces, CLOSE * braces)


def long_arrays_apart(root: dict, text: str) -> tuple[Wrap, ...]:
    code = without_directives(without_digraphs(text.encode("utf-8").decode("latin-1")))
    if _UNION_RE.search(code) is None:
        return ()
    types = _Types(root, code)
    hidden = types.hidden_union_with_a_long_array()
    if hidden is not None:
        raise RefusedCode(HIDDEN.format(code=shortened(hidden[1])), hidden[0])
    unit = _Unit(types, code)
    unions = [node for node in nodes(root) if node["kind"] == RECORD_DECL and node.get("completeDefinition") and _is_a_union(node)]
    apart = [wrap for union in unions for wrap in unit.read_a_union(union)]
    initialisers = [node for node in nodes(root) if apart and node["kind"] == INITIALISER_LIST]
    return (*apart, *(wrap for initialiser in initialisers for wrap in unit.with_its_own_braces(initialiser)))
