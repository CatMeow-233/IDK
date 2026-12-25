from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.array_indexes import NamedArrays, TextArrays, bytes_of_an_array
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import CALL, called_function, nodes, type_text
from leanc.rules.clang_tree import CASTS, PARENTHESES, RefusedCode, Wrap, children, end_offset, source_offset
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_NAMED_ARRAY, copied
from leanc.rules.library_models import FORMAT_ARGUMENT
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_sources import BLOCK, NULL_POINTER, PointerVariables, Source, sources, table_of
from leanc.rules.printf_formats import STAR, conversions, parsed_format, read_arguments

__all__ = [
    "ARRAY_CHECK_FUNCTIONS", "NamedArrayChecks", "has_array_checks", "library_access_checks", "refuse_an_array_check",
    "variables_set_inside",
]

STRING_LITERAL, ATOMIC_ACCESS, LOCKED_ACCESS_PREFIX = "StringLiteral", "AtomicExpr", "__sync_"
VOID, SIZE_TYPE, NO_LIMIT, NO_ARRAY = "void", "unsigned long", "~0ul", ("0", "0")
OPENING_BRACE, UNNAMED = b"{", "("
PLACE_TYPE = "const char *"
BYTES_FIT, ROWS_FIT, TEXT_FITS, SEARCH_FITS, PRINTED_FITS, COMPARISON_FITS = (
    f"__VERIFIER_{name}" for name in ("bytes_fit", "rows_fit", "text_fits", "search_fits", "printed_fits", "comparison_fits")
)
_ARRAY = (PLACE_TYPE, SIZE_TYPE)
_PARAMETERS = {
    BYTES_FIT: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    ROWS_FIT: (PLACE_TYPE, *_ARRAY, *_ARRAY, SIZE_TYPE),
    TEXT_FITS: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    SEARCH_FITS: (PLACE_TYPE, *_ARRAY, PLACE_TYPE),
    PRINTED_FITS: (PLACE_TYPE, *_ARRAY, SIZE_TYPE, SIZE_TYPE),
    COMPARISON_FITS: (PLACE_TYPE, *_ARRAY, PLACE_TYPE, *_ARRAY, SIZE_TYPE, "_Bool"),
}
ARRAY_CHECK_FUNCTIONS = (*_PARAMETERS, "__VERIFIER_room", "__VERIFIER_ends_among_eight")
ARRAY, SIZE, TABLE, ROWS, PLACE, BYTES = "array", "size", "table", "rows", "place", "bytes"
PARTS = ((ARRAY, SIZE), (TABLE, ROWS))
OF_THE_ARRAY, OF_THE_TABLE = PARTS[:1], PARTS[1:]
FIRST_ELEMENT = f"&(*{CHECKED_VALUE})[0]"

_KEPT = rf"({INSERTED_PREFIX}(?:{'|'.join(part for pair in PARTS for part in pair)})\d+)"
_SET_RE, _DECLARED_RE = re.compile(rf"\b{_KEPT} = "), re.compile(rf"(?:{re.escape(PLACE_TYPE)}|{SIZE_TYPE} ){_KEPT} = ")


class Extent(Enum):
    BYTES = "as many bytes as the size argument says"
    STRING = "a string to its end, or as many bytes as the size argument says"
    COPIED = "the string that the other argument points to, to its end"
    PRINTED = "the text that the call prints and its end, or as many bytes as the size argument says"
    RESULT = "one byte more than the result"
    FOUND = "a string to the byte that the result points to, or to its end"
    COMPARED = "a string to its end, or to the first byte that differs from the other string"
    ELEMENT = "one object of the type that the argument points to"


ENDS_WITH_THE_OTHER_STRING = frozenset({Extent.COMPARED, Extent.COPIED})


class Use(NamedTuple):
    extent: Extent
    size: int | None = None
    most: int | None = None


Access = dict[int, Use]
ONE_ELEMENT: Access = {0: Use(Extent.ELEMENT)}
ANY_CASE = frozenset({"strcasecmp", "strncasecmp"})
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
    **dict.fromkeys(STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS, {1: Use(Extent.ELEMENT)}),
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


def _set_to_the_value(ends: Iterable[_End]) -> str:
    size = copied(f"sizeof(*{CHECKED_VALUE})")
    return "".join(
        f"{_name(start, number)} = ({PLACE_TYPE}){CHECKED_VALUE}; {_name(length, number)} = {size}; " for number, parts in ends for start, length in parts
    )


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


@dataclass(frozen=True)
class _Accesses:
    texts: TextArrays

    def of(self, node: dict) -> tuple[Access, list[dict]]:
        if node["kind"] == ATOMIC_ACCESS:
            return ONE_ELEMENT, sorted(children(node), key=source_offset)
        name, arguments = called_function(node) or "" if node["kind"] == CALL else "", children(node)[1:]
        if name in FORMAT_ARGUMENT:
            return self.by_a_format(name, arguments), arguments
        return ONE_ELEMENT if name.startswith(LOCKED_ACCESS_PREFIX) else ACCESSES.get(name, {}), arguments

    def by_a_format(self, name: str, arguments: list[dict]) -> Access:
        written = {at: use for at, use in WRITTEN_TEXTS.get(name, {}).items() if self.texts.length_and_steps(arguments[at])[0] is None}
        literal = _literal(arguments[FORMAT_ARGUMENT[name]])
        read = {} if literal is None else _printed_strings(literal, FORMAT_ARGUMENT[name] + 1)
        return written | {at: use for at, use in read.items() if at < len(arguments) and self.texts.length_behind(arguments[at]) is None}


@dataclass
class _Function:
    code: EvaluatedCode
    named: NamedArrays
    elements: ElementKinds
    pointers: PointerVariables
    numbers: dict[str, int] = field(default_factory=dict)
    ends: dict[int, tuple[Source, list[_End]]] = field(default_factory=dict)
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
        return source.array is not None and self.named.ends_inside_its_object(source.array)

    def is_known(self, source: Source) -> bool:
        return self.names_an_array(source) or source.variable in self.variables_that_hold_an_array

    def is_inside(self, source: Source, arguments: list[dict], at: int, use: Use) -> bool:
        length = None if source.is_moved or source.array is None else bytes_of_an_array(source.array, self.elements)
        if length is None:
            return False
        size = use.most if use.size is None else self.code.value(arguments[use.size])
        other = _literal(arguments[1 - at]) if use.extent in ENDS_WITH_THE_OTHER_STRING else None
        ends = other is not None and (bytes_of_an_array(other, self.elements) or length + 1) <= length
        return ends or (size is not None and size <= length)

    def check_call(self, call: dict, arguments: list[dict], access: Access) -> None:
        found = {at: list(sources(arguments[at])) for at in access if at < len(arguments)}
        checked = [
            at for at, read in found.items() if any(map(self.is_known, read)) and not all(self.is_inside(one, arguments, at, access[at]) for one in read)
        ]
        if not checked:
            return
        ends = {at: _End(self.next_number(), PARTS if access[at].extent is Extent.BYTES else OF_THE_ARRAY) for at in checked}
        for at, end in ends.items():
            self.follow(found[at], end)
        compared = [at for at in access if access[at].extent is Extent.COMPARED]
        places = {at: end.number for at, end in ends.items()} | {at: self.next_number() for at in compared if at not in ends}
        sizes = {use.size: _name(BYTES, places[at]) for at, use in access.items() if at in ends and use.size is not None}
        if compared:
            any_case = str(int(called_function(call) in ANY_CASE))
            sides = [part for at in compared for part in (_name(PLACE, places[at]), *(self.array_of(ends[at]) if at in ends else NO_ARRAY))]
            conditions = [_call(COMPARISON_FITS, *sides, sizes.get(access[compared[0]].size, NO_LIMIT), any_case)]
        else:
            conditions = [self.condition(access[at], end, sizes.get(access[at].size, NO_LIMIT), arguments[at]) for at, end in ends.items()]
        functions = dict.fromkeys(condition.partition("(")[0] for condition in conditions)
        declared = "".join(f"_Bool {function}({', '.join(_PARAMETERS[function])}); " for function in functions)
        declared += "".join(end.declared for end in ends.values()) + "".join(f"{PLACE_TYPE}{_name(PLACE, number)} = 0; " for number in places.values())
        declared += "".join(f"{SIZE_TYPE} {size} = 0; " for size in sizes.values())
        asserted = "".join(f'__CPROVER_assert({condition}, "{OUTSIDE_THE_NAMED_ARRAY}"); ' for condition in conditions)
        kind = self.spelled_type(call)
        result, value = ("", "") if kind == VOID else (f"{kind} {CHECKED_VALUE} = ", f"{CHECKED_VALUE}; ")
        self.calls.append(_around(call, f"({{ {declared}{result}(", f"); {asserted}{value}}})"))
        for at, number in places.items():
            self.calls.append(_around(arguments[at], f"(({self.spelled_type(arguments[at])})({_name(PLACE, number)} = ({PLACE_TYPE})(", ")))"))
        for at, size in sizes.items():
            is_a_precision = at > FORMAT_ARGUMENT.get(called_function(call) or "", at)
            self.calls.append(_around(arguments[at], *(_kept_precision(size) if is_a_precision else (f"({size} = (", "))"))))

    def spelled_type(self, node: dict) -> str:
        spelled = type_text(node)
        return copied(f"__typeof__({self.named.on_one_line(node)})") if UNNAMED in spelled else spelled

    @staticmethod
    def array_of(end: _End) -> tuple[str, str]:
        return _name(ARRAY, end.number), _name(SIZE, end.number)

    def condition(self, use: Use, end: _End, size: str, argument: dict) -> str:
        place, limit = (_name(PLACE, end.number), *self.array_of(end)), size if use.most is None else f"{use.most}ul"
        if use.extent is Extent.BYTES:
            return _call(ROWS_FIT, *place, _name(TABLE, end.number), _name(ROWS, end.number), limit)
        if use.extent in (Extent.STRING, Extent.COPIED):
            return _call(TEXT_FITS, *place, limit)
        if use.extent is Extent.FOUND:
            return _call(SEARCH_FITS, *place, CHECKED_VALUE)
        if use.extent is Extent.PRINTED:
            return _call(PRINTED_FITS, *place, f"({SIZE_TYPE}){CHECKED_VALUE}", limit)
        return _call(BYTES_FIT, *place, f"{CHECKED_VALUE} + 1" if use.extent is Extent.RESULT else copied(f"sizeof(*({self.named.on_one_line(argument)}))"))

    def follow(self, read: Iterable[Source], end: _End) -> None:
        for source in filter(self.is_known, read):
            self.ends.setdefault(id(source.node), (source, []))[1].append(end)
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
                    self.ends.setdefault(id(source.node), (source, []))[1].append(end)

    def array_checks(self) -> Iterable[Wrap]:
        for source, ends in self.ends.values():
            if not self.is_known(source):
                yield _around(source.node, "(" + "".join(f"{_name(ARRAY, end.number)} = 0, " for end in ends) + "(", "))")
            elif source.array is None:
                yield _around(source.node, f"({''.join(self.copied_ends(self.numbers[source.variable], ends))}(", "))")
            else:
                no_table = "".join(f"{_name(TABLE, end.number)} = 0; " for end in ends if source.is_a_row and end.parts == PARTS)
                known = [_End(end.number, OF_THE_ARRAY) for end in ends] if source.is_a_row else ends
                address, value = ("&", FIRST_ELEMENT) if source.is_decayed else ("", CHECKED_VALUE)
                opening = f"({{ {no_table}__auto_type {CHECKED_VALUE} = {address}("
                yield _around(source.node, opening, f"); {_set_to_the_value(known)}{value}; }})")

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


def refuse_an_array_check(text: str) -> None:
    if has_array_checks(text):
        raise RefusedCode(f"the text holds a name that Lean C gives to a function it adds to the program: {', '.join(ARRAY_CHECK_FUNCTIONS)}")


def library_access_checks(code: EvaluatedCode, elements: ElementKinds) -> NamedArrayChecks:
    named, data = NamedArrays.of(code), code.text.encode("utf-8")
    accesses = _Accesses(TextArrays(named, elements))
    calls: list[Wrap] = []
    arrays: list[Wrap] = []
    variables: list[Wrap] = []
    for declaration in children(code.root):
        if declaration["kind"] != FUNCTION_DECL or not any(part["kind"] == BLOCK for part in children(declaration)):
            continue
        found = [(node, *accesses.of(node)) for node in nodes(declaration)]
        found = [(node, access, arguments) for node, access, arguments in found if access]
        if not found:
            continue
        function = _Function(code, named, elements, PointerVariables.of(declaration))
        for call, access, arguments in found:
            function.check_call(call, arguments, access)
        calls += function.calls
        arrays += function.array_checks()
        variables += function.shadows(data)
    return NamedArrayChecks(tuple(calls), tuple(arrays), tuple(variables))
