from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, PARAMETER_DECL, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR,
    called_function, inner, is_automatic, taken_addresses, type_text, variables, without_parentheses,
)
from leanc.rules.clang_tree import ATTRIBUTE_SUFFIX, COMPOUND_ASSIGNMENT, EXTENSION, INITIALISER_LIST, PARENTHESES, children

__all__ = [
    "ASSIGNMENT", "BLOCK", "CASTS_OF_A_POINTER", "CONDITIONALS", "CONDITIONAL_WITHOUT_A_MIDDLE", "NULL_POINTER", "OTHER_TYPE", "POINTER",
    "RETURNS_ITS_FIRST_ARGUMENT", "STATEMENT_EXPRESSION", "SUMS", "CastOfAPlace", "PointerVariables", "Source", "is_a_pointer", "is_an_array", "kind_of_the_type", "sources",
    "start_value", "table_of", "variable_of",
]

BLOCK, STATEMENT_EXPRESSION = "CompoundStmt", "StmtExpr"
CONDITIONALS, CONDITIONAL_WITHOUT_A_MIDDLE = frozenset({"ConditionalOperator", "ChooseExpr"}), "BinaryConditionalOperator"
POINTER, POINTER_TO_AN_ARRAY, END_OF_AN_ARRAY_TYPE = "*", "(*", "]"
_CODE_IN_A_TYPE_RE = re.compile(r"(?:(?<=\btypeof) ?|(?<=\b__vector_size__))\(")
_ARRAY_OF_POINTERS_RE = re.compile(r"\(\*(?:\s*(?:const|volatile|restrict|_Atomic))*\s*\[")
ASSIGNMENT, ONLY_THE_LAST, BACK = "=", ",", "-"
SUMS = frozenset({"+", BACK})
OTHER_TYPE, NULL_POINTER = "BitCast", "NullToPointer"
CASTS_OF_A_POINTER = frozenset({OTHER_TYPE, "NoOp"})
RETURNS_ITS_FIRST_ARGUMENT = frozenset(
    {"strcpy", "strncpy", "strcat", "strncat", "strchr", "strrchr", "memcpy", "memmove", "memset", "__builtin_memset"}
)


class CastOfAPlace(NamedTuple):
    node: dict
    steps_back: bool
    is_moved: bool


class Source(NamedTuple):
    node: dict
    array: dict | None = None
    variable: str | None = None
    is_moved: bool = False
    steps_back: bool = False
    casts: tuple[CastOfAPlace, ...] = ()

    @property
    def is_decayed(self) -> bool:
        return self.node.get("castKind") == ARRAY_DECAY

    @property
    def is_a_row(self) -> bool:
        return self.array is not None and (self.array["kind"] == SUBSCRIPT or self.array.get("opcode") == DEREFERENCE)


def _end_of_the_parentheses(text: str, begin: int) -> int:
    depth = 0
    for at in range(begin, len(text)):
        depth += (text[at] == "(") - (text[at] == ")")
        if depth == 0:
            return at + 1
    return len(text)


def kind_of_the_type(node: dict) -> str:
    spelled, kept, at = type_text(node), "", 0
    while (code := _CODE_IN_A_TYPE_RE.search(spelled, at)) is not None:
        kept, at = kept + spelled[at : code.start()], _end_of_the_parentheses(spelled, code.end() - 1)
    return kept + spelled[at:]


def is_a_pointer(node: dict) -> bool:
    return POINTER in kind_of_the_type(node)


def is_an_array(node: dict) -> bool:
    spelled = kind_of_the_type(node)
    return _ARRAY_OF_POINTERS_RE.search(spelled) is not None or (spelled.endswith(END_OF_AN_ARRAY_TYPE) and POINTER_TO_AN_ARRAY not in spelled)


def variable_of(node: dict) -> str | None:
    node = without_parentheses(node)
    return node["referencedDecl"]["id"] if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] in (VAR_DECL, PARAMETER_DECL) else None


def _passed_on(node: dict) -> list[dict]:
    parts, kind, opcode = children(node), node["kind"], node.get("opcode")
    if kind in (PARENTHESES, INITIALISER_LIST) or opcode == EXTENSION or (node.get("castKind") in CASTS_OF_A_POINTER and is_a_pointer(parts[0])):
        return parts
    if kind == BINARY_OPERATOR and opcode in (ASSIGNMENT, ONLY_THE_LAST):
        return parts[-1:]
    if kind in CONDITIONALS:
        return parts[1:]
    if kind == CONDITIONAL_WITHOUT_A_MIDDLE:
        return [parts[0], parts[-1]]
    if kind == STATEMENT_EXPRESSION:
        return children(parts[0])[-1:]
    if kind == UNARY_OPERATOR and opcode == ADDRESS_OF and (place := without_parentheses(parts[0])).get("opcode") == DEREFERENCE:
        return children(place)
    return []


def _pointer_part(node: dict) -> list[dict]:
    return list(filter(is_a_pointer, children(node)))[:1]


def _moved(node: dict) -> list[dict]:
    parts = children(node)
    if node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF:
        place = without_parentheses(parts[0])
        return _pointer_part(place) if place["kind"] == SUBSCRIPT else []
    if node["kind"] == BINARY_OPERATOR and node["opcode"] in SUMS:
        return _pointer_part(node)
    return parts[1:2] if node["kind"] == CALL and called_function(node) in RETURNS_ITS_FIRST_ARGUMENT else []


def _source(node: dict) -> Source:
    parts = children(node)
    if node.get("castKind") == ARRAY_DECAY:
        return Source(node, without_parentheses(parts[0]))
    if node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF and is_an_array(without_parentheses(parts[0])):
        return Source(node, without_parentheses(parts[0]))
    if node.get("castKind") == LOAD or node.get("opcode") in STEPS or node["kind"] == COMPOUND_ASSIGNMENT:
        return Source(node, variable=variable_of(parts[0]), is_moved=True)
    return Source(node, is_moved=node["kind"] == CALL)


def sources(pointer: dict) -> Iterator[Source]:
    passed_on, moved = _passed_on(pointer), _moved(pointer)
    for source in chain.from_iterable(map(sources, passed_on)):
        cast = CastOfAPlace(pointer, source.steps_back, source.is_moved)
        yield source._replace(casts=(*source.casts, cast)) if pointer.get("castKind") == OTHER_TYPE else source
    for source in chain.from_iterable(map(sources, moved)):
        yield source._replace(is_moved=True, steps_back=source.steps_back or pointer.get("opcode") == BACK)
    if not passed_on and not moved:
        yield _source(pointer)


def table_of(row: dict) -> Iterator[Source]:
    for source in chain.from_iterable(map(sources, _pointer_part(row))):
        if source.is_a_row:
            yield from table_of(source.array)
        else:
            yield source


def start_value(declaration: dict) -> list[dict]:
    values = [part for part in children(declaration) if not part["kind"].endswith(ATTRIBUTE_SUFFIX)]
    return values[:1] if "init" in declaration else []


@dataclass(frozen=True)
class PointerVariables:
    blocks: dict[str, dict] = field(default_factory=dict)
    values: dict[str, list[dict]] = field(default_factory=dict)
    set_otherwise: set[str | None] = field(default_factory=set)

    @classmethod
    def of(cls, function: dict) -> PointerVariables:
        found = cls()
        reached = {declared["id"] for taken in taken_addresses(function) for declared in variables(children(taken)[0])}
        [body] = (part for part in children(function) if part["kind"] == BLOCK)
        pending = [(function, body)]
        while pending:
            node, block = pending.pop()
            if is_automatic(node) and is_a_pointer(node) and node["id"] not in reached:
                found.blocks[node["id"]] = block
                found.values.setdefault(node["id"], []).extend(start_value(node))
                found.set_otherwise.update([node["id"]] if node["kind"] == PARAMETER_DECL else ())
            elif node["kind"] == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT:
                place, value = children(node)
                found.values.setdefault(variable_of(place) or "", []).append(value)
            elif node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in STEPS:
                found.set_otherwise.add(variable_of(children(node)[0]))
            pending.extend((part, part if part["kind"] == BLOCK else block) for part in inner(node))
        return found
