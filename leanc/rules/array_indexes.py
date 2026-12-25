from __future__ import annotations

import re
from dataclasses import dataclass
from math import prod
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, RECORD_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARAMETER_DECL, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, called_function,
)
from leanc.rules.clang_tree import (
    CASTS, EXTENSION, FIELD_DECL, IMPLICIT_CAST, MEMBER, PARENTHESES, SELECTIONS, UNSIGNED_INT, Wrap, children, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import (
    CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_ARRAY, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END, asserted_before, checked_value,
    size_of_an_element,
)
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_ENDS, TEXT_READERS, TEXT_WRITERS
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.printf_formats import (
    NO_LIMIT, STAR, conversions, lengths_behind_the_format, most_read, parsed_format, read_arguments,
)

__all__ = ["Arrays", "TextArrays", "array_index_checks", "bytes_of_an_array", "text_checks"]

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
TEXT_LENGTH, TEXT_PRECISION, UNKNOWN_LENGTH = f"{INSERTED_PREFIX}length", f"{INSERTED_PREFIX}precision", -1
SHORT_CONDITIONAL, LAST_OF_A_LIST = "BinaryConditionalOperator", ","
CONDITIONALS = frozenset({"ConditionalOperator", SHORT_CONDITIONAL, "ChooseExpr"})
GIVE_THEIR_LAST_PART = frozenset({PARENTHESES, "StmtExpr", FUNCTION_BODY_KIND})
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
class Arrays:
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
    def of(cls, code: EvaluatedCode, largest_object: int = 0) -> Arrays:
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
    arrays = Arrays.of(code, largest_object)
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


def _gives_its_last_part(node: dict) -> bool:
    return node["kind"] in GIVE_THEIR_LAST_PART or node.get("opcode") in (EXTENSION, LAST_OF_A_LIST)


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _kept(node: dict, name: str) -> Wrap:
    return _around(node, f"({name} = (", "))")


def _bytes_of_an_element(elements: ElementKinds, spelled: str) -> int | None:
    kinds = [_INTEGER_KIND_RE.fullmatch(kind) for kind in elements.of(spelled.removesuffix(POINTER))]
    return -(-int(kinds[0][1]) // BITS_OF_A_BYTE) if len(kinds) == 1 and kinds[0] is not None else None


def bytes_of_an_array(array: dict, elements: ElementKinds) -> int | None:
    spelled = spelled_type(array.get("type"))
    size, lengths = _bytes_of_an_element(elements, spelled), _LENGTH_RE.findall(spelled)
    return prod(map(int, lengths)) * size if size is not None and all(map(str.isdigit, lengths)) else None


class _NamedArrays(NamedTuple):
    lengths: list[tuple[dict, int | None]]
    steps: list[tuple[str, dict]]

    @property
    def is_known(self) -> bool:
        return any(length is not None for _, length in self.lengths)

    @property
    def length(self) -> str:
        return f"{self.lengths[0][1]}" if len(self.lengths) == 1 else TEXT_LENGTH

    @property
    def names_of_the_steps(self) -> list[str]:
        return [f"{TEXT_STEP}{at}" for at in range(len(self.steps))]

    @property
    def place(self) -> str:
        return "".join(["0", *(f" {sign} {name}" for name, (sign, _) in zip(self.names_of_the_steps, self.steps))])

    @property
    def declared(self) -> str:
        length = "" if self.length != TEXT_LENGTH else f"long {TEXT_LENGTH} = {UNKNOWN_LENGTH}; "
        return length + "".join(f"long {name} = 0; " for name in self.names_of_the_steps)

    @property
    def noted(self) -> list[Wrap]:
        known = [(node, length) for node, length in self.lengths if length is not None and self.length == TEXT_LENGTH]
        lengths = [_around(node, f"({TEXT_LENGTH} = {length}, ", ")") for node, length in known]
        return [*lengths, *(_kept(step, name) for name, (_, step) in zip(self.names_of_the_steps, self.steps))]


@dataclass(frozen=True)
class TextArrays:
    arrays: Arrays
    elements: ElementKinds

    def bytes_of_an_element(self, spelled: str) -> int | None:
        return _bytes_of_an_element(self.elements, spelled)

    def length(self, array: dict) -> int | None:
        length, size = bytes_of_an_array(array, self.elements), self.bytes_of_an_element(spelled_type(array.get("type")))
        if array["kind"] in OBJECTS or length is None:
            return None
        return length if length > size or self.arrays.length(array) is not None else None

    def behind_a_step(self, stepping: dict, operands: list[dict], sign: str) -> _NamedArrays:
        base, step = operands if POINTER in spelled_type(operands[0].get("type")) else reversed(operands)
        named = self.named_by(base)
        if not named.is_known or self.bytes_of_an_element(spelled_type(stepping.get("type"))) != 1:
            return _NamedArrays([(stepping, None)], [])
        return _NamedArrays(named.lengths, [*named.steps, (sign, step)])

    def named_by(self, pointer: dict) -> _NamedArrays:
        while (pointer["kind"] in CASTS and pointer.get("castKind") != ARRAY_DECAY) or _gives_its_last_part(pointer):
            pointer = children(pointer)[-1]
        parts = children(pointer)
        if pointer["kind"] in CONDITIONALS:
            arms = map(self.named_by, (parts[0 if pointer["kind"] == SHORT_CONDITIONAL else 1], parts[-1]))
            return _NamedArrays(*(first + second for first, second in zip(*arms)))
        if pointer.get("castKind") == ARRAY_DECAY:
            return _NamedArrays([(pointer, self.length(without_parentheses(parts[0])))], [])
        place = without_parentheses(parts[0]) if pointer["kind"] == UNARY_OPERATOR and pointer["opcode"] == ADDRESS_OF else None
        if place is not None and "[" in spelled_type(place.get("type")):
            return _NamedArrays([(pointer, self.length(place))], [])
        if place is not None and place.get("opcode") == DEREFERENCE:
            return self.named_by(*children(place))
        if place is not None and place["kind"] == SUBSCRIPT:
            return self.behind_a_step(pointer, children(place), "+")
        if pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in SUMS:
            return self.behind_a_step(pointer, parts, pointer["opcode"])
        return _NamedArrays([(pointer, None)], [])

    def places_known_in(self, pointer: dict) -> int:
        return sum(length is not None for _, length in self.named_by(pointer).lengths)

    def constant_length_behind(self, pointer: dict) -> int | None:
        [(_, length), *others], steps = self.named_by(pointer)
        values = [(sign, self.arrays.code.value(step)) for sign, step in steps]
        if others or length is None or any(value is None for _, value in values):
            return None
        left = length - sum(value if sign == "+" else -value for sign, value in values)
        return left if 0 <= left <= length else None

    def ends_inside(self, text: dict, most: str = NO_LIMIT) -> list[Wrap]:
        named = self.named_by(text)
        if not named.is_known:
            return []
        declared = f"{named.declared}_Bool {TEXT_ENDS}(const char *, long, long, unsigned long); "
        ends = f"{TEXT_ENDS}({CHECKED_VALUE}, {named.place}, {named.length}, {most})"
        closing = f'); __CPROVER_assert({ends}, "{TEXT_WITHOUT_AN_END}"); {CHECKED_VALUE}; }})'
        return [_around(text, f"({{ {declared}const char *{CHECKED_VALUE} = (", closing), *named.noted]

    def ends_of_strings(self, call: dict, format_literal: dict, arguments: list[dict]) -> list[Wrap]:
        while format_literal["kind"] in (PARENTHESES, *CASTS):
            [format_literal] = children(format_literal)
        if format_literal["kind"] != STRING_LITERAL:
            return []
        reads = [read for conversion in conversions(parsed_format(format_literal["value"][1:-1]) or ()) for read in read_arguments(conversion)]
        lengths, checks = {}, []
        for at, (argument, read) in enumerate(zip(arguments, reads)):
            if not read.is_string:
                continue
            length = self.constant_length_behind(argument)
            if length is not None:
                lengths[at] = length
            elif read.conversion.precision != STAR:
                checks += self.ends_inside(argument, most_read(read.conversion.precision))
            elif found := self.ends_inside(argument, most_read(f"{TEXT_PRECISION}{at}")):
                checks += [_around(call, f"({{ int {TEXT_PRECISION}{at}; ", "; })"), _kept(arguments[at - 1], f"{TEXT_PRECISION}{at}"), *found]
        if lengths:
            checks.append(_around(format_literal, "", f' "\\0" "{lengths_behind_the_format(lengths)}"'))
        return checks

    def fits(self, call: dict, size: dict | None) -> list[Wrap]:
        named = self.named_by(children(call)[1])
        if not named.is_known:
            return []
        length, left = named.length, f"{named.length} - {TEXT_PLACE}"
        fits = f"{TEXT_PLACE} >= 0 && {TEXT_PLACE} <= {length} && ({CHECKED_VALUE} < {left} || {TEXT_SIZE} <= (unsigned long)({left}))"
        fits = f"{length} < 0 || ({fits})" if length == TEXT_LENGTH else fits
        opening = f"({{ {named.declared}unsigned long {TEXT_SIZE} = ~0ul; int {CHECKED_VALUE} = ("
        closing = f'); long {TEXT_PLACE} = {named.place}; __CPROVER_assert({fits}, "{TEXT_BEYOND_THE_ARRAY}"); {CHECKED_VALUE}; }})'
        return [_around(call, opening, closing), *named.noted, *([] if size is None else [_kept(size, TEXT_SIZE)])]


def text_checks(code: EvaluatedCode, elements: ElementKinds) -> tuple[Wrap, ...]:
    texts = TextArrays(Arrays.of(code), elements)
    found: list[Wrap] = []
    for call in code.executed:
        name, given = (called_function(call), children(call)[1:]) if call["kind"] == CALL else (None, [])
        if name in TEXT_READERS:
            found += texts.ends_inside(given[0])
        if name in FORMAT_ARGUMENT:
            place = FORMAT_ARGUMENT[name]
            found += texts.fits(call, given[1] if place > 1 else None) if name in TEXT_WRITERS else []
            found += texts.ends_of_strings(call, given[place], given[place + 1 :])
    return tuple(found)
