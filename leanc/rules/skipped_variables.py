from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from functools import cached_property
from itertools import product
from math import prod
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, RECORD_DECL, VAR_DECL
from leanc.rules import clang_tree
from leanc.rules.c_text import LITERAL
from leanc.rules.clang_nodes import CONSTANT, LOAD, REFERENCE, inner, is_automatic, nodes, own_qualifiers, parts_of_the_object, type_text
from leanc.rules.clang_tree import ENUM_DECL, TYPEDEF_DECL, RefusedCode, Wrap, end_of_the_name, end_offset, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, DECLARATION, GOTO, LABEL, declared_in, statement_end
from leanc.rules.skipped_declarations import CASES, SWITCH

__all__ = ["BLOCK", "CANNOT_BE_MOVED", "LABELS", "OWN_PREFIX", "keeps_a_literal", "moved_declarations", "own_types"]

BLOCK, LABELS = ("{ ", " }"), CASES | {LABEL}
OWN_PREFIX, PUT_PREFIX = f"{INSERTED_PREFIX}own_", f"{INSERTED_PREFIX}put_"
CANNOT_BE_MOVED = (
    "a jump passes the declaration of `{name}` in a function that may call itself: CBMC then loses the value of `{name}` in the calling "
    "instance, and Lean C cannot move the declaration in front of the jump; declare `{name}` before the jump, or before the switch"
)
LOCAL_TYPES = frozenset({TYPEDEF_DECL, RECORD_DECL, ENUM_DECL})
MOST_COPIED_ELEMENTS = 64
_WORD_RE = re.compile(r"\w+")
_CONSTANT_RE, _CONSTANT_OR_ARRAY_RE = re.compile(rf"\b{CONSTANT}\b"), re.compile(rf"\b{CONSTANT}\b|\[")
_LENGTH_RE = re.compile(r"\[(\d+)\]")
_NAME = r"[\w$\\\x80-\xff]+"
_NAME_OF_AN_OBJECT_RE = re.compile(rf"{LITERAL}|\.\.\.|(?:\.|->|(?<![\w$])(?:struct|union|enum|goto)\s)\s*{_NAME}|(?P<name>{_NAME})")
_NOT_A_NAME_RE = re.compile(r"\bunnamed\b.* at |\btypeof\b|\b__attribute__\b")


class _Jump(NamedTuple):
    source: int
    target: int

    def enters(self, begin: int, end: int) -> bool:
        return begin <= self.target < end and not begin <= self.source < end


def keeps_a_literal(node: dict) -> bool:
    parts = list(nodes(node))
    loaded = (parts_of_the_object(inner(part)[0]) for part in parts if part.get("castKind") == LOAD)
    read_at_once = {id(next((part for part in place if part["kind"] == COMPOUND_LITERAL), None)) for place in loaded}
    return any(part["kind"] == COMPOUND_LITERAL and id(part) not in read_at_once for part in parts)


def _behind_its_labels(statement: dict) -> dict:
    while statement["kind"] in LABELS:
        statement = inner(statement)[-1]
    return statement


def _is_a_declaration(statement: dict) -> bool:
    return statement["kind"] == DECLARATION


def _cases_of(switch: dict) -> Iterator[dict]:
    inside = clang_tree.nodes(inner(switch)[-1], lambda node: [] if node["kind"] == SWITCH else inner(node))
    return (node for node in inside if node["kind"] in CASES)


def _jumps(code: Collection[dict]) -> Iterator[_Jump]:
    labels = {node["declId"]: source_offset(node) for node in code if node["kind"] == LABEL}
    for node in code:
        if node["kind"] == GOTO:
            yield _Jump(source_offset(node), labels[node["targetLabelDeclId"]])
        elif node["kind"] == SWITCH:
            yield from (_Jump(source_offset(node), source_offset(case)) for case in _cases_of(node))


def _changed_variables(code: Iterable[dict]) -> set[str]:
    read = {id(part) for node in code if node.get("castKind") == LOAD for part in parts_of_the_object(inner(node)[0])}
    return {node["referencedDecl"]["id"] for node in code if node["kind"] == REFERENCE and id(node) not in read}


class _Type(NamedTuple):
    spelled: str
    lengths: list[int]

    @classmethod
    def of(cls, variable: dict, unknown: Collection[str], typedefs: Mapping[str, str]) -> _Type | None:
        for spelled in (type_text(variable), variable["type"]["qualType"]):
            begin, end = own_qualifiers(spelled)
            own = _CONSTANT_RE.sub("", spelled[begin:end])
            lengths = [int(length) for length in _LENGTH_RE.findall(own)]
            hides_a_part = any(_CONSTANT_OR_ARRAY_RE.search(typedefs.get(word, "")) for word in _WORD_RE.findall(own))
            if _NOT_A_NAME_RE.search(spelled) is None and unknown.isdisjoint(_WORD_RE.findall(spelled)) and not hides_a_part:
                return cls(spelled[:begin] + own + spelled[end:], lengths)
        return None

    def value_of(self, name: str, own: str, is_set: bool) -> str:
        if self.lengths and not is_set:
            return f"__CPROVER_havoc_object(&{name})"
        places = ("".join(f"[{at}]" for at in place) for place in product(*map(range, self.lengths)))
        return ", ".join(f"{name}{place} = {own}{place}" for place in places)


def own_types(root: dict) -> dict[str, str]:
    typedefs = ((node["name"], type_text(node)) for node in nodes(root) if node["kind"] == TYPEDEF_DECL)
    return {name: spelled[slice(*own_qualifiers(spelled))] for name, spelled in typedefs}


class _Function:
    def __init__(self, function: dict, typedefs: Mapping[str, str], data: bytes) -> None:
        self.typedefs, self.data = typedefs, data
        self.code, everything = list(nodes(function)), list(clang_tree.nodes(function))
        self.named = [(source_offset(node), node["referencedDecl"]) for node in everything if node["kind"] == REFERENCE]
        self.declared = {node["id"]: source_offset(node) for node in everything if node["kind"] == VAR_DECL}
        self.shown = {node["loc"]["offset"] for node in everything if "offset" in (node.get("loc") or {})}
        self.shown |= {source_offset(node) for node in everything if node["kind"] in (REFERENCE, LABEL)}
        self.begin, self.end = source_offset(function), end_offset(function)
        self.types = [(source_offset(node), node["name"]) for node in everything if node["kind"] in LOCAL_TYPES and "name" in node]
        self.jumps = list(_jumps(self.code))
        self.goes_back = any(jump.target < jump.source for jump in self.jumps)
        self.changed = _changed_variables(self.code)
        self.switches = {id(inner(node)[-1]): node for node in self.code if node["kind"] == SWITCH}

    @cached_property
    def names_not_shown(self) -> list[tuple[int, str]]:
        code = self.data[self.begin : self.end].decode("latin-1")
        named = ((self.begin + found.start(), found["name"]) for found in _NAME_OF_AN_OBJECT_RE.finditer(code))
        return [(place, name) for place, name in named if name is not None and place not in self.shown]

    def is_named_unseen(self, variable: dict, places: range) -> bool:
        spelled = self.data[variable["loc"]["offset"] : end_of_the_name(variable)].decode("latin-1")
        return any(name == spelled and place in places for place, name in self.names_not_shown)

    def home_of(self, block: dict) -> dict | None:
        entering = {jump.source for jump in self.jumps if jump.enters(source_offset(block), end_offset(block))}
        if not entering:
            return block
        switch = self.switches.get(id(block))
        return switch if switch is not None and entering == {source_offset(switch)} else None

    def type_at(self, home: dict, variable: dict) -> _Type | None:
        name, before = variable["name"], range(source_offset(home), variable["loc"]["offset"])
        others = (other for place, other in self.named if place in before and other.get("name") == name)
        if name in self.typedefs or any(self.declared.get(other["id"], -1) not in before for other in others):
            return None
        if self.is_named_unseen(variable, before):
            return None
        found = _Type.of(variable, {name for place, name in self.types if place in before}, self.typedefs)
        is_too_long = found is not None and "init" in variable and prod(found.lengths) > MOST_COPIED_ELEMENTS
        return None if is_too_long else found

    def with_a_value(self, declaration: dict, variable: dict, kind: _Type) -> Wrap:
        name, begin, is_set = variable["name"], variable["loc"]["offset"], "init" in variable
        if not is_set and not self.goes_back:
            return Wrap(begin, begin, OWN_PREFIX, "")
        value = kind.value_of(name, OWN_PREFIX + name, is_set)
        if len(inner(declaration)) == 1:
            return Wrap(begin, statement_end(declaration, self.data), OWN_PREFIX, f" {value};")
        return Wrap(begin, end_offset(variable), OWN_PREFIX, f", *{PUT_PREFIX}{name} = ({value}, (void *)0)")

    def moved_in(self, block: dict) -> Iterator[Wrap]:
        home, end, moved = self.home_of(block), end_offset(block), ""
        for declaration in filter(_is_a_declaration, map(_behind_its_labels, inner(block))):
            if any(jump.enters(end_offset(declaration), end) for jump in self.jumps):
                declared = [variable for variable in inner(declaration) if variable["kind"] == VAR_DECL and is_automatic(variable)]
                kinds = [None if home is None else self.type_at(home, variable) for variable in declared]
                for variable, kind in zip(declared, kinds, strict=True):
                    if kind is not None:
                        moved += f"__typeof__({kind.spelled}) {variable['name']}; "
                        yield self.with_a_value(declaration, variable, kind)
                    elif variable["id"] in self.changed:
                        raise RefusedCode(CANNOT_BE_MOVED.format(name=variable["name"]), variable["loc"]["offset"])
                if len(declared) == len(inner(declaration)) and None not in kinds and not keeps_a_literal(declaration):
                    yield Wrap(source_offset(declaration), statement_end(declaration, self.data), *BLOCK)
        if moved:
            yield declared_in(block, moved) if home is block else Wrap(source_offset(home), statement_end(home, self.data), f"{{ {moved}", " }")


def moved_declarations(function: dict, typedefs: Mapping[str, str], data: bytes) -> Iterator[Wrap]:
    read = _Function(function, typedefs, data)
    for block in (node for node in read.code if node["kind"] == FUNCTION_BODY_KIND):
        yield from read.moved_in(block)
