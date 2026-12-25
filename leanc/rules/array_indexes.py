from __future__ import annotations

import re
from dataclasses import dataclass
from math import prod
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARAMETER_DECL, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, called_function,
)
from leanc.rules.clang_tree import (
    CASTS, EXTENSION, FIELD_DECL, IMPLICIT_CAST, MEMBER, PARENTHESES, SELECTIONS, UNSIGNED_INT, Wrap, children, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import (
    CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_ARRAY, TEXT_BEYOND_THE_ARRAY, asserted_before, checked_value, size_of_an_element,
)
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_WRITERS
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.printf_formats import lengths_behind_the_format

__all__ = ["NamedArrays", "TextArrays", "array_index_checks", "bytes_of_an_array", "text_checks"]

STRING_LITERAL = "StringLiteral"
OBJECTS = frozenset({REFERENCE, STRING_LITERAL, "CompoundLiteralExpr", "PredefinedExpr"})
SUMS, VARIABLES = frozenset({"+", "-"}), frozenset({VAR_DECL, PARAMETER_DECL})
LINKS_OF_A_SUM = frozenset({IMPLICIT_CAST, PARENTHESES, "IntegerLiteral"})
LONG = "long"
LONG_BITS = 64
POINTER_BITS, DEFAULT_OBJECT_BITS = 64, 8
OUTSIDE = "`{code}` is a constant address outside the array, which is undefined"
UNKNOWN = "Lean C cannot tell whether the constant address `{code}` lies inside the array; write its index as a number"
POINTER, BITS_OF_A_BYTE, _INTEGER_KIND_RE = "*", 8, re.compile(r"(?:un)?signed (\d+)")
TEXT_PLACE, TEXT_SIZE, TEXT_STEP = f"{INSERTED_PREFIX}place", f"{INSERTED_PREFIX}size", f"{INSERTED_PREFIX}step"
_LENGTH_RE = re.compile(r"\[([^\]]*)\]")


class _Place(NamedTuple):
    is_address: bool = False
    may_be_the_end: bool = False


READ, ADDRESS = _Place(), _Place(is_address=True, may_be_the_end=True)


def _array_of(subscript: dict) -> tuple[dict | None, dict]:
    [first, second] = children(subscript)
    base, index = (second, first) if without_parentheses(second).get("castKind") == ARRAY_DECAY else (first, second)
    base = without_parentheses(base)
    return (without_parentheses(*children(base)) if base.get("castKind") == ARRAY_DECAY else None), index


def _last_members(root: dict) -> set[str]:
    members = ([part["id"] for part in children(node) if part["kind"] == FIELD_DECL] for node in nodes(root) if node["kind"] == RECORD_DECL)
    return {listed[-1] for listed in members if listed}


@dataclass(frozen=True)
class NamedArrays:
    code: EvaluatedCode
    data: bytes
    last_members: set[str]
    largest_object: int

    def on_one_line(self, node: dict) -> str:
        return " ".join(self.data[source_offset(node) : end_offset(node)].decode("utf-8").split())

    def is_a_link_of_a_sum(self, node: dict) -> bool:
        if node["kind"] == REFERENCE:
            return node["referencedDecl"]["kind"] in VARIABLES and spelled_type(node["type"]) in self.code.integers
        return node["kind"] in LINKS_OF_A_SUM or (node["kind"] == BINARY_OPERATOR and node["opcode"] in SUMS)

    def may_be_flexible(self, member: dict) -> bool:
        while member["kind"] == MEMBER:
            if member.get("referencedMemberDecl") not in self.last_members:
                return False
            if member.get("isArrow"):
                return True
            member = without_parentheses(children(member)[0])
        if member["kind"] == SUBSCRIPT:
            return _array_of(member)[0] is None
        return member["kind"] not in OBJECTS

    @classmethod
    def of(cls, code: EvaluatedCode, largest_object: int = 0) -> NamedArrays:
        return cls(code, code.text.encode("utf-8"), _last_members(code.root), largest_object)

    def ends_inside_its_object(self, array: dict) -> bool:
        lengths = _LENGTH_RE.findall(spelled_type(array.get("type")))
        if array["kind"] in OBJECTS or not lengths or not all(map(str.isdigit, lengths)):
            return False
        return int(lengths[0]) > 1 or array["kind"] != MEMBER or not self.may_be_flexible(array)

    @staticmethod
    def count(array: dict) -> str:
        return _LENGTH_RE.findall(spelled_type(array.get("type")))[0]

    def length(self, array: dict) -> int | None:
        may_be_longer = array["kind"] == MEMBER and self.may_be_flexible(array)
        found = _LENGTH_RE.search(spelled_type(array.get("type")))
        return None if may_be_longer or found is None or not found[1].isdigit() else int(found[1])

    def check(self, subscript: dict, place: _Place, is_constant: bool) -> Wrap | None:
        array, index = _array_of(subscript)
        kind = self.code.integers.get(spelled_type(index.get("type")))
        is_narrow = kind is not None and kind.bits < LONG_BITS
        if array is None or (array["kind"] in OBJECTS and not place.is_address and (is_narrow or is_constant)):
            return None
        length, value = self.length(array), self.code.value(index)
        if value is not None and 0 <= value < (UNSIGNED_INT.values.stop if length is None else length + place.may_be_the_end):
            return None
        if is_constant:
            if value is None and array["kind"] == REFERENCE:
                return None
            raise self.code.refusal(UNKNOWN if value is None else OUTSIDE, subscript)
        if length is None and is_narrow and not kind.signed:
            return None
        most = f"{self.largest_object} / {size_of_an_element(self.on_one_line(array))}" if length is None else length
        inside = f"({{value}}) >= 0 && ({{value}}) {'<=' if place.may_be_the_end else '<'} {most}"
        if all(map(self.is_a_link_of_a_sum, nodes(index))):
            return asserted_before(index, inside.format(value=self.on_one_line(index)), OUTSIDE_THE_ARRAY)
        type_name = LONG if kind is None or is_narrow else kind.name
        return checked_value(index, type_name, inside.format(value=CHECKED_VALUE), OUTSIDE_THE_ARRAY)


def array_index_checks(code: EvaluatedCode, object_bits: int | None = None) -> tuple[Wrap, ...]:
    largest_object = 1 << POINTER_BITS - 1 - (object_bits or DEFAULT_OBJECT_BITS)
    arrays = NamedArrays.of(code, largest_object)
    places: dict[int, _Place | None] = {}
    checks: list[Wrap] = []
    for node, is_constant in code.evaluated:
        place, parts = places.pop(id(node), None), children(node)
        if node["kind"] == PARENTHESES or node["kind"] in SELECTIONS or node.get("opcode") == EXTENSION:
            places |= {id(part): place for part in parts}
        elif node["kind"] == UNARY_OPERATOR and node.get("opcode") == ADDRESS_OF:
            places[id(parts[0])] = place or ADDRESS
        elif node["kind"] == UNARY_OPERATOR and node.get("opcode") == DEREFERENCE:
            places[id(parts[0])] = place or READ
        elif node["kind"] == MEMBER:
            places[id(parts[0])] = (place or READ)._replace(may_be_the_end=False)
        elif node.get("castKind") == ARRAY_DECAY:
            places[id(parts[0])] = place or ADDRESS
        elif node["kind"] == SUBSCRIPT:
            check = arrays.check(node, place or READ, is_constant)
            checks += [] if check is None else [check]
            decayed = (part for part in parts if without_parentheses(part).get("castKind") == ARRAY_DECAY)
            places |= {id(part): (place or READ)._replace(may_be_the_end=False) for part in decayed}
    return tuple(checks)


def _bytes_of_an_element(elements: ElementKinds, spelled: str) -> int | None:
    kinds = [_INTEGER_KIND_RE.fullmatch(kind) for kind in elements.of(spelled.removesuffix(POINTER))]
    return -(-int(kinds[0][1]) // BITS_OF_A_BYTE) if len(kinds) == 1 and kinds[0] is not None else None


def bytes_of_an_array(array: dict, elements: ElementKinds) -> int | None:
    spelled = spelled_type(array.get("type"))
    size, lengths = _bytes_of_an_element(elements, spelled), _LENGTH_RE.findall(spelled)
    return prod(map(int, lengths)) * size if size is not None and all(map(str.isdigit, lengths)) else None


def _kept(node: dict, name: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), f"({name} = (", "))")


@dataclass(frozen=True)
class TextArrays:
    arrays: NamedArrays
    elements: ElementKinds

    def bytes_of_an_element(self, spelled: str) -> int | None:
        return _bytes_of_an_element(self.elements, spelled)

    def length(self, array: dict) -> int | None:
        length, size = bytes_of_an_array(array, self.elements), self.bytes_of_an_element(spelled_type(array.get("type")))
        return length if length is not None and (length > size or self.arrays.length(array) is not None) else None

    def steps_in_bytes(self, stepping: dict, base: dict, step: tuple[str, dict]) -> tuple[dict | None, list[tuple[str, dict]]]:
        array, steps = self.array_and_steps(base)
        return array if self.bytes_of_an_element(spelled_type(stepping.get("type"))) == 1 else None, [*steps, step]

    def array_and_steps(self, pointer: dict) -> tuple[dict | None, list[tuple[str, dict]]]:
        while pointer["kind"] == PARENTHESES or (pointer["kind"] in CASTS and pointer.get("castKind") != ARRAY_DECAY):
            [pointer] = children(pointer)
        parts = children(pointer)
        if pointer.get("castKind") == ARRAY_DECAY:
            return without_parentheses(parts[0]), []
        place = without_parentheses(parts[0]) if pointer["kind"] == UNARY_OPERATOR and pointer["opcode"] == ADDRESS_OF else None
        if place is not None and "[" in spelled_type(place.get("type")):
            return place, []
        if place is not None and place["kind"] == SUBSCRIPT:
            [first, second] = children(place)
            is_first = without_parentheses(first).get("castKind") == ARRAY_DECAY
            return self.steps_in_bytes(pointer, *((first, ("+", second)) if is_first else (second, ("+", first))))
        if pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in SUMS:
            is_first = POINTER in spelled_type(parts[0].get("type"))
            base, step = parts if is_first else reversed(parts)
            return self.steps_in_bytes(pointer, base, (pointer["opcode"], step))
        return None, []

    def length_and_steps(self, pointer: dict) -> tuple[int | None, list[tuple[str, dict]]]:
        array, steps = self.array_and_steps(pointer)
        return None if array is None or array["kind"] in OBJECTS else self.length(array), steps

    def length_behind(self, pointer: dict) -> int | None:
        length, steps = self.length_and_steps(pointer)
        values = [(sign, self.arrays.code.value(step)) for sign, step in steps]
        if length is None or any(value is None for _, value in values):
            return None
        left = length - sum(value if sign == "+" else -value for sign, value in values)
        return left if 0 <= left <= length else None

    def lengths_of_strings(self, format_literal: dict, arguments: list[dict]) -> list[Wrap]:
        lengths = {at: length for at, argument in enumerate(arguments) if (length := self.length_behind(argument)) is not None}
        while format_literal["kind"] in (PARENTHESES, *CASTS):
            [format_literal] = children(format_literal)
        if not lengths or format_literal["kind"] != STRING_LITERAL:
            return []
        behind = f' "\\0" "{lengths_behind_the_format(lengths)}"'
        return [Wrap(source_offset(format_literal), end_offset(format_literal), "", behind)]

    def checks(self, call: dict, size: dict | None) -> list[Wrap]:
        length, steps = self.length_and_steps(children(call)[1])
        if length is None:
            return []
        names = [f"{TEXT_STEP}{at}" for at in range(len(steps))]
        place = "".join(f" {sign} {name}" for name, (sign, _) in zip(names, steps))
        left = f"{length} - {TEXT_PLACE}"
        fits = f"{TEXT_PLACE} >= 0 && {TEXT_PLACE} <= {length} && ({CHECKED_VALUE} < {left} || {TEXT_SIZE} <= (unsigned long)({left}))"
        declared = "".join(f"long {name}; " for name in names)
        opening = f"({{ {declared}unsigned long {TEXT_SIZE} = ~0ul; int {CHECKED_VALUE} = ("
        closing = f'); long {TEXT_PLACE} = 0{place}; __CPROVER_assert({fits}, "{TEXT_BEYOND_THE_ARRAY}"); {CHECKED_VALUE}; }})'
        kept = [_kept(step, name) for name, (_, step) in zip(names, steps)]
        return [Wrap(source_offset(call), end_offset(call), opening, closing), *kept, *([] if size is None else [_kept(size, TEXT_SIZE)])]


def text_checks(code: EvaluatedCode, elements: ElementKinds) -> tuple[Wrap, ...]:
    texts = TextArrays(NamedArrays.of(code), elements)
    found: list[Wrap] = []
    for call in code.executed:
        name = called_function(call) if call["kind"] == CALL else None
        if name in FORMAT_ARGUMENT:
            given = children(call)[1:]
            place = FORMAT_ARGUMENT[name]
            found += texts.checks(call, given[1] if place > 1 else None) if name in TEXT_WRITERS else []
            found += texts.lengths_of_strings(given[place], given[place + 1 :])
    return tuple(found)
