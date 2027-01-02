from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.array_check_functions import (
    ARRAY_BEHIND, ARRAY_CHECK_FUNCTIONS, ARRAY_GIVEN, ARRAY_TAKEN, BYTES_BETWEEN, BYTES_FIT, CHOSEN_BYTES_FIT, COMPARED_BYTES, ELEMENT_FITS,
    CHOSEN_FITS, IS_LOST, LENIENT, PLACE_TYPE, POINTER_TAKEN, PRINTED_FITS, ROW_AT, ROWS_FIT, SEARCH_FITS, SIZE_TYPE, START_AND_SIZE, STRICT,
    TAKEN_PLACE, TAKEN_SIZE, TAKEN_START, TEXT_FITS, CHOSEN_TEXT_FITS, prototypes,
)
from leanc.rules.array_flows import (
    ADDED_TO, ARRAY as FROM_AN_ARRAY, BESIDE_A_LITERAL, CHECKED_CALL, CHECKED_PLACE, NOT_A_STRUCT, OF_ANY_KIND, Origins, flow, is_from_memory, lengths_of_arrays,
    longest_array, number_of, slot,
)
from leanc.rules.array_indexes import Arrays, TextArrays
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, LIBC_NAMES, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, UNEVALUATED, called_function, nodes, type_text, without_parentheses,
)
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, children, end_offset, source_offset
from leanc.rules.constant_values import EvaluatedCode, Number
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY, copied
from leanc.rules.known_forms import ATOMIC_ACCESS, ATOMIC_ACCESSES, OVERFLOW_CHECKS
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_READERS
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.open_arrays import open_arrays_in_front_of_more
from leanc.rules.pointer_places import MemoryPlaces, is_a_place_in_memory
from leanc.rules.object_lifetimes import COMPOUND_LITERAL, Kept, around_a_call, declared_in
from leanc.rules.pointer_checks import code_of_assumptions
from leanc.rules.pointed_elements import Element, can_be_read_again, pointed_elements
from leanc.rules.pointer_sources import (
    BLOCK, NULL_POINTER, POINTER, STATEMENT_EXPRESSION, PointerVariables, Source, is_a_pointer, sources, table_of,
)
from leanc.rules.printf_formats import STAR, conversions, parsed_format, read_arguments
from leanc.rules.stored_arrays import (
    APPENDING, StoredArrays, flows_of_a_copy, function_pointer_flows, refuse_an_array_in_the_place_of_another, refuse_structs_as_texts,
    stored_before_the_start,
)

__all__ = [
    "ARRAY_CHECK_FUNCTIONS", "ARRAY_GIVEN", "BYTES_BETWEEN", "COMPARED_BYTES", "ELEMENT_FITS", "NamedArrayChecks", "access_of", "has_array_checks", "library_access_checks",
    "variables_set_inside",
]

STRING_LITERAL, LOCKED_ACCESS_PREFIX = "StringLiteral", "__sync_"
NO_LIMIT, SIZEOF, LESS = "~0ul", "sizeof", "-"
UNNAMED, POINTER_TO_MORE, POINTER_TO_A_FUNCTION = "(", "(*", "(*)("
RETURN, THE_CALL = "ReturnStmt", "@"
ARRAY, SIZE, TABLE, ROWS, PLACE, BYTES, RETURNED, LAST = "array", "size", "table", "rows", "place", "bytes", "returned", "last"
PARTS = ((ARRAY, SIZE), (TABLE, ROWS))
OF_THE_ARRAY, OF_THE_TABLE = PARTS[:1], PARTS[1:]

_KEPT = rf"({INSERTED_PREFIX}(?:{'|'.join(part for pair in PARTS for part in pair)})\d+)"
_SET_RE, _DECLARED_RE = re.compile(rf"\b{_KEPT} = "), re.compile(rf"(?:{re.escape(PLACE_TYPE)}|{SIZE_TYPE} ){_KEPT}(?:;| = )")


class Extent(Enum):
    BYTES = "as many bytes as the size argument says"
    STRING = "a string to its end, or as many bytes as the size argument says"
    COPIED = "the string that the other argument points to, to its end"
    PRINTED = "the text that the call prints and its end, or as many bytes as the size argument says"
    RESULT = "one byte more than the result"
    FOUND = "a string to the byte that the result points to, or to its end"
    COMPARED = "as many bytes as the model of the function compares"
    ELEMENT = "one object of the type that the argument points to"


ENDS_WITH_THE_OTHER_STRING = frozenset({Extent.COMPARED, Extent.COPIED})
COPIES_A_TEXT, FILLS_A_TEXT = "strcpy", "strncpy"


class Use(NamedTuple):
    extent: Extent
    size: int | None = None
    most: int | None = None


Access = dict[int, Use]
ONE_ELEMENT: Access = {0: Use(Extent.ELEMENT)}
ACCESSES: dict[str, Access] = {
    **dict.fromkeys(("memcpy", "memmove", "memcmp"), {0: Use(Extent.BYTES, 2), 1: Use(Extent.BYTES, 2)}),
    **dict.fromkeys(("memset", "__builtin_memset"), {0: Use(Extent.BYTES, 2)}),
    "bzero": {0: Use(Extent.BYTES, 1)},
    "strcpy": {0: Use(Extent.COPIED), 1: Use(Extent.STRING)},
    "strcat": {0: Use(Extent.STRING), 1: Use(Extent.STRING)},
    "strncpy": {0: Use(Extent.BYTES, 2), 1: Use(Extent.STRING, 2)},
    "strncat": {0: Use(Extent.STRING), 1: Use(Extent.STRING, 2)},
    "strlen": {0: Use(Extent.RESULT)},
    "strchr": {0: Use(Extent.FOUND)},
    **dict.fromkeys(("strrchr", "puts", "fputs"), {0: Use(Extent.STRING)}),
    **dict.fromkeys(("strcmp", "strcasecmp"), {0: Use(Extent.COMPARED), 1: Use(Extent.COMPARED)}),
    **dict.fromkeys(("strncmp", "strncasecmp"), {0: Use(Extent.COMPARED, 2), 1: Use(Extent.COMPARED, 2)}),
    **dict.fromkeys(("time", "__atomic_clear", "__atomic_test_and_set"), ONE_ELEMENT),
    **dict.fromkeys(STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS, {0: Use(Extent.STRING), 1: Use(Extent.ELEMENT)}),
    **dict.fromkeys(("atoi", "atol", "atoll"), {0: Use(Extent.STRING)}),
    **dict.fromkeys(OVERFLOW_CHECKS, {2: Use(Extent.ELEMENT)}),
    **dict.fromkeys(("__atomic_load", "__atomic_store", "__atomic_compare_exchange_n"), dict.fromkeys((0, 1), Use(Extent.ELEMENT))),
    **dict.fromkeys(("__atomic_exchange", "__atomic_compare_exchange"), dict.fromkeys((0, 1, 2), Use(Extent.ELEMENT))),
}
WRITTEN_TEXTS: dict[str, Access] = {"sprintf": {0: Use(Extent.PRINTED)}, "snprintf": {0: Use(Extent.PRINTED, 1)}}


class _End(NamedTuple):
    number: int
    parts: tuple[tuple[str, str], ...] = PARTS

    @property
    def variables(self) -> list[Kept]:
        return [Kept(kind, _name(part, self.number)) for pair in self.parts for kind, part in zip(START_AND_SIZE, pair)]


class _Cast(NamedTuple):
    node: dict
    steps_back_from: dict[int, bool]


@dataclass(frozen=True)
class NamedArrayChecks:
    calls: tuple[Wrap, ...] = ()
    rows_in_use: frozenset[str] = frozenset()
    arrays: tuple[Wrap, ...] = ()
    elements: tuple[Wrap, ...] = ()
    variables: tuple[Wrap, ...] = ()
    flows: frozenset[str] = frozenset()


def _name(part: str, number: int) -> str:
    return f"{INSERTED_PREFIX}{part}{number}"


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _kept_precision(size: str) -> tuple[str, str]:
    return f"({{ int {CHECKED_VALUE} = (", f"); {size} = {CHECKED_VALUE} < 0 ? {NO_LIMIT} : ({SIZE_TYPE}){CHECKED_VALUE}; {CHECKED_VALUE}; }})"


def _literal(node: dict) -> dict | None:
    while node["kind"] in (PARENTHESES, *CASTS):
        [node] = children(node)
    return node if node["kind"] == STRING_LITERAL else None


def _printed_strings(literal: dict, first: int) -> Access:
    read = [argument for conversion in conversions(parsed_format(literal["value"]) or ()) for argument in read_arguments(conversion)]
    strings: Access = {}
    for at, argument in enumerate(read, start=first):
        if argument.is_string:
            precision = argument.conversion.precision
            is_constant = precision is not None and precision != STAR
            strings[at] = Use(Extent.STRING, at - 1 if precision == STAR else None, int(precision or 0) if is_constant else None)
    return strings


def access_of(name: str) -> Access:
    return ACCESSES.get(name, ONE_ELEMENT if name in ATOMIC_ACCESSES or name.startswith(LOCKED_ACCESS_PREFIX) else {})


def _accesses(node: dict, is_assumed: bool) -> tuple[Access, list[dict]]:
    if is_assumed and not (node["kind"] == CALL and called_function(node) in APPENDING):
        return {}, children(node)[1:]
    if node["kind"] == ATOMIC_ACCESS:
        return access_of(node["name"]) or ONE_ELEMENT, sorted(children(node), key=source_offset)
    name, arguments = called_function(node) or "" if node["kind"] == CALL else "", children(node)[1:]
    access = access_of(name)
    if FORMAT_ARGUMENT.get(name, len(arguments)) < len(arguments):
        literal = _literal(arguments[FORMAT_ARGUMENT[name]])
        access = WRITTEN_TEXTS.get(name, {}) | ({} if literal is None else _printed_strings(literal, FORMAT_ARGUMENT[name] + 1))
    needed = [at for given, use in access.items() for at in (given, use.size) if at is not None]
    return access if max(needed, default=0) < len(arguments) else {}, arguments


@dataclass
class _Function:
    code: EvaluatedCode
    texts: TextArrays
    pointers: PointerVariables
    blocks: list[dict]
    origins: Origins
    followed: Collection[str]
    rows_in_use: set[str]
    places: MemoryPlaces
    numbers: dict[str, int] = field(default_factory=dict)
    ends: dict[str, tuple[Source, list[_End]]] = field(default_factory=dict)
    casts: dict[str, _Cast] = field(default_factory=dict)
    called: set[str] = field(default_factory=set)
    calls: list[Wrap] = field(default_factory=list)
    elements: list[Wrap] = field(default_factory=list)
    declarations: list[Wrap] = field(default_factory=list)
    count: int = 0

    def next_number(self) -> int:
        self.count += 1
        return self.count

    @cached_property
    def stored(self) -> StoredArrays:
        return StoredArrays(self)

    def new_end(self) -> _End:
        return _End(self.next_number())

    def is_taken(self, place: str) -> bool:
        return place in self.followed or is_from_memory(place, self.followed)

    def may_be_lost(self, source: Source) -> bool:
        return any(is_from_memory(place, self.followed) for place in self.origins.behind(source, self.origins.variables).places)

    def is_followed(self, source: Source) -> bool:
        return self.is_known(source) or self.may_be_lost(source)

    @cached_property
    def variables_that_hold_an_array(self) -> set[str]:
        holding = {FROM_AN_ARRAY, *(place for place in self.followed if not is_a_place_in_memory(place))}
        return {name for name, reached in self.origins.variables.items() if not holding.isdisjoint(reached.places)}

    def is_the_start_of_an_array(self, source: Source) -> bool:
        return self.origins.names_an_array(source) and not source.is_moved

    def is_known(self, source: Source) -> bool:
        is_followed = source.variable in self.variables_that_hold_an_array or self.origins.of_a_call(source.node) in self.followed
        return is_followed or self.origins.names_an_array(source)

    def is_checked_by_the_text_rule(self, name: str | None, use: Use, argument: dict, read: list[Source]) -> bool:
        if name not in TEXT_READERS | FORMAT_ARGUMENT.keys() or use.extent is Extent.ELEMENT or any(map(self.may_leave_its_table, read)):
            return False
        known = {node["id"] for node, length in self.texts.named_by(argument).lengths if length is not None}
        return known >= {source.node["id"] for source in read if self.is_known(source)}

    def may_leave_its_table(self, source: Source) -> bool:
        return source.is_a_row and source.array["id"] not in self.rows_in_use

    def uses_a_byte(self, arguments: list[dict], use: Use) -> bool:
        size = use.most if use.size is None else self.number_of_bytes(arguments[use.size]) or 0
        return size is None or size > 0

    def number_of_bytes(self, node: dict) -> Number | None:
        node = without_parentheses(node)
        if node["kind"] == UNEVALUATED and node["name"] == SIZEOF:
            measured = {"type": node["argType"]} if "argType" in node else children(node)[0]
            return None if POINTER in type_text(measured) else self.texts.bytes_of_an_array(measured)
        if node["kind"] == BINARY_OPERATOR and node["opcode"] == LESS:
            all_of_it, left_out = map(self.number_of_bytes, children(node))
            return all_of_it - left_out if None not in (all_of_it, left_out) and all_of_it >= left_out >= 0 else None
        return self.code.value(node)

    def is_inside(self, source: Source, arguments: list[dict], at: int, use: Use) -> bool:
        is_the_start = source.array is not None and not source.is_moved and not self.may_leave_its_table(source)
        length = self.texts.bytes_of_an_array(source.array) if is_the_start else None
        if length is None:
            return False
        size = use.most if use.size is None else self.number_of_bytes(arguments[use.size])
        other = _literal(arguments[1 - at]) if use.extent in ENDS_WITH_THE_OTHER_STRING else None
        ends = other is not None and (self.texts.bytes_of_an_array(other) or length + 1) <= length
        return ends or (size is not None and 0 <= size <= length)

    def check_call(self, call: dict, arguments: list[dict], access: Access) -> None:
        name, found = called_function(call), {at: list(sources(arguments[at])) for at in access}
        used = [source for at, read in found.items() if self.uses_a_byte(arguments, access[at]) for source in read]
        self.rows_in_use.update(source.array["id"] for source in used if source.is_a_row and not source.is_moved)
        lost = {at for at, read in found.items() if any(map(self.may_be_lost, read))}
        held = {at for at, read in found.items() if any(map(self.stored.may_have_a_lost_holder, read))}
        checked = [
            at
            for at, read in found.items()
            if at in lost | held
            or (any(map(self.is_known, read)) and not all(self.is_inside(one, arguments, at, access[at]) for one in read))
            and not self.is_checked_by_the_text_rule(name, access[at], arguments[at], read)
        ]
        if not checked:
            return
        ends = {at: _End(self.next_number(), PARTS if at in lost | held else self.parts(access[at], found[at])) for at in checked}
        for at, end in ends.items():
            self.follow(found[at], end)
        sizes = {use.size: _name(BYTES, ends[at].number) for at, use in access.items() if at in ends and use.size is not None}
        result = _name(RETURNED, self.next_number())
        kept = {at: _name(PLACE, end.number) for at, end in ends.items() if not all(map(self.is_the_start_of_an_array, found[at]))}
        if name == COPIES_A_TEXT and lost:
            kept |= {at: _name(PLACE, self.next_number()) for at in (0, 1) if at not in kept}
        conditions = [
            self.condition(name, access[at], at, end, kept, sizes.get(access[at].size, NO_LIMIT), arguments[at], result, found[at] if at in lost else None)
            for at, end in ends.items()
        ]
        for at in (lost | held).intersection(ends):
            used = sizes.get(access[at].size, NO_LIMIT) if access[at].extent is Extent.BYTES else None
            conditions.append(self.stored.lies_in_its_table(ends[at], kept.get(at, _name(ARRAY, ends[at].number)), name in APPENDING, used))
        variables = [variable for end in ends.values() for variable in end.variables]
        variables += [*(Kept(PLACE_TYPE, place) for place in kept.values()), *(Kept(SIZE_TYPE, size) for size in sizes.values())]
        asserted = [(condition, OUTSIDE_THE_NAMED_ARRAY) for condition in conditions]
        around, declarations = around_a_call(call, self.block_of(call), variables, (self.declared_type(call), result), asserted)
        self.calls.append(around)
        self.declarations += declarations
        for at, place in kept.items():
            self.calls.append(_around(arguments[at], f"(({self.type_of_a_cast(arguments[at])})({place} = ({PLACE_TYPE})(", ")))"))
        for at, size in sizes.items():
            is_a_precision = at > FORMAT_ARGUMENT.get(name or "", at)
            self.calls.append(_around(arguments[at], *(_kept_precision(size) if is_a_precision else (f"({size} = (", "))"))))

    def parts(self, use: Use, read: list[Source]) -> tuple[tuple[str, str], ...]:
        return PARTS if use.extent is Extent.BYTES or self.origins.may_hold_a_row(read) else OF_THE_ARRAY

    def block_of(self, call: dict) -> dict:
        return max((block for block in self.blocks if source_offset(block) <= source_offset(call) < end_offset(block)), key=source_offset)

    def given(self, place: str, at: int, end: _End) -> str:
        return self.call(ARRAY_GIVEN, number_of(place), f"{at}", *(variable.name for variable in end.variables))

    def hand_over(self, call: dict, arguments: list[dict]) -> None:
        places = {at: slot(called_function(call), at) for at in range(len(arguments))}
        found = {at: self.origins.handed_on(arguments[at]) for at, place in places.items() if self.is_taken(place)}
        whole = {at for at in found if is_from_memory(places[at], self.followed) and not self.stored.is_lost_on_the_way(arguments[at])}
        ends = {at: self.new_end() for at, read in found.items() if at in whole or any(map(self.is_known, read))}
        if not ends:
            return
        refuse_an_array_in_the_place_of_another(call, ends)
        for at, end in ends.items():
            self.follow(found[at], end)
        last = max(at for at, argument in enumerate(arguments) if at in ends or any(node["kind"] == CALL for node in nodes(argument)))
        value, kind = _name(LAST, self.next_number()), self.declared_type(arguments[last])
        variables = [variable for end in ends.values() for variable in end.variables]
        around, declarations = around_a_call(call, self.block_of(call), [*variables, Kept(kind, value, None)])
        given = "".join(f"{self.given(places[at], at, end)}, " for at, end in ends.items())
        self.calls += [around, _around(arguments[last], f"({value} = (", f"), {given}{value})")]
        self.declarations += declarations

    def hand_back(self, returned: dict) -> None:
        if self.stored.is_lost_on_the_way(returned):
            return
        end = self.new_end()
        self.keep(returned, self.origins.handed_on(returned), end, self.given(self.origins.result, 0, end) + self.stored.returned(returned, end))

    def keep(self, pointer: dict, read: Iterable[Source], end: _End, noted: str) -> None:
        self.follow(read, end)
        declared = "".join(f"{variable.declared} = {variable.value}; " for variable in end.variables)
        opening = f"({{ {declared}{self.declared_type(pointer)} {CHECKED_VALUE} = ("
        self.calls.append(_around(pointer, opening, f"); {noted}; {CHECKED_VALUE}; }})"))

    def check_element(self, element: Element) -> None:
        pointer, index, declared = element.pointer, element.index, ""
        known = [source for source in self.origins.handed_on(pointer) if self.is_known(source)]
        if not known:
            return
        variable, moved = _only_variable(pointer), index or pointer
        if variable is None:
            end = _End(self.next_number())
            self.follow(known, end)
            declared = "".join(f"{kept.declared} = {kept.value}; " for kept in end.variables)
        else:
            self.follow_variable(variable)
            end = _End(self.numbers[variable])
        if index is not None and (declared or not can_be_read_again(pointer, self.texts.arrays)):
            opening = f"(*({{ {declared}{self.declared_type(pointer)} {CHECKED_VALUE} = &("
            self.elements.append(_around(element.node, opening, f"); {self.fits(CHECKED_VALUE, CHECKED_VALUE, end)}; {CHECKED_VALUE}; }}))"))
            return
        spelled = f"({self.texts.arrays.on_one_line(pointer)})"
        value = "{}" if index is None else f"{spelled} + ({{}})"
        if declared or not can_be_read_again(moved, self.texts.arrays):
            opening = f"({{ {declared}{self.declared_type(moved)} {CHECKED_VALUE} = ("
            closing = f"); {self.fits(value.format(CHECKED_VALUE), spelled, end)}; {CHECKED_VALUE}; }})"
            self.calls.append(_around(moved, opening, closing))
        else:
            self.calls.append(_around(moved, f"({self.fits(value.format(self.texts.arrays.on_one_line(moved)), spelled, end)}, (", "))"))

    def fits(self, place: str, pointer: str, end: _End) -> str:
        ends, size = (_name(part, end.number) for part in (ARRAY, TABLE, ROWS)), copied(f"sizeof(*{pointer})")
        return f'__CPROVER_assert({self.call(ELEMENT_FITS, f"({PLACE_TYPE})({place})", *ends, size)}, "{OUTSIDE_THE_POINTED_ARRAY}")'

    def taken(self, place: str, at: int, value: str) -> str:
        return self.call(POINTER_TAKEN if is_from_memory(place, self.followed) else ARRAY_TAKEN, number_of(place), f"{at}", value)

    def taken_ends(self, end: _End) -> Iterable[Kept]:
        for at, variable in enumerate(end.variables):
            of_the_table, is_a_size = PARTS.index(end.parts[at // 2]), at % 2
            yield variable._replace(value=self.call(TAKEN_SIZE if is_a_size else TAKEN_START, f"{of_the_table}"))

    def declared_type(self, node: dict) -> str:
        spelled, code = type_text(node), self.texts.arrays.on_one_line(node)
        if UNNAMED not in spelled:
            return spelled
        points_to_an_object = POINTER in spelled and POINTER_TO_A_FUNCTION not in spelled
        return copied(f"__typeof__(&({code})[0])" if points_to_an_object else f"__typeof__({code})")

    def type_of_a_cast(self, node: dict) -> str:
        spelled = type_text(node)
        return self.declared_type(node) if UNNAMED in spelled.replace(POINTER_TO_MORE, "") else spelled

    def call(self, name: str, *arguments: str) -> str:
        self.called.add(name)
        return f"{name}({', '.join(arguments)})"

    def condition(
        self, function: str | None, use: Use, at: int, end: _End, kept: dict[int, str], size: str, argument: dict, result: str, lost: list[Source] | None
    ) -> str:
        place, limit = kept.get(at, _name(ARRAY, end.number)), size if use.most is None else f"{use.most}ul"
        names = [variable.name for variable in end.variables]
        known = self.fits_into(names, use, place, limit, argument, result)
        if lost is None:
            return known
        use = Use(Extent.COMPARED) if function in APPENDING and at == 0 else use
        copied_from, kind = kept[1 - at if function == COPIES_A_TEXT else at], self.origins.one_kind_of(lost)
        if use.extent not in (Extent.BYTES, Extent.ELEMENT) or function == FILLS_A_TEXT:
            kind = NOT_A_STRUCT
        elif kind == NOT_A_STRUCT:
            kind = OF_ANY_KIND
        if use.extent is Extent.BYTES:
            return self.unless_lost(names[1], self.call(CHOSEN_BYTES_FIT, names[0], place, kind, limit), known)
        behind, longest = (names[0], place, kind, STRICT if function in APPENDING else LENIENT), f"{longest_array(self.followed)}ul"
        if use.extent in (Extent.STRING, Extent.COPIED, Extent.FOUND):
            limit = f"({result} == 0 ? {NO_LIMIT} : {self.call(BYTES_BETWEEN, place, result)} + 1)" if use.extent is Extent.FOUND else limit
            return self.unless_lost(names[1], self.call(CHOSEN_TEXT_FITS, *behind, limit, copied_from, longest), known)
        limit = f"(({SIZE_TYPE}){result} < {limit} ? {result} + 1 : {limit})" if use.extent is Extent.PRINTED else self.size_used(use, argument, result)
        return self.unless_lost(names[1], self.call(CHOSEN_FITS, *behind, limit), known)

    def unless_lost(self, size: str, condition: str, known: str) -> str:
        return f"({self.call(IS_LOST, size)} ? {condition} : {known})"

    def size_used(self, use: Use, argument: dict, result: str) -> str:
        if use.extent is Extent.COMPARED:
            return self.call(COMPARED_BYTES, "0", "0")
        return f"{result} + 1" if use.extent is Extent.RESULT else copied(f"sizeof(*({self.texts.arrays.on_one_line(argument)}))")

    def fits_into(self, names: list[str], use: Use, place: str, limit: str, argument: dict, result: str) -> str:
        if use.extent is Extent.BYTES:
            return self.call(ROWS_FIT, place, *names, limit)
        array, size, *table = names
        inside = (place, self.call(ROW_AT, place, *names) if table else array, size)
        if use.extent in (Extent.STRING, Extent.COPIED):
            return self.call(TEXT_FITS, *inside, limit)
        if use.extent is Extent.FOUND:
            return self.call(SEARCH_FITS, *inside, result)
        if use.extent is Extent.PRINTED:
            return self.call(PRINTED_FITS, *inside, f"({SIZE_TYPE}){result}", limit)
        return self.call(BYTES_FIT, *inside, self.size_used(use, argument, result))

    def follow(self, read: Iterable[Source], end: _End) -> None:
        for source in filter(self.is_followed, read):
            self.ends.setdefault(source.node["id"], (source, []))[1].append(end)
            for cast in (cast for cast in source.casts if cast.is_moved and self.origins.gives_a_struct(cast)):
                steps_back_from = self.casts.setdefault(cast.node["id"], _Cast(cast.node, {})).steps_back_from
                steps_back_from[end.number] = steps_back_from.get(end.number, False) or cast.steps_back
            self.follow_variable(source.variable)
            self.stored.hold(source)
            if source.is_a_row and end.parts == PARTS:
                self.follow(table_of(source.array), _End(end.number, OF_THE_TABLE))

    def follow_parameters(self) -> None:
        for variable, at in self.origins.parameters.items():
            if variable in self.pointers.blocks and self.is_taken(self.origins.parameter(at)):
                self.follow_variable(variable)

    def follow_variable(self, variable: str | None) -> None:
        if variable not in self.pointers.blocks or variable in self.numbers:
            return
        end = _End(self.next_number())
        self.numbers[variable] = end.number
        for value in self.pointers.values[variable]:
            read = [source for source in sources(value) if source.variable != variable and source.node.get("castKind") != NULL_POINTER]
            self.follow(read, end)
            for source in read:
                if not self.is_followed(source):
                    self.ends.setdefault(source.node["id"], (source, []))[1].append(end)

    def array_checks(self) -> Iterable[Wrap]:
        for cast, steps_back_from in self.casts.values():
            arrays = [(_name(ARRAY, number), f"{is_a_step_back:d}") for number, is_a_step_back in steps_back_from.items()]
            place = f"({PLACE_TYPE}){CHECKED_VALUE}"
            kept = "".join(f"{array} = {self.call(ARRAY_BEHIND, place, array, steps_back)}; " for array, steps_back in arrays)
            yield _around(cast, f"({{ {self.declared_type(cast)} {CHECKED_VALUE} = (", f"); {kept}{CHECKED_VALUE}; }})")
        for source, ends in self.ends.values():
            if self.origins.comes_from_memory(source) and self.may_be_lost(source):
                yield self.stored.lost_pointer(source, ends)
            elif not self.is_followed(source):
                yield _around(source.node, "(" + "".join(f"{_name(ARRAY, end.number)} = 0, " for end in ends) + "(", "))")
            elif source.variable is not None:
                yield _around(source.node, f"({''.join(self.copied_ends(self.numbers[source.variable], ends))}(", "))")
            elif source.array is None:
                yield self.returned_array(source.node, ends)
            else:
                yield self.kept_array(source, ends)

    def returned_array(self, call: dict, ends: list[_End]) -> Wrap:
        opening, closing = self.taken(self.origins.of_a_call(call), 0, f"({PLACE_TYPE})({THE_CALL})").split(THE_CALL)
        kept = "".join(f"{variable.name} = {variable.value}, " for end in ends for variable in self.taken_ends(end))
        return _around(call, f"({opening}", f"{closing}, {kept}({self.type_of_a_cast(call)}){self.call(TAKEN_PLACE)})")

    def kept_array(self, source: Source, ends: list[_End]) -> Wrap:
        no_table = "".join(f"{_name(TABLE, end.number)} = 0, " for end in ends if source.is_a_row and end.parts == PARTS)
        known = [_End(end.number, OF_THE_ARRAY) for end in ends] if source.is_a_row else ends
        [(first, _), *others] = pairs = [(_name(start, number), _name(size, number)) for number, parts in known for start, size in parts]
        address, start, count = ("&", "[0]", self.texts.arrays.count(source.array)) if source.is_decayed else ("", "", "1")
        value, size = f"({self.type_of_a_cast(source.node)}){first}", self.texts.bytes_of_an_array(source.array)
        size = f"{size}ul" if size else self.call(BYTES_BETWEEN, first, f"({PLACE_TYPE})({value} + {count})")
        kept = "".join(f"{other} = {first}, " for other, _ in others) + "".join(f"{name} = {size}, " for _, name in pairs)
        sizes = ([_name(part, end.number) for end in ends if end.parts != other] for part, other in ((ROWS, OF_THE_ARRAY), (SIZE, OF_THE_TABLE)))
        kept += self.stored.without_a_table(source, first, size, *sizes)
        return _around(source.node, f"({no_table}{first} = ({PLACE_TYPE}){address}(", f"){start}, {kept}{value})")

    @staticmethod
    def copied_ends(variable: int, ends: Iterable[_End]) -> Iterable[str]:
        return (f"{_name(part, number)} = {_name(part, variable)}, " for number, parts in ends for pair in parts for part in pair)

    def shadows(self) -> Iterable[Wrap]:
        for variable, number in self.numbers.items():
            end, at = _End(number), self.origins.parameters.get(variable)
            place = None if at is None else self.origins.parameter(at)
            taken = self.stored.taken(place, at) if place is not None and self.is_taken(place) else ""
            declared = "".join(f"{kept.declared} = {kept.value}; " for kept in (self.taken_ends(end) if taken else end.variables))
            yield declared_in(self.pointers.blocks[variable], taken + declared)
        if self.called:
            yield declared_in(self.blocks[0], prototypes(self.called))


def _only_variable(pointer: dict) -> str | None:
    first, *others = sources(pointer)
    may_be_out_of_scope = any(node["kind"] == STATEMENT_EXPRESSION for node in nodes(pointer))
    return None if others or may_be_out_of_scope else first.variable


def variables_set_inside(code: str) -> list[str]:
    return sorted(set(_SET_RE.findall(code)) - set(_DECLARED_RE.findall(code)))


def has_array_checks(text: str) -> bool:
    return any(name in text for name in ARRAY_CHECK_FUNCTIONS)


def _flows(function: _Function, node: dict, access: Access, arguments: list[dict]) -> Iterable[str]:
    origins, name = function.origins, called_function(node) if node["kind"] == CALL else None
    if access:
        reads_one_byte = {at for at, use in access.items() if use.size is not None and function.number_of_bytes(arguments[use.size]) == 1}
        given = [(CHECKED_CALL, sources(arguments[at])) for at in access]
        given += [(ADDED_TO, sources(arguments[at])) for at in access.keys() - reads_one_byte if name in APPENDING]
    elif node["kind"] == RETURN:
        given = [(origins.result, origins.handed_on(value)) for value in children(node)]
    else:
        given = [(slot(name, at), origins.handed_on(argument)) for at, argument in enumerate(arguments) if name not in LIBC_NAMES]
    yield from flows_of_a_copy(origins, name, arguments, is_checked=bool(access))
    for destination, read in given:
        yield from origins.flows(read, destination)


def library_access_checks(code: EvaluatedCode, elements: ElementKinds, followed: Collection[str] = ()) -> NamedArrayChecks:
    texts, assumed = TextArrays(Arrays.of(code), elements), code_of_assumptions(code.root)
    places, followed = MemoryPlaces(texts), frozenset(followed)
    refuse_structs_as_texts(code.root, texts, followed)
    calls: list[Wrap] = []
    arrays: list[Wrap] = []
    elements: list[Wrap] = []
    variables: list[Wrap] = []
    flows: set[str] = set()
    rows_in_use: set[str] = set()
    for declaration in children(code.root):
        blocks = [node for node in nodes(declaration) if node["kind"] == BLOCK]
        if declaration["kind"] != FUNCTION_DECL or not blocks:
            continue
        executed = [(node, *_accesses(node, id(node) in assumed)) for node in nodes(declaration)]
        found = {
            node["id"]: (node, access, arguments)
            for node, access, arguments in reversed(executed)
            if access or node["kind"] == RETURN or (node["kind"] == CALL and called_function(node) is not None)
        }
        pointers = PointerVariables.of(declaration)
        function = _Function(code, texts, pointers, blocks, Origins(declaration, pointers, texts), followed, rows_in_use, places)
        function.follow_parameters()
        for node, access, arguments in reversed(found.values()):
            flows.update(_flows(function, node, access, arguments))
            if access:
                function.check_call(node, arguments, access)
            elif node["kind"] == RETURN and function.is_taken(function.origins.result):
                for value in filter(is_a_pointer, children(node)):
                    function.hand_back(value)
            elif node["kind"] == CALL:
                function.hand_over(node, arguments)
        for element in pointed_elements(declaration, assumed, rows_in_use):
            holds_a_literal = any(node["kind"] == COMPOUND_LITERAL for node in nodes(element.pointer))
            flows.update(function.origins.flows(function.origins.handed_on(element.pointer), BESIDE_A_LITERAL if holds_a_literal else CHECKED_PLACE))
            if not holds_a_literal:
                function.check_element(element)
        function.stored.check()
        flows |= function.stored.flows
        calls += function.calls
        arrays += function.array_checks()
        elements += function.elements
        variables += (*function.stored.parameters, *function.shadows(), *function.declarations)
    variables += stored_before_the_start(code.root, texts, places, followed, flows)
    flows.update(open_arrays_in_front_of_more(code.root, places), lengths_of_arrays(code.root, texts), (flow(*step) for step in places.joined(code.root)))
    flows.update(function_pointer_flows(code.root, texts, followed))
    return NamedArrayChecks(tuple(calls), frozenset(rows_in_use), tuple(arrays), tuple(elements), tuple(variables), frozenset(flows))
