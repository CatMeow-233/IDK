from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from functools import cached_property
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, NAME_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, CASTS, COMPOUND_ASSIGNMENT, LOAD, MEMBER, PARAMETER_DECL, REFERENCE, STEPS, SUBSCRIPT,
    UNARY_OPERATOR, VARIABLE_ARGUMENT, Unit, called_function, evaluated_nodes, inner, is_automatic, is_scalar, nodes, taken_addresses, type_text, variables,
    without_parentheses,
)
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, TYPEDEF_DECL, Wrap, end_offset, source_offset, spelled_type, type_or_enum,
)
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.known_forms import ATOMIC_ACCESS, LOCKED_ACCESSES, Doubt, Writes, library_function
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.pointer_checks import INTEGER_TO_POINTER
from leanc.rules.pointer_sources import ASSIGNMENT, is_a_pointer, is_an_array, start_value

__all__ = ["CLEARS_BYTES_WITHOUT_A_NOTE", "WatchedCode", "watched_code"]

PLACE, NOW, PASSED_AT, KEPT_FROM = (f"{INSERTED_PREFIX}{name}" for name in ("part", "now", "passed_", "from_"))
READ, NO_VALUE, VALUE, VALUE_PLACE = "__VERIFIER_pointer_read", "__VERIFIER_no_value_read", "__VERIFIER_value_read", "__VERIFIER_value_place"
PASSED, RECEIVED, COPIED, STORED = "__VERIFIER_value_passed", "__VERIFIER_value_received", "__VERIFIER_value_stored", "__VERIFIER_bytes_stored"
SHARED, BITS, KNOWN = "__VERIFIER_shared_place", "__VERIFIER_bits_stored", "__VERIFIER_value_known"
ADDRESS, SIZE = "const void *", "__CPROVER_size_t"
PARAMETERS = {
    READ: ADDRESS, NO_VALUE: "void", VALUE: f"{ADDRESS}, {SIZE}", PASSED: f"int, {ADDRESS}", RECEIVED: f"{ADDRESS}, {SIZE}, int",
    COPIED: f"{ADDRESS}, {SIZE}, {ADDRESS}", STORED: f"{ADDRESS}, {SIZE}", SHARED: f"{ADDRESS}, {SIZE}", KNOWN: f"{ADDRESS}, {SIZE}", BITS: f"{ADDRESS}, {ADDRESS}, {SIZE}",
}
DECLARED = " ".join([*(f"void {name}({parameters});" for name, parameters in PARAMETERS.items()), f"{ADDRESS}{VALUE_PLACE}({SIZE});"])
OF_THE_PLACE, MOST_ARGUMENTS = f"{PLACE}, sizeof *{PLACE}", 32
ENUM, LVALUE, COMMA, CONDITIONAL, VARIABLE_ARGUMENTS, OTHER_PARAMETERS = "enum ", "lvalue", ",", "ConditionalOperator", "__builtin_va_", "..."
CLEARS_BYTES_WITHOUT_A_NOTE = "bzero"
PLACES_OF_AN_ATOMIC_ACCESS = {"_n": 1, "load": 2, "store": 2, "exchange": 3, "compare_exchange": 3}
WHOLE_NUMBERS = frozenset({"long", "unsigned long", "long long", "unsigned long long", "double"})
PART_OF_A_VALUE = "a record stands in the braces of another value; store it by an assignment of its own, `pair.first = value;`"
PART_OF_A_RESULT = "a record or an array is read from the result of a call; store the result in a variable first"
OTHER_ARGUMENTS = "a record is passed to a function with `...`; pass a pointer to it"
CALL_OF_A_RESULT = "a record is passed to a function that another call chooses; store the pointer to the function in a variable first"
ARGUMENT_OF_ANY_TYPE = "a record is read as the next argument; read a pointer to it"
VECTOR_ELEMENT = "an element of a vector, or a part of a complex number, is written"


class WatchedCode(NamedTuple):
    values: tuple[Wrap, ...] = ()
    places: tuple[Wrap, ...] = ()
    doubts: tuple[Doubt, ...] = ()


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _behind(node: dict, code: str) -> Wrap:
    return Wrap(end_offset(node), end_offset(node), code, "")


def _at_the_place(lvalue: dict, event: str) -> Wrap:
    return _around(lvalue, f"(*({{ __auto_type {PLACE} = &(", f"); {event} {PLACE}; }}))")


def _at_the_pointer(pointer: dict, event: str) -> Wrap:
    return _around(pointer, f"({{ __auto_type {PLACE} = (", f"); {event} {PLACE}; }})")


def _copied_to(place: str) -> str:
    return f"{COPIED}({place}, sizeof *({place}), {VALUE_PLACE}(sizeof *({place})));"


def _with_the_value(value: dict, event: str) -> Wrap:
    return _around(value, f"({{ {NO_VALUE}(); __auto_type {NOW} = (", f"); {event} {NOW}; }})")


def _calls(code: dict) -> bool:
    return any(node["kind"] == CALL for node in nodes(code))


def _values_of(value: dict) -> Iterator[dict]:
    while True:
        value, parts = without_parentheses(value), inner(value)
        if value["kind"] in CASTS and value.get("castKind") != LOAD and parts:
            value = parts[0]
        elif value.get("opcode") == COMMA:
            value = parts[-1]
        elif value["kind"] == CONDITIONAL:
            yield from _values_of(parts[1])
            value = parts[2]
        else:
            yield value
            return


def _starts_with_a_value(declaration: dict) -> bool:
    return any(value["kind"] != INITIALISER_LIST for value in start_value(declaration))


def _values_given_by(node: dict) -> Iterator[tuple[dict, dict]]:
    if node["kind"] == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT:
        yield tuple(inner(node))
    elif node["kind"] == VAR_DECL and is_automatic(node) and _starts_with_a_value(node):
        yield node, start_value(node)[0]


class _Unit:
    def __init__(self, unit: Unit) -> None:
        self.functions = unit.functions
        self.declarations = unit.declarations
        typedefs = (node for node in unit.nodes() if node["kind"] == TYPEDEF_DECL)
        self.enums = {typedef[NAME_KEY] for typedef in typedefs if type_or_enum(typedef["type"]).startswith(ENUM)}
        self.bit_fields = {node["id"] for node in unit.nodes() if node["kind"] == FIELD_DECL and BIT_FIELD_MARK in node}
        self.values: list[Wrap] = []
        self.known: list[Wrap] = []
        self.places: list[Wrap] = []
        self.doubts: list[Doubt] = []
        self.followed: set[int] = set()
        self.holders: set[int] = set()
        self.cast_to_pointers: set[int] = set()

    @cached_property
    def taken(self) -> set[str]:
        addresses = chain.from_iterable(map(taken_addresses, self.declarations))
        return {variable["id"] for address in addresses for variable in variables(inner(address)[0])}

    def _doubt(self, why: str, node: dict) -> None:
        self.doubts.append(Doubt.about(why, node))

    def _is_whole(self, node: dict) -> bool:
        spelled = spelled_type(node.get("type"))
        return not (is_scalar(node) or is_an_array(node) or spelled.startswith(ENUM) or spelled in self.enums)

    def _is_kept_apart(self, lvalue: dict) -> bool:
        lvalue = without_parentheses(lvalue)
        if lvalue["kind"] != REFERENCE or self._is_whole(lvalue) or is_an_array(lvalue):
            return False
        declared = lvalue["referencedDecl"]
        return declared["id"] not in self.taken and declared["id"] in self.automatic

    def read(self) -> WatchedCode:
        for function in self.declarations:
            if function["kind"] == FUNCTION_DECL:
                self._read_a_function(function)
        return WatchedCode((*self.values, *self.known), tuple(self.places), tuple(self.doubts))

    def _read_a_function(self, function: dict) -> None:
        body = next((part for part in inner(function) if part["kind"] == FUNCTION_BODY_KIND), None)
        if body is None:
            return
        parameters = [part for part in inner(function) if part["kind"] == PARAMETER_DECL]
        code = [node for node, is_constant in evaluated_nodes(function) if not is_constant]
        self.automatic = {node["id"] for node in code if node["kind"] in (VAR_DECL, PARAMETER_DECL) and is_automatic(node)}
        self.carriers = self._find_carriers(code)
        sources = "".join(f" {ADDRESS}{KEPT_FROM}{number} = 0;" for number in self.carriers.values())
        received = (
            f" {RECEIVED}(&{parameter[NAME_KEY]}, sizeof {parameter[NAME_KEY]}, {at});"
            for at, parameter in enumerate(parameters) if NAME_KEY in parameter and self._is_whole(parameter)
        )
        begin = source_offset(body) + body["range"]["begin"]["tokLen"]
        self.places.append(Wrap(begin, begin, f" {DECLARED}{sources}{''.join(received)}", ""))
        for node in code:
            self._look_at(node)
        for node in code:
            if node.get("castKind") == LOAD:
                self._load(node)

    def _look_at(self, node: dict) -> None:
        kind, parts = node["kind"], inner(node)
        if kind == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT:
            self._assign(node, *parts)
        elif kind == COMPOUND_ASSIGNMENT or (kind == UNARY_OPERATOR and node["opcode"] in STEPS):
            self._change(node, parts[0])
        elif kind == VAR_DECL:
            self._start(node)
        elif kind == CALL:
            self._call(node, parts[1:])
        elif kind == ATOMIC_ACCESS:
            self._share(node["name"], sorted(parts, key=source_offset))
        elif kind == MEMBER and node.get("valueCategory") != LVALUE and id(node) not in self.holders:
            self._member_of_a_value(node)
        elif kind == INITIALISER_LIST:
            self._refuse_parts(parts)
        elif node.get("castKind") == INTEGER_TO_POINTER:
            self.cast_to_pointers |= {id(value) for value in _values_of(parts[0])}
        elif kind == VARIABLE_ARGUMENT and self._is_whole(node):
            self._doubt(ARGUMENT_OF_ANY_TYPE, node)

    def _bit_field(self, lvalue: dict) -> dict | None:
        place = without_parentheses(lvalue)
        return place if place["kind"] == MEMBER and place.get("referencedMemberDecl") in self.bit_fields else None

    def _store_bits(self, field: dict) -> None:
        holder = field
        while holder["kind"] == MEMBER and (holder is field or not holder.get(NAME_KEY)):
            is_behind_a_pointer, [holder] = holder.get("isArrow"), inner(holder)
        ones = f"{BITS}({PLACE}, &(__typeof__(*{PLACE})){{.{field[NAME_KEY]} = -1}}, sizeof *{PLACE});"
        if is_behind_a_pointer:
            self.values.append(_at_the_pointer(holder, ones))
        else:
            self.places.append(_at_the_place(holder, ones))

    def _is_no_place(self, lvalue: dict) -> bool:
        place = without_parentheses(lvalue)
        is_a_lane = place["kind"] == SUBSCRIPT and not any(map(is_a_pointer, inner(place)))
        if is_a_lane or place["kind"] == UNARY_OPERATOR and place["opcode"].startswith("__"):
            self._doubt(VECTOR_ELEMENT, lvalue)
            return True
        return False

    def _assign(self, assignment: dict, lvalue: dict, value: dict) -> None:
        field = self._bit_field(lvalue)
        if field is not None:
            self._store_bits(field)
        elif self._is_kept_apart(lvalue):
            self._keep(without_parentheses(lvalue)["referencedDecl"], value)
        elif not self._is_no_place(lvalue):
            is_followed = self._follow(value, lvalue)
            event = _copied_to(PLACE) if is_followed else f"{STORED}({OF_THE_PLACE});"
            self.places += (
                _around(assignment, f"({{ __auto_type {PLACE} = &(", f"; {event} *{PLACE} = {NOW}; {NOW}; }})"),
                _behind(lvalue, f"); {f'{NO_VALUE}(); ' * is_followed}__typeof__(*{PLACE}) {NOW}"),
            )

    def _keep(self, variable: dict, value: dict) -> None:
        if variable["id"] in self.carriers:
            place = f"{VALUE_PLACE}(sizeof {variable[NAME_KEY]})" if self._follow(value, variable) else "0"
            self.values.append(_with_the_value(value, f"{self._source(variable)} = {place};"))

    def _source(self, variable: dict) -> str:
        return f"{KEPT_FROM}{self.carriers[variable['id']]}"

    def _follow(self, value: dict, lvalue: dict) -> bool:
        if self._is_whole(lvalue):
            return True
        if is_a_pointer(lvalue):
            return False
        values = list(_values_of(value))
        if not all(part.get("castKind") == LOAD and not self._is_not_followed(inner(part)[0]) for part in values):
            return False
        for load in values:
            [place] = inner(load)
            if self._is_kept_apart(place):
                variable = without_parentheses(place)["referencedDecl"]
                self.known.append(_around(load, f"({KNOWN}({self._source(variable)}, sizeof {variable[NAME_KEY]}), ", ")"))
            else:
                self.followed.add(id(load))
        return True

    def _is_not_followed(self, lvalue: dict) -> bool:
        if self._is_kept_apart(lvalue):
            return without_parentheses(lvalue)["referencedDecl"]["id"] not in self.carriers
        is_a_small_variable = without_parentheses(lvalue)["kind"] == REFERENCE and spelled_type(lvalue["type"]) not in WHOLE_NUMBERS
        return is_a_small_variable or self._bit_field(lvalue) is not None or is_a_pointer(lvalue)

    def _find_carriers(self, code: list[dict]) -> dict[str, int]:
        given: defaultdict[str | None, set[str]] = defaultdict(set)
        for node in code:
            for target, value in _values_given_by(node):
                is_a_variable = target["kind"] == VAR_DECL or self._is_kept_apart(target)
                variable = target if target["kind"] == VAR_DECL else without_parentheses(target).get("referencedDecl", {}) if is_a_variable else {}
                loaded = (inner(part)[0] for part in _values_of(value) if part.get("castKind") == LOAD and not is_a_pointer(part))
                given[variable.get("id")] |= {without_parentheses(place)["referencedDecl"]["id"] for place in loaded if self._is_kept_apart(place)}
        found, pending = {}, sorted(given[None])
        while pending:
            variable = pending.pop()
            if variable not in found:
                found[variable] = len(found)
                pending += sorted(given[variable])
        return found

    def _change(self, node: dict, lvalue: dict) -> None:
        field = self._bit_field(lvalue)
        if field is not None:
            self._store_bits(field)
        elif self._is_kept_apart(lvalue):
            variable = without_parentheses(lvalue)["referencedDecl"]
            if variable["id"] in self.carriers:
                self.values.append(_around(node, f"({self._source(variable)} = 0, ", ")"))
        elif not self._is_no_place(lvalue):
            read = f"{READ}({PLACE}); " if is_a_pointer(lvalue) else ""
            self.places.append(_at_the_place(lvalue, f"{read}{STORED}({OF_THE_PLACE});"))

    def _start(self, declaration: dict) -> None:
        for value in start_value(declaration) if is_automatic(declaration) and _starts_with_a_value(declaration) else ():
            if self._is_whole(declaration):
                self.values.append(_with_the_value(value, _copied_to(f"&{declaration[NAME_KEY]}")))
            else:
                self._keep(declaration, value)

    def _call(self, call: dict, arguments: list[dict]) -> None:
        name, records = called_function(call), {at: argument for at, argument in enumerate(arguments) if self._is_whole(argument)}
        if records:
            self._pass(call, arguments, records)
        if name is not None and name not in self.functions and not name.startswith(VARIABLE_ARGUMENTS):
            self._library_call(call, name, arguments)

    def _pass(self, call: dict, arguments: list[dict], records: dict[int, dict]) -> None:
        callee = inner(call)[0]
        if _calls(callee):
            self._doubt(CALL_OF_A_RESULT, call)
        if OTHER_PARAMETERS in type_text(callee) or max(records) >= MOST_ARGUMENTS:
            self._doubt(OTHER_ARGUMENTS, call)
        self.values.append(_around(call, f"({{ {ADDRESS}{', *'.join(f'{PASSED_AT}{at}' for at in records)}; ", "; })"))
        kept = {at: f"{PASSED_AT}{at} = {VALUE_PLACE}(sizeof {NOW});" for at in records}
        last = max(at for at, argument in enumerate(arguments) if at in records or _calls(argument))
        kept[last] = f"{kept.get(last, '')} {' '.join(f'{PASSED}({at}, {PASSED_AT}{at});' for at in records)}"
        self.values += (_with_the_value(arguments[at], event) for at, event in kept.items())

    def _library_call(self, call: dict, name: str, arguments: list[dict]) -> None:
        library = library_function(call)
        for at, writes in library.writes.items() if library is not None else ():
            if writes in (Writes.ONE_ELEMENT, Writes.ONE_UNCHECKED_ELEMENT):
                self.values.append(_at_the_pointer(arguments[at], f"{SHARED if name in LOCKED_ACCESSES else STORED}({OF_THE_PLACE});"))
            elif name == CLEARS_BYTES_WITHOUT_A_NOTE:
                self.values += (
                    _around(call, f"({{ {ADDRESS}{PASSED_AT}{at}; ", "; })"), _with_the_value(arguments[at], f"{PASSED_AT}{at} = {NOW};"),
                    _with_the_value(arguments[library.length], f"{STORED}({PASSED_AT}{at}, {NOW});"),
                )

    def _share(self, name: str, arguments: list[dict]) -> None:
        operation = name.removeprefix("__atomic_")
        counted = 2 if operation == "compare_exchange_n" else PLACES_OF_AN_ATOMIC_ACCESS.get(operation, 1)
        self.values += (_at_the_pointer(pointer, f"{SHARED}({OF_THE_PLACE});") for pointer in arguments[:counted])

    def _member_of_a_value(self, member: dict) -> None:
        holder = member
        while holder["kind"] == MEMBER:
            [holder] = inner(holder)
            self.holders.add(id(holder))
        if is_an_array(member) or self._is_whole(member):
            self._doubt(PART_OF_A_RESULT, member)
        elif is_a_pointer(member):
            self.places += (
                _around(member, f"({{ {NO_VALUE}(); __auto_type {NOW} = (", f"; {READ}({PLACE}); *{PLACE}; }})"),
                _behind(holder, f"); {_copied_to(f'&{NOW}')} __auto_type {PLACE} = &{NOW}"),
            )

    def _refuse_parts(self, parts: list[dict]) -> None:
        for part in parts:
            if self._is_whole(part) and part["kind"] != INITIALISER_LIST and part["kind"] != "ImplicitValueInitExpr":
                self._doubt(PART_OF_A_VALUE, part)

    def _load(self, load: dict) -> None:
        [lvalue] = inner(load)
        if self._bit_field(lvalue) is not None or self._is_kept_apart(lvalue):
            return
        if without_parentheses(lvalue)["kind"] == COMPOUND_LITERAL:
            self.values.append(_with_the_value(load, f"{NO_VALUE}();"))
        elif is_a_pointer(load) or id(load) in self.cast_to_pointers:
            self.places.append(_at_the_place(lvalue, f"{READ}({PLACE});"))
        elif self._is_whole(load) or id(load) in self.followed:
            self.places.append(_at_the_place(lvalue, f"{VALUE}({OF_THE_PLACE});"))


def watched_code(unit: Unit) -> WatchedCode:
    return _Unit(unit).read()
