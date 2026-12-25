from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL
from leanc.rules.array_indexes import NamedArrays, bytes_of_an_array
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import CALL, called_function, nodes, type_text
from leanc.rules.clang_tree import CASTS, PARENTHESES, RefusedCode, Wrap, children, end_offset, source_offset
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, INSERTED_PREFIX, OUTSIDE_THE_NAMED_ARRAY, copied
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_sources import BLOCK, NULL_POINTER, PointerVariables, Source, sources, table_of

__all__ = ["ARRAY_CHECK_FUNCTIONS", "NamedArrayChecks", "has_array_checks", "library_access_checks", "refuse_an_array_check"]

STRING_LITERAL, ATOMIC_ACCESS, LOCKED_ACCESS_PREFIX = "StringLiteral", "AtomicExpr", "__sync_"
VOID, SIZE_TYPE, NO_LIMIT, NO_ARRAY = "void", "unsigned long", "~0ul", "0, 0"
OPENING_BRACE, UNNAMED = b"{", "("
PLACE_TYPE = "const char *"
BYTES_FIT, ROWS_FIT, TEXT_FITS, SEARCH_FITS, COMPARISON_FITS = (
    f"__VERIFIER_{name}" for name in ("bytes_fit", "rows_fit", "text_fits", "search_fits", "comparison_fits")
)
_ARRAY = (PLACE_TYPE, SIZE_TYPE)
_PARAMETERS = {
    BYTES_FIT: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    ROWS_FIT: (PLACE_TYPE, *_ARRAY, *_ARRAY, SIZE_TYPE),
    TEXT_FITS: (PLACE_TYPE, *_ARRAY, SIZE_TYPE),
    SEARCH_FITS: (PLACE_TYPE, *_ARRAY, PLACE_TYPE),
    COMPARISON_FITS: (PLACE_TYPE, *_ARRAY, PLACE_TYPE, *_ARRAY, SIZE_TYPE, "_Bool"),
}
ARRAY_CHECK_FUNCTIONS = (*_PARAMETERS, "__VERIFIER_room", "__VERIFIER_ends_among_eight")
ARRAY, SIZE, TABLE, ROWS, PLACE, BYTES = "array", "size", "table", "rows", "place", "bytes"
PARTS = ((ARRAY, SIZE), (TABLE, ROWS))
OF_THE_ARRAY, OF_THE_TABLE = PARTS[:1], PARTS[1:]
FIRST_ELEMENT = f"&(*{CHECKED_VALUE})[0]"


class Extent(Enum):
    BYTES = "as many bytes as the size argument says"
    STRING = "a string to its end"
    COPIED = "the string that the other argument points to, to its end"
    TEXT = "a string to its end, or as many bytes as the size argument says"
    RESULT = "one byte more than the result"
    FOUND = "a string to the byte that the result points to, or to its end"
    COMPARED = "a string to its end, or to the first byte that differs from the other string"
    ELEMENT = "one object of the type that the argument points to"


ENDS_WITH_THE_OTHER_STRING = frozenset({Extent.COMPARED, Extent.COPIED})


class Access(NamedTuple):
    extents: dict[int, Extent]
    size: int | None = None
    any_case: bool = False


BOTH_BYTES, BOTH_COMPARED = dict.fromkeys((0, 1), Extent.BYTES), dict.fromkeys((0, 1), Extent.COMPARED)
ONE_ELEMENT = Access({0: Extent.ELEMENT})
ACCESSES: dict[str, Access] = {
    **dict.fromkeys(("memcpy", "memmove", "memcmp"), Access(BOTH_BYTES, 2)),
    **dict.fromkeys(("memset", "__builtin_memset"), Access({0: Extent.BYTES}, 2)),
    "bzero": Access({0: Extent.BYTES}, 1),
    "strcpy": Access({0: Extent.COPIED, 1: Extent.STRING}),
    "strcat": Access({0: Extent.STRING, 1: Extent.STRING}),
    "strncpy": Access({0: Extent.BYTES, 1: Extent.TEXT}, 2),
    "strncat": Access({0: Extent.STRING, 1: Extent.TEXT}, 2),
    "strlen": Access({0: Extent.RESULT}),
    "strchr": Access({0: Extent.FOUND}),
    **dict.fromkeys(("strrchr", "puts", "fputs"), Access({0: Extent.STRING})),
    "strcmp": Access(BOTH_COMPARED),
    "strcasecmp": Access(BOTH_COMPARED, any_case=True),
    "strncmp": Access(BOTH_COMPARED, 2),
    "strncasecmp": Access(BOTH_COMPARED, 2, any_case=True),
    **dict.fromkeys(("time", "__atomic_clear", "__atomic_test_and_set"), ONE_ELEMENT),
    **dict.fromkeys(STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS, Access({1: Extent.ELEMENT})),
}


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


def _literal(node: dict) -> dict | None:
    while node["kind"] in (PARENTHESES, *CASTS):
        [node] = children(node)
    return node if node["kind"] == STRING_LITERAL else None


def _access(node: dict) -> tuple[Access | None, list[dict]]:
    if node["kind"] == ATOMIC_ACCESS:
        return ONE_ELEMENT, sorted(children(node), key=source_offset)
    name = called_function(node) or "" if node["kind"] == CALL else ""
    return ONE_ELEMENT if name.startswith(LOCKED_ACCESS_PREFIX) else ACCESSES.get(name), children(node)[1:]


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

    def is_inside(self, source: Source, arguments: list[dict], at: int, access: Access) -> bool:
        length = None if source.is_moved or source.array is None else bytes_of_an_array(source.array, self.elements)
        if length is None:
            return False
        size = None if access.size is None else self.code.value(arguments[access.size])
        other = _literal(arguments[1 - at]) if access.extents[at] in ENDS_WITH_THE_OTHER_STRING else None
        ends = other is not None and (bytes_of_an_array(other, self.elements) or length + 1) <= length
        return ends or (size is not None and size <= length)

    def check_call(self, call: dict, arguments: list[dict], access: Access) -> None:
        found = {at: list(sources(arguments[at])) for at in access.extents if at < len(arguments)}
        checked = [
            at for at, read in found.items() if any(map(self.is_known, read)) and not all(self.is_inside(one, arguments, at, access) for one in read)
        ]
        if not checked:
            return
        ends = {at: _End(self.next_number(), PARTS if access.extents[at] is Extent.BYTES else OF_THE_ARRAY) for at in checked}
        for at, end in ends.items():
            self.follow(found[at], end)
        numbers = {at: end.number for at, end in ends.items()}
        size = _name(BYTES, numbers[checked[0]])
        limit = NO_LIMIT if access.size is None else size
        compares = access.extents[checked[0]] is Extent.COMPARED
        other = [at for at in found if compares and at not in numbers]
        places = numbers | {at: self.next_number() for at in other}
        conditions = [self.comparison(places, checked, limit, access)] if compares else [
            self.condition(access.extents[at], number, limit, arguments[at]) for at, number in numbers.items()
        ]
        functions = dict.fromkeys(condition.partition("(")[0] for condition in conditions)
        declared = "".join(f"_Bool {function}({', '.join(_PARAMETERS[function])}); " for function in functions)
        declared += "".join(end.declared for end in ends.values()) + "".join(f"{PLACE_TYPE}{_name(PLACE, number)} = 0; " for number in places.values())
        declared += "" if access.size is None else f"{SIZE_TYPE} {size} = 0; "
        asserted = "".join(f'__CPROVER_assert({condition}, "{OUTSIDE_THE_NAMED_ARRAY}"); ' for condition in conditions)
        kind = self.spelled_type(call)
        result, value = ("", "") if kind == VOID else (f"{kind} {CHECKED_VALUE} = ", f"{CHECKED_VALUE}; ")
        self.calls.append(_around(call, f"({{ {declared}{result}(", f"); {asserted}{value}}})"))
        for at, number in places.items():
            self.calls.append(_around(arguments[at], f"(({self.spelled_type(arguments[at])})({_name(PLACE, number)} = ({PLACE_TYPE})(", ")))"))
        if access.size is not None:
            self.calls.append(_around(arguments[access.size], f"({size} = (", "))"))

    def spelled_type(self, node: dict) -> str:
        spelled = type_text(node)
        return copied(f"__typeof__({self.named.on_one_line(node)})") if UNNAMED in spelled else spelled

    def condition(self, extent: Extent, number: int, limit: str, argument: dict) -> str:
        place = [_name(part, number) for part in (PLACE, ARRAY, SIZE)]
        if extent is Extent.BYTES:
            return _call(ROWS_FIT, *place, _name(TABLE, number), _name(ROWS, number), limit)
        if extent in (Extent.STRING, Extent.COPIED, Extent.TEXT):
            return _call(TEXT_FITS, *place, limit if extent is Extent.TEXT else NO_LIMIT)
        if extent is Extent.FOUND:
            return _call(SEARCH_FITS, *place, CHECKED_VALUE)
        return _call(BYTES_FIT, *place, f"{CHECKED_VALUE} + 1" if extent is Extent.RESULT else copied(f"sizeof(*({self.named.on_one_line(argument)}))"))

    @staticmethod
    def comparison(places: dict[int, int], checked: list[int], limit: str, access: Access) -> str:
        sides = [
            [_name(PLACE, places[at]), *([_name(ARRAY, places[at]), _name(SIZE, places[at])] if at in checked else [NO_ARRAY])] for at in sorted(places)
        ]
        return _call(COMPARISON_FITS, *sides[0], *sides[1], limit, str(int(access.any_case)))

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


def has_array_checks(text: str) -> bool:
    return any(name in text for name in ARRAY_CHECK_FUNCTIONS)


def refuse_an_array_check(text: str) -> None:
    if has_array_checks(text):
        raise RefusedCode(f"the text holds a name that Lean C gives to a function it adds to the program: {', '.join(ARRAY_CHECK_FUNCTIONS)}")


def library_access_checks(code: EvaluatedCode, elements: ElementKinds) -> NamedArrayChecks:
    named, data = NamedArrays.of(code), code.text.encode("utf-8")
    calls: list[Wrap] = []
    arrays: list[Wrap] = []
    variables: list[Wrap] = []
    for declaration in children(code.root):
        if declaration["kind"] != FUNCTION_DECL or not any(part["kind"] == BLOCK for part in children(declaration)):
            continue
        accesses = [(node, *_access(node)) for node in nodes(declaration)]
        found = [(node, arguments, access) for node, access, arguments in accesses if access is not None]
        if not found:
            continue
        function = _Function(code, named, elements, PointerVariables.of(declaration))
        for call, arguments, access in found:
            function.check_call(call, arguments, access)
        calls += function.calls
        arrays += function.array_checks()
        variables += function.shadows(data)
    return NamedArrayChecks(tuple(calls), tuple(arrays), tuple(variables))
