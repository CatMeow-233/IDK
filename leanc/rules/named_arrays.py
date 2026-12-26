from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.array_indexes import Arrays, TextArrays
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, UNEVALUATED, called_function, nodes, type_text, without_parentheses
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, children, end_offset, source_offset
from leanc.rules.constant_values import EvaluatedCode, Number
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_NAMED_ARRAY, copied
from leanc.rules.library_models import FORMAT_ARGUMENT, TEXT_READERS
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_checks import code_of_assumptions
from leanc.rules.pointer_sources import BLOCK, NULL_POINTER, POINTER, PointerVariables, Source, sources, table_of
from leanc.rules.printf_formats import STAR, conversions, parsed_format, read_arguments

__all__ = [
    "ARRAY_CHECK_FUNCTIONS", "BYTES_BETWEEN", "COMPARED_BYTES", "NamedArrayChecks", "has_array_checks", "library_access_checks",
    "variables_set_inside",
]

STRING_LITERAL, ATOMIC_ACCESS, LOCKED_ACCESS_PREFIX = "StringLiteral", "AtomicExpr", "__sync_"
VOID, SIZE_TYPE, NO_LIMIT, SIZEOF, LESS = "void", "unsigned long", "~0ul", "sizeof", "-"
OPENING_BRACE, UNNAMED = b"{", "("
PLACE_TYPE = "const char *"
BYTES_FIT, ROWS_FIT, TEXT_FITS, SEARCH_FITS, PRINTED_FITS, COMPARED_BYTES, BYTES_BETWEEN = (
    f"__VERIFIER_{name}" for name in ("bytes_fit", "rows_fit", "text_fits", "search_fits", "printed_fits", "compared_bytes", "bytes_between")
)
_ARRAY = (PLACE_TYPE, SIZE_TYPE)
_PARAMETERS = {
    BYTES_FIT: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    ROWS_FIT: (PLACE_TYPE, *_ARRAY, *_ARRAY, SIZE_TYPE),
    TEXT_FITS: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    SEARCH_FITS: (PLACE_TYPE, *_ARRAY, PLACE_TYPE),
    PRINTED_FITS: (PLACE_TYPE, *_ARRAY, SIZE_TYPE, SIZE_TYPE),
}
ARRAY_CHECK_FUNCTIONS = (*_PARAMETERS, COMPARED_BYTES, BYTES_BETWEEN, "__VERIFIER_room", "__VERIFIER_ends_among_eight")
DECLARED_COMPARED_BYTES, COMPARED = f"{SIZE_TYPE} {COMPARED_BYTES}(_Bool, {SIZE_TYPE}); ", f"{COMPARED_BYTES}(0, 0)"
DECLARED_BYTES_BETWEEN = f"{SIZE_TYPE} {BYTES_BETWEEN}({PLACE_TYPE}, {PLACE_TYPE}); "
ARRAY, SIZE, TABLE, ROWS, PLACE, BYTES = "array", "size", "table", "rows", "place", "bytes"
PARTS = ((ARRAY, SIZE), (TABLE, ROWS))
OF_THE_ARRAY, OF_THE_TABLE = PARTS[:1], PARTS[1:]

_KEPT = rf"({INSERTED_PREFIX}(?:{'|'.join(part for pair in PARTS for part in pair)})\d+)"
_SET_RE, _DECLARED_RE = re.compile(rf"\b{_KEPT} = "), re.compile(rf"(?:{re.escape(PLACE_TYPE)}|{SIZE_TYPE} ){_KEPT} = ")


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
}
WRITTEN_TEXTS: dict[str, Access] = {"sprintf": {0: Use(Extent.PRINTED)}, "snprintf": {0: Use(Extent.PRINTED, 1)}}


class _End(NamedTuple):
    number: int
    parts: tuple[tuple[str, str], ...] = PARTS

    @property
    def declared(self) -> str:
        return "".join(
            f"{PLACE_TYPE}{_name(start, self.number)} = 0; {SIZE_TYPE} {_name(size, self.number)} = 0; " for start, size in self.parts
        )


@dataclass(frozen=True)
class NamedArrayChecks:
    calls: tuple[Wrap, ...] = ()
    arrays: tuple[Wrap, ...] = ()
    variables: tuple[Wrap, ...] = ()


def _name(part: str, number: int) -> str:
    return f"{INSERTED_PREFIX}{part}{number}"


def _call(check: str, *arguments: str) -> str:
    return f"{check}({', '.join(arguments)})"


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


def _accesses(node: dict) -> tuple[Access, list[dict]]:
    if node["kind"] == ATOMIC_ACCESS:
        return ONE_ELEMENT, sorted(children(node), key=source_offset)
    name, arguments = called_function(node) or "" if node["kind"] == CALL else "", children(node)[1:]
    access = ONE_ELEMENT if name.startswith(LOCKED_ACCESS_PREFIX) else ACCESSES.get(name, {})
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
    numbers: dict[str, int] = field(default_factory=dict)
    ends: dict[str, tuple[Source, list[_End]]] = field(default_factory=dict)
    calls: list[Wrap] = field(default_factory=list)
    count: int = 0

    def next_number(self) -> int:
        self.count += 1
        return self.count

    @cached_property
    def variables_that_hold_an_array(self) -> set[str]:
        read = {name: [source for value in self.pointers.values[name] for source in sources(value)] for name in self.pointers.blocks}
        holding = {name for name, given in read.items() if any(self.names_an_array(source) for source in given)}
        while more := {name for name, given in read.items() if any(source.variable in holding for source in given)} - holding:
            holding |= more
        return holding

    def names_an_array(self, source: Source) -> bool:
        return source.array is not None and self.texts.arrays.ends_inside_its_object(source.array)

    def is_the_start_of_an_array(self, source: Source) -> bool:
        return self.names_an_array(source) and not source.is_moved

    def is_known(self, source: Source) -> bool:
        return self.names_an_array(source) or source.variable in self.variables_that_hold_an_array

    def is_checked_by_the_text_rule(self, name: str | None, use: Use, argument: dict, read: list[Source]) -> bool:
        if name not in TEXT_READERS | FORMAT_ARGUMENT.keys() or use.extent is Extent.ELEMENT:
            return False
        return self.texts.places_known_in(argument) >= sum(map(self.is_known, read))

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
        length = None if source.is_moved or source.array is None else self.texts.bytes_of_an_array(source.array)
        if length is None:
            return False
        size = use.most if use.size is None else self.number_of_bytes(arguments[use.size])
        other = _literal(arguments[1 - at]) if use.extent in ENDS_WITH_THE_OTHER_STRING else None
        ends = other is not None and (self.texts.bytes_of_an_array(other) or length + 1) <= length
        return ends or (size is not None and 0 <= size <= length)

    def check_call(self, call: dict, arguments: list[dict], access: Access) -> None:
        name, found = called_function(call), {at: list(sources(arguments[at])) for at in access}
        checked = [
            at
            for at, read in found.items()
            if any(map(self.is_known, read)) and not all(self.is_inside(one, arguments, at, access[at]) for one in read)
            if not self.is_checked_by_the_text_rule(name, access[at], arguments[at], read)
        ]
        if not checked:
            return
        ends = {at: _End(self.next_number(), PARTS if access[at].extent is Extent.BYTES else OF_THE_ARRAY) for at in checked}
        for at, end in ends.items():
            self.follow(found[at], end)
        sizes = {use.size: _name(BYTES, ends[at].number) for at, use in access.items() if at in ends and use.size is not None}
        kept = {at: _name(PLACE, end.number) for at, end in ends.items() if not all(map(self.is_the_start_of_an_array, found[at]))}
        conditions = [self.condition(access[at], end, kept.get(at), sizes.get(access[at].size, NO_LIMIT), arguments[at]) for at, end in ends.items()]
        functions = dict.fromkeys(condition.partition("(")[0] for condition in conditions)
        declared = "".join(f"_Bool {function}({', '.join(_PARAMETERS[function])}); " for function in functions)
        declared += DECLARED_COMPARED_BYTES if any(COMPARED in condition for condition in conditions) else ""
        declared += "".join(end.declared for end in ends.values()) + "".join(f"{PLACE_TYPE}{place} = 0; " for place in kept.values())
        declared += "".join(f"{SIZE_TYPE} {size} = 0; " for size in sizes.values())
        asserted = "".join(f'__CPROVER_assert({condition}, "{OUTSIDE_THE_NAMED_ARRAY}"); ' for condition in conditions)
        kind = self.spelled_type(call)
        result, value = ("", "") if kind == VOID else (f"{kind} {CHECKED_VALUE} = ", f"{CHECKED_VALUE}; ")
        self.calls.append(_around(call, f"({{ {declared}{result}(", f"); {asserted}{value}}})"))
        for at, place in kept.items():
            self.calls.append(_around(arguments[at], f"(({self.spelled_type(arguments[at])})({place} = ({PLACE_TYPE})(", ")))"))
        for at, size in sizes.items():
            is_a_precision = at > FORMAT_ARGUMENT.get(name or "", at)
            self.calls.append(_around(arguments[at], *(_kept_precision(size) if is_a_precision else (f"({size} = (", "))"))))

    def spelled_type(self, node: dict) -> str:
        spelled = type_text(node)
        return copied(f"__typeof__({self.texts.arrays.on_one_line(node)})") if UNNAMED in spelled else spelled

    def condition(self, use: Use, end: _End, kept: str | None, size: str, argument: dict) -> str:
        array, limit = _name(ARRAY, end.number), size if use.most is None else f"{use.most}ul"
        place = (kept or array, array, _name(SIZE, end.number))
        if use.extent is Extent.BYTES:
            return _call(ROWS_FIT, *place, _name(TABLE, end.number), _name(ROWS, end.number), limit)
        if use.extent in (Extent.STRING, Extent.COPIED):
            return _call(TEXT_FITS, *place, limit)
        if use.extent is Extent.FOUND:
            return _call(SEARCH_FITS, *place, CHECKED_VALUE)
        if use.extent is Extent.PRINTED:
            return _call(PRINTED_FITS, *place, f"({SIZE_TYPE}){CHECKED_VALUE}", limit)
        read = {Extent.RESULT: f"{CHECKED_VALUE} + 1", Extent.COMPARED: COMPARED}.get(use.extent)
        return _call(BYTES_FIT, *place, read or copied(f"sizeof(*({self.texts.arrays.on_one_line(argument)}))"))

    def follow(self, read: Iterable[Source], end: _End) -> None:
        for source in filter(self.is_known, read):
            self.ends.setdefault(source.node["id"], (source, []))[1].append(end)
            self.follow_variable(source.variable)
            if source.is_a_row and end.parts == PARTS:
                self.follow(table_of(source.array), _End(end.number, OF_THE_TABLE))

    def follow_variable(self, variable: str | None) -> None:
        if variable is None or variable in self.numbers:
            return
        end = _End(self.next_number())
        self.numbers[variable] = end.number
        for value in self.pointers.values[variable]:
            read = [source for source in sources(value) if source.variable != variable and source.node.get("castKind") != NULL_POINTER]
            self.follow(read, end)
            for source in read:
                if not self.is_known(source):
                    self.ends.setdefault(source.node["id"], (source, []))[1].append(end)

    def array_checks(self) -> Iterable[Wrap]:
        for source, ends in self.ends.values():
            if not self.is_known(source):
                yield _around(source.node, "(" + "".join(f"{_name(ARRAY, end.number)} = 0, " for end in ends) + "(", "))")
            elif source.array is None:
                yield _around(source.node, f"({''.join(self.copied_ends(self.numbers[source.variable], ends))}(", "))")
            else:
                no_table = "".join(f"{_name(TABLE, end.number)} = 0; " for end in ends if source.is_a_row and end.parts == PARTS)
                known = [_End(end.number, OF_THE_ARRAY) for end in ends] if source.is_a_row else ends
                address, first, count = ("&", "[0]", self.texts.arrays.count(source.array)) if source.is_decayed else ("", "", "1")
                size = self.texts.bytes_of_an_array(source.array)
                size = f"{size}ul" if size else f"{BYTES_BETWEEN}(({PLACE_TYPE}){CHECKED_VALUE}, ({PLACE_TYPE})({CHECKED_VALUE} + {count}))"
                opening = f"({{ {DECLARED_BYTES_BETWEEN if BYTES_BETWEEN in size else ''}{no_table}__auto_type {CHECKED_VALUE} = {address}("
                pairs = ((_name(start, number), _name(length, number)) for number, parts in known for start, length in parts)
                kept = "".join(f"{start} = ({PLACE_TYPE}){CHECKED_VALUE}; {length} = {size}; " for start, length in pairs)
                yield _around(source.node, opening, f"){first}; {kept}{CHECKED_VALUE}; }})")

    @staticmethod
    def copied_ends(variable: int, ends: Iterable[_End]) -> Iterable[str]:
        return (f"{_name(part, number)} = {_name(part, variable)}, " for number, parts in ends for pair in parts for part in pair)

    def shadows(self, data: bytes) -> Iterable[Wrap]:
        for variable, number in self.numbers.items():
            inside = source_offset(self.pointers.blocks[variable])
            inside += 1 if data[inside : inside + 1] == OPENING_BRACE else 2
            yield Wrap(inside, inside, "", f" {_End(number).declared.rstrip()}")


def variables_set_inside(code: str) -> list[str]:
    return sorted(set(_SET_RE.findall(code)) - set(_DECLARED_RE.findall(code)))


def has_array_checks(text: str) -> bool:
    return any(name in text for name in ARRAY_CHECK_FUNCTIONS)


def library_access_checks(code: EvaluatedCode, elements: ElementKinds) -> NamedArrayChecks:
    texts, data, assumed = TextArrays(Arrays.of(code), elements), code.text.encode("utf-8"), code_of_assumptions(code.root)
    calls: list[Wrap] = []
    arrays: list[Wrap] = []
    variables: list[Wrap] = []
    for declaration in children(code.root):
        if declaration["kind"] != FUNCTION_DECL or not any(part["kind"] == BLOCK for part in children(declaration)):
            continue
        executed = {node["id"]: node for node in reversed(list(nodes(declaration))) if id(node) not in assumed}
        found = [(node, *_accesses(node)) for node in reversed(executed.values())]
        found = [(node, access, arguments) for node, access, arguments in found if access]
        if not found:
            continue
        function = _Function(code, texts, PointerVariables.of(declaration))
        for call, access, arguments in found:
            function.check_call(call, arguments, access)
        calls += function.calls
        arrays += function.array_checks()
        variables += function.shadows(data)
    return NamedArrayChecks(tuple(calls), tuple(arrays), tuple(variables))
