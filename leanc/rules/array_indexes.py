from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from itertools import chain
from math import prod
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, RECORD_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, PARAMETER_DECL, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, called_function,
)
from leanc.rules.clang_tree import (
    BOOL, CASTS, CODE_IN_A_TYPE, EXTENSION, FIELD_DECL, IMPLICIT_CAST, INT_BITS, MEMBER, PARENTHESES, SELECTIONS, UNSIGNED_INT, Wrap, children, end_offset,
    nodes, shown_code, source_offset, spelled_type, without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import (
    BYTE, CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_ARRAY, TEXT_BEYOND_THE_ARRAY, TEXT_WITHOUT_AN_END, asserted_before, checked_value,
    size_in_bytes, size_of_an_element,
)
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_ENDS, TEXT_READERS, TEXT_WRITERS
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, Kept, around_a_call
from leanc.rules.pointer_checks import VECTOR_LENGTH
from leanc.rules.printf_formats import (
    NO_LIMIT, OMITTED, STAR, conversions, lengths_behind_the_format, most_read, parsed_format, read_arguments,
)

__all__ = ["Arrays", "TextArrays", "TextChecks", "array_index_checks", "text_checks"]

STRING_LITERAL = "StringLiteral"
OBJECTS = frozenset({REFERENCE, STRING_LITERAL, COMPOUND_LITERAL, "PredefinedExpr"})
SUMS, VARIABLES = frozenset({"+", "-"}), frozenset({VAR_DECL, PARAMETER_DECL})
LINKS_OF_A_SUM = frozenset({IMPLICIT_CAST, PARENTHESES, "IntegerLiteral"})
LONG, UNION = "long", "union"
LONG_BITS = 64
POINTER_BITS, DEFAULT_OBJECT_BITS = 64, 8
OUTSIDE = "`{code}` is a constant address outside the array, which is undefined"
UNKNOWN = "Lean C cannot tell whether the constant address `{code}` lies inside the array; write its index as a number"
TWO_TYPES_OF_ONE_NAME = "Lean C cannot tell the size of what `{code}` points to: several typedefs have the name of its type; rename one"
UNKNOWN_ELEMENTS = "Lean C cannot tell the size of what `{code}` points to, which the call takes for a text; cast the array to char *"
POINTER, ARRAY, BITS_OF_A_BYTE = "*", "[", 8
POINTER_TO_AN_ARRAY, MAY_BE_THE_START_OF_MORE = "(*)", ([""], ["0"], ["1"])
UNKNOWN_LENGTH, ANY_SIZE, ANYTHING, NOT_A_LITERAL = "-1", "~0ul", "void", ("({ ", "; })")
CHECKED_CALLS = TEXT_READERS | FORMAT_ARGUMENT.keys()
DECLARED_TEXT_ENDS = f"_Bool {TEXT_ENDS}(const char *, long, long, unsigned long); "
SHORT_CONDITIONAL, LAST_OF_A_LIST, ASSIGNMENT = "BinaryConditionalOperator", ",", "="
CONDITIONALS = frozenset({"ConditionalOperator", SHORT_CONDITIONAL, "ChooseExpr"})
GIVE_THEIR_LAST_PART = frozenset({PARENTHESES, "StmtExpr", FUNCTION_BODY_KIND, "LabelStmt", "AttributedStmt"})
MOST_OF_AN_OPEN_ARRAY = 1
_LENGTH_RE = re.compile(r"\[([^\]]*)\]")
_LANES_RE = re.compile(r"vector_(?:size__|type)\((\d+)")


class _Place(NamedTuple):
    is_address: bool = False
    may_be_the_end: bool = False


READ, ADDRESS, IN_USE = _Place(), _Place(is_address=True, may_be_the_end=True), _Place(is_address=True)


def _is_a_vector(node: dict) -> bool:
    spelled = spelled_type(node.get("type"))
    return _LANES_RE.search(spelled) is not None and POINTER not in spelled.replace(VECTOR_LENGTH, "") and ARRAY not in spelled


def _array_of(subscript: dict, *, is_a_row: bool = False) -> tuple[dict | None, dict]:
    [first, second] = children(subscript)
    base, index = (first, second) if POINTER in spelled_type(first.get("type")) or _is_a_vector(first) else (second, first)
    base = without_parentheses(base)
    if _is_a_vector(base):
        return base, index
    if base.get("castKind") == ARRAY_DECAY:
        return without_parentheses(*children(base)), index
    is_one_array = is_a_row and base.get("opcode") == ADDRESS_OF and without_parentheses(*children(base))["kind"] == MEMBER
    return (base if is_one_array else None), index


def _members(root: dict) -> Iterator[tuple[bool, list[str]]]:
    records = (node for node in nodes(root) if node["kind"] == RECORD_DECL)
    listed = ((node.get("tagUsed") == UNION, [part["id"] for part in children(node) if part["kind"] == FIELD_DECL]) for node in records)
    return (record for record in listed if record[1])


@dataclass(frozen=True)
class Arrays:
    code: EvaluatedCode
    data: bytes
    last_members: set[str]
    largest_object: int

    @cached_property
    def first_members(self) -> set[str]:
        return {member for is_a_union, listed in _members(self.code.root) for member in (listed if is_a_union else listed[:1])}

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
        return cls(code, code.text.encode("utf-8"), {listed[-1] for _, listed in _members(code.root)}, largest_object)

    def ends_inside_its_object(self, array: dict) -> bool:
        lengths = _LENGTH_RE.findall(spelled_type(array.get("type")))
        if array["kind"] in OBJECTS or not lengths or not all(map(str.isdigit, lengths)):
            return False
        return not self.may_be_longer(array, int(lengths[0]))

    def may_be_longer(self, array: dict, length: int) -> bool:
        return length <= MOST_OF_AN_OPEN_ARRAY and array["kind"] == MEMBER and self.may_be_flexible(array)

    @staticmethod
    def count(array: dict) -> str:
        return _LENGTH_RE.findall(spelled_type(array.get("type")))[0]

    def length(self, array: dict) -> int | None:
        if array.get("opcode") == ADDRESS_OF:
            return 1
        found = (_LANES_RE if _is_a_vector(array) else _LENGTH_RE).search(spelled_type(array.get("type")))
        length = int(found[1]) if found is not None and found[1].isdigit() else None
        return None if length is None or (found.re is _LENGTH_RE and self.may_be_longer(array, length)) else length

    def check(self, subscript: dict, place: _Place, is_constant: bool) -> Wrap | None:
        array, index = _array_of(subscript, is_a_row=place is IN_USE)
        kind = self.code.integers.get(spelled_type(index.get("type")))
        is_narrow = kind is not None and kind.bits < LONG_BITS
        if array is None or (array["kind"] in OBJECTS and not (_is_a_vector(array) or place.is_address) and (is_narrow or is_constant)):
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


def array_index_checks(code: EvaluatedCode, rows_in_use: Collection[str], object_bits: int | None = None) -> tuple[Wrap, ...]:
    largest_object = 1 << POINTER_BITS - 1 - (object_bits or DEFAULT_OBJECT_BITS)
    arrays = Arrays.of(code, largest_object)
    places: dict[int, _Place | None] = {}
    checks: list[Wrap] = []
    for node, is_constant in code.evaluated:
        place, parts = places.pop(id(node), None), children(node)
        place = IN_USE if node.get("id") in rows_in_use else place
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
        elif node["kind"] == SUBSCRIPT or (place is IN_USE and node["kind"] == BINARY_OPERATOR and node["opcode"] == "+"):
            check = arrays.check(node, place or READ, is_constant)
            checks += [] if check is None else [check]
            decayed = (part for part in parts if without_parentheses(part).get("castKind") == ARRAY_DECAY)
            places |= {id(part): (place or READ)._replace(may_be_the_end=False) for part in decayed}
    return tuple(checks)


def _gives_its_last_part(node: dict) -> bool:
    return node["kind"] in GIVE_THEIR_LAST_PART or node.get("opcode") in (EXTENSION, LAST_OF_A_LIST, ASSIGNMENT)


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _element(written_out: str) -> str:
    element = written_out.partition(ARRAY)[0].strip()
    return BYTE if element == ANYTHING else element


def _is_written_with_typeof(node: dict) -> bool:
    return CODE_IN_A_TYPE in spelled_type(node.get("type"))


class TextChecks(NamedTuple):
    checks: tuple[Wrap, ...] = ()
    declarations: tuple[Wrap, ...] = ()
    rows_in_use: tuple[str, ...] = ()


class _NamedArrays(NamedTuple):
    lengths: list[tuple[dict, int | str | None]]
    steps: list[tuple[str, int | str, dict]]

    @property
    def is_known(self) -> bool:
        return any(length is not None for _, length in self.lengths)


@dataclass
class _CheckedCall:
    call: dict
    blocks: list[dict]
    variables: list[Kept] = field(default_factory=list)
    asserted: list[tuple[str, str]] = field(default_factory=list)
    wraps: list[Wrap] = field(default_factory=list)
    rows_in_use: list[str] = field(default_factory=list)

    @property
    def number(self) -> int:
        return source_offset(self.call) - source_offset(self.blocks[0])

    @property
    def result(self) -> str:
        return f"{INSERTED_PREFIX}result{self.number}"

    def declare(self, type_name: str, what: str, value: str = "0") -> str:
        name = f"{INSERTED_PREFIX}{what}{self.number}_{len(self.variables)}"
        self.variables.append(Kept(type_name, name, value))
        return name

    def keep(self, node: dict, type_name: str, what: str) -> str:
        name = self.declare(type_name, what)
        self.wraps.append(_around(node, f"({name} = (", "))"))
        return name

    def noted(self, sizes: list[tuple[dict, int | str | None]], what: str) -> str:
        if len(sizes) == 1 and isinstance(sizes[0][1], int):
            return f"{sizes[0][1]}"
        name = self.declare("long", what, UNKNOWN_LENGTH)
        self.wraps += [_around(node, f"({name} = {size}, ", ")") for node, size in sizes if size is not None]
        return name

    def place_and_length(self, named: _NamedArrays) -> tuple[str, str]:
        times = [sign if size == 1 else f"{sign} {self.noted([(step, size)], 'element')} *" for sign, size, step in named.steps]
        steps = [f" {factor} {self.keep(step, 'long', 'step')}" for factor, (_, _, step) in zip(times, named.steps)]
        return "".join(["(0", *steps, ")"]), self.noted(named.lengths, "length")

    def check(self, condition: str, failure: str) -> None:
        self.asserted.append((condition, failure))

    def inserted(self) -> TextChecks:
        if not self.asserted:
            return TextChecks(tuple(self.wraps), (), tuple(self.rows_in_use))
        result = spelled_type(self.call["type"]), self.result
        prototypes = DECLARED_TEXT_ENDS if any(TEXT_ENDS in condition for condition, _ in self.asserted) else ""
        around, declarations = around_a_call(self.call, self.blocks[-1], self.variables, result, self.asserted, prototypes)
        return TextChecks((around, *self.wraps), declarations, tuple(self.rows_in_use))


@dataclass(frozen=True)
class TextArrays:
    arrays: Arrays
    elements: ElementKinds

    def known_bytes_of(self, written_out: str) -> int | None:
        kind, lengths = self.elements.integers.get(_element(written_out)), _LENGTH_RE.findall(written_out)
        return None if kind is None or not all(map(str.isdigit, lengths)) else prod(map(int, lengths)) * -(-kind.bits // BITS_OF_A_BYTE)

    def bytes_of(self, written_out: str, place: str) -> int | str:
        size = self.known_bytes_of(written_out)
        return size_in_bytes(place) if size is None else size

    def bytes_of_an_array(self, array: dict) -> int | None:
        return self.known_bytes_of(self.elements.written_out(spelled_type(array.get("type"))))

    def bytes_behind(self, pointer: dict) -> int | str:
        pointed_to = self.type_of_a_text(pointer)
        is_known = _element(pointed_to) in self.elements.integers or self.elements.is_a_record(_element(pointed_to))
        if not is_known or _is_written_with_typeof(pointer):
            raise self.arrays.code.refusal(UNKNOWN_ELEMENTS, pointer)
        return self.bytes_of(pointed_to, f"*({self.arrays.on_one_line(pointer)})")

    def length(self, array: dict) -> int | str | None:
        if array["kind"] in OBJECTS:
            return None
        spelled = spelled_type(array.get("type"))
        spelled = spelled if _is_written_with_typeof(array) else self.elements.written_out(spelled)
        may_be_longer = _LENGTH_RE.findall(spelled)[:1] in MAY_BE_THE_START_OF_MORE and self.arrays.length(array) is None
        return None if may_be_longer else self.bytes_of(spelled, self.arrays.on_one_line(array))

    def pointed_to(self, pointer: dict) -> str:
        return self.elements.written_out(spelled_type(pointer.get("type")).replace(POINTER_TO_AN_ARRAY, "", 1).removesuffix(POINTER).strip())

    def type_of_a_text(self, pointer: dict) -> str:
        pointed_to = self.pointed_to(pointer)
        if len(self.elements.typedefs.get(_element(pointed_to), ())) > 1 and not _is_written_with_typeof(pointer):
            raise self.arrays.code.refusal(TWO_TYPES_OF_ONE_NAME, pointer)
        return pointed_to

    def behind_a_step(self, stepping: dict, operands: list[dict], sign: str) -> _NamedArrays:
        base, step = operands if POINTER in spelled_type(operands[0].get("type")) else reversed(operands)
        named = self.named_by(base)
        if ARRAY in self.type_of_a_text(stepping):
            return _NamedArrays([(stepping, self.bytes_behind(stepping))], [])
        return _NamedArrays(named.lengths, [*named.steps, (sign, self.bytes_behind(stepping), step)]) if named.is_known else named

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
        if place is not None and (place["kind"] == MEMBER or ARRAY in spelled_type(place.get("type"))):
            return _NamedArrays([(pointer, self.length(place))], [])
        if place is not None and place.get("opcode") == DEREFERENCE:
            return self.named_by(*children(place))
        if place is not None and place["kind"] == SUBSCRIPT:
            return self.behind_a_step(pointer, children(place), "+")
        if pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in SUMS:
            return self.behind_a_step(pointer, parts, pointer["opcode"])
        return _NamedArrays([(pointer, None)], [])

    def constant_length_behind(self, pointer: dict) -> int | None:
        [(_, length), *others], steps = self.named_by(pointer)
        values = [(sign, size, self.arrays.code.value(step)) for sign, size, step in steps]
        if others or not isinstance(length, int) or any(value is None or isinstance(size, str) for _, size, value in values):
            return None
        left = length - sum(size * value if sign == "+" else -size * value for sign, size, value in values)
        return left if 0 <= left <= length else None

    def named_in(self, checked: _CheckedCall, text: dict, *, is_used: bool) -> _NamedArrays:
        named = self.named_by(text)
        checked.rows_in_use += [array["id"] for array, length in named.lengths if length is not None and is_used]
        return named

    def described(self, failure: str, text: dict) -> str:
        code = shown_code(self.arrays.code.text, text).replace("\\", r"\\").replace('"', r'\"')
        return f"{failure} `{code}` names"

    def ends_inside(self, checked: _CheckedCall, text: dict, most: str = NO_LIMIT, *, is_used: bool = True) -> None:
        named = self.named_in(checked, text, is_used=is_used)
        if named.is_known:
            kept = checked.keep(text, "const char *", "text")
            checked.check(f"{TEXT_ENDS}({', '.join((kept, *checked.place_and_length(named), most))})", self.described(TEXT_WITHOUT_AN_END, text))

    def is_a_text(self, argument: dict) -> bool:
        return self.bytes_behind(argument) == 1 and self.type_of_a_text(argument) != BOOL.name

    def is_an_int(self, argument: dict) -> bool:
        kind = self.arrays.code.integers.get(spelled_type(argument.get("type")))
        return kind is not None and kind.bits == INT_BITS

    def strings_end_inside(self, checked: _CheckedCall, format_literal: dict, arguments: list[dict]) -> None:
        given = format_literal
        while format_literal["kind"] in CASTS or _gives_its_last_part(format_literal):
            format_literal = children(format_literal)[-1]
        if format_literal["kind"] != STRING_LITERAL:
            checked.wraps += [_around(given, *NOT_A_LITERAL)] if any(self.named_by(argument).is_known for argument in arguments) else []
            return
        reads = [read for conversion in conversions(parsed_format(format_literal["value"][1:-1]) or ()) for read in read_arguments(conversion)]
        lengths = {}
        for at, (argument, read) in enumerate(zip(arguments, reads)):
            precision = read.conversion.precision
            is_used = precision is OMITTED or (precision != STAR and int(precision or 0) > 0)
            if not read.is_string or not self.named_in(checked, argument, is_used=is_used).is_known:
                continue
            length = self.constant_length_behind(argument)
            if length is not None:
                lengths[at] = length
            elif self.is_a_text(argument) and (precision != STAR or self.is_an_int(arguments[at - 1])):
                kept = checked.keep(arguments[at - 1], "int", "precision") if precision == STAR else precision
                self.ends_inside(checked, argument, most_read(kept), is_used=is_used)
        if lengths:
            checked.wraps.append(_around(format_literal, "", f' "\\0" "{lengths_behind_the_format(lengths)}"'))

    def fits(self, checked: _CheckedCall, target: dict, size: dict | None) -> None:
        named = self.named_in(checked, target, is_used=size is None or (self.arrays.code.value(size) or 0) > 0)
        if not named.is_known:
            return
        place, length = checked.place_and_length(named)
        given = ANY_SIZE if size is None else checked.keep(size, "unsigned long", "size")
        is_short = f"{checked.result} < {length} - {place} || {given} <= (unsigned long)({length} - {place})"
        checked.check(f"{length} < 0 || ({place} >= 0 && {place} <= {length} && ({is_short}))", self.described(TEXT_BEYOND_THE_ARRAY, target))


def text_checks(code: EvaluatedCode, elements: ElementKinds) -> TextChecks:
    texts = TextArrays(Arrays.of(code), elements)
    found, blocks = [TextChecks()], []
    for node in code.executed:
        name, given = (called_function(node), children(node)[1:]) if node["kind"] == CALL else (None, [])
        if node["kind"] == FUNCTION_BODY_KIND:
            blocks.append(node)
        if name not in CHECKED_CALLS or len(given) <= FORMAT_ARGUMENT.get(name, 0):
            continue
        blocks = [block for block in blocks if end_offset(block) > source_offset(node)]
        checked = _CheckedCall(node, blocks)
        if name in TEXT_READERS:
            texts.ends_inside(checked, given[0])
        if name in TEXT_WRITERS:
            texts.fits(checked, given[0], given[1] if FORMAT_ARGUMENT[name] > 1 else None)
        if name in FORMAT_ARGUMENT:
            texts.strings_end_inside(checked, given[FORMAT_ARGUMENT[name]], given[FORMAT_ARGUMENT[name] + 1 :])
        found.append(checked.inserted())
    return TextChecks(*map(tuple, map(chain.from_iterable, zip(*found))))
