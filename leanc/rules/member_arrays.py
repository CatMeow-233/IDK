from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from leanc.rules.clang_nodes import ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, SUBSCRIPT, UNARY_OPERATOR, inner
from leanc.rules.clang_tree import (
    CODE_IN_A_TYPE, FIELD_DECL, MEMBER, RECORD_DECL, IntegerType, Wrap, end_offset, nodes, source_offset, spelled_type, without_casts,
)
from leanc.rules.constant_values import EvaluatedCode

__all__ = ["ElementKinds", "PointerAccess", "may_be_one_kind", "pointer_accesses", "records_by_name", "type_name"]

POINTER_KIND, UNKNOWN_KIND, UNNAMED_KIND = "pointer", "a type written with typeof", "a struct without a name"
UNNAMED = "(unnamed "
ADDITIONS = frozenset({"+", "-"})
INTEGER_LITERAL = "IntegerLiteral"
STATEMENT_EXPRESSION = "StmtExpr"
RECORD_TYPE, RECORDS = "RecordType", ("struct ", "union ")
TYPE_KEYS = ("type", "argType")
ENDS_OF_THE_ARITHMETIC = frozenset({CALL, STATEMENT_EXPRESSION})
ELEMENT, POINTER = ("(*({ &", "; }))"), ("({ ", "; })")
_TAG_WORD_RE = re.compile(r"\b(?:struct|union|enum)\b\s*")


def type_name(spelled: str) -> str:
    return _TAG_WORD_RE.sub("", spelled.split("[")[0]).strip()


def may_be_one_kind(kinds: Collection[str], others: Collection[str]) -> bool:
    return bool(kinds and others) and (UNKNOWN_KIND in {*kinds, *others} or not set(kinds).isdisjoint(others))


def _known_in_every_unit(kinds: Iterable[str]) -> frozenset[str]:
    return frozenset(UNNAMED_KIND if UNNAMED in kind else kind for kind in kinds)


class ElementKinds:
    def __init__(self, typedefs: dict[str, set[str]], integers: dict[str, IntegerType]) -> None:
        self.typedefs = typedefs
        self.integers = integers

    def of(self, spelled: str) -> frozenset[str]:
        return _known_in_every_unit(self._in_this_unit(spelled))

    def _in_this_unit(self, spelled: str) -> set[str]:
        pending, seen, kinds = [spelled], set(), set()
        while pending:
            spelled = pending.pop()
            name = type_name(spelled)
            if "*" in spelled:
                kinds.add(POINTER_KIND)
            elif name not in seen:
                seen.add(name)
                aliases = self.typedefs.get(name, {UNKNOWN_KIND if CODE_IN_A_TYPE in name else name})
                pending.extend(alias for alias in aliases if type_name(alias) != name)
                if any(type_name(alias) == name for alias in aliases):
                    kinds.add(self._kind(name))
        return kinds

    def _kind(self, name: str) -> str:
        integer = self.integers.get(name)
        return name if integer is None else f"{'signed' if integer.signed else 'unsigned'} {integer.bits}"

    def is_unknown(self, element: str) -> bool:
        types = self.typedefs.get(element, ())
        return len(types) > 1 or (not types and CODE_IN_A_TYPE in element)

    def is_a_record(self, spelled: str) -> bool:
        return spelled.startswith(RECORDS) or spelled in self.typedefs.get(spelled, ())

    def written_out(self, spelled: str) -> str:
        name, opening, lengths = spelled.partition("[")
        aliases = self.typedefs.get(name.strip(), set())
        if len(aliases) != 1 or name.strip() in aliases:
            return spelled
        element, opening_of_the_element, its_lengths = self.written_out(*aliases).partition("[")
        return f"{element}{opening}{lengths}{opening_of_the_element}{its_lengths}"

    def in_member_arrays(self, project: Iterable[dict], declarations: Iterable[dict]) -> frozenset[str]:
        records, pending = records_by_name(declarations), list(project)
        found: set[str] = set()
        while pending:
            types = {(spelled_type(node.get(key)), node["kind"]) for node in nodes(pending.pop()) for key in TYPE_KEYS}
            for spelled, declared_as in types:
                kinds = self._in_this_unit(spelled)
                if "[" in spelled and (declared_as == FIELD_DECL or UNKNOWN_KIND in kinds):
                    found |= kinds
                for name in kinds:
                    pending.extend(records.pop(name, ()))
        return _known_in_every_unit(found)


def records_by_name(declarations: Iterable[dict]) -> dict[str | None, list[dict]]:
    written = [node for declaration in declarations for node in nodes(declaration)]
    names = {node["decl"]["id"]: type_name(spelled_type(node["type"])) for node in written if node["kind"] == RECORD_TYPE}
    records: dict[str | None, list[dict]] = {}
    for record in written:
        if record["kind"] == RECORD_DECL:
            records.setdefault(record.get("name") or names.get(record["id"]), []).append(record)
    return records


def _is_moved(node: dict) -> bool:
    is_sum = node["kind"] == BINARY_OPERATOR and node["opcode"] in ADDITIONS and "*" in spelled_type(node["type"])
    return (is_sum or node["kind"] == SUBSCRIPT) and all(without_casts(part)["kind"] != INTEGER_LITERAL for part in inner(node))


def _holds_a_moved_pointer(pointer: dict) -> bool:
    pending = [pointer]
    while pending:
        node = pending.pop()
        if _is_moved(node):
            return True
        if node["kind"] not in ENDS_OF_THE_ARITHMETIC and node.get("castKind") != LOAD:
            pending.extend(inner(node))
    return False


def _accesses(code: EvaluatedCode) -> Iterator[tuple[str, dict, tuple[str, str]]]:
    for node in code.executed:
        if node["kind"] == SUBSCRIPT:
            pointers = [part for part in inner(node) if "*" in spelled_type(part["type"]) and part.get("castKind") != ARRAY_DECAY]
            if pointers and (_is_moved(node) or _holds_a_moved_pointer(pointers[0])):
                yield spelled_type(node["type"]), node, ELEMENT
        elif node["kind"] == MEMBER and node.get("isArrow") or node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE:
            [pointer] = inner(node)
            if _holds_a_moved_pointer(pointer):
                accessed = spelled_type(pointer["type"]).rpartition("*")[0] if node["kind"] == MEMBER else spelled_type(node["type"])
                yield accessed, pointer, POINTER


@dataclass(frozen=True)
class PointerAccess:
    kinds: frozenset[str]
    exact: Wrap


def pointer_accesses(code: EvaluatedCode, elements: ElementKinds) -> tuple[PointerAccess, ...]:
    return tuple(
        PointerAccess(elements.of(spelled), Wrap(source_offset(place), end_offset(place), *around))
        for spelled, place, around in _accesses(code)
    )
