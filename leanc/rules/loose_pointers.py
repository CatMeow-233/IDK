from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Sequence
from enum import Enum
from itertools import combinations, repeat
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, MEMBER, PARAMETER_DECL, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, VARIABLE_ARGUMENT, Unit,
    called_function, inner, nodes, taken_addresses,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, CASTS, COMPOUND_ASSIGNMENT, CONSTANT_EXPR, INITIALISER_LIST, PARENTHESES, children, without_casts, without_parentheses
from leanc.rules.known_forms import ATOMIC_ACCESS, LIBRARY, Library, Result, Writes, library_function
from leanc.rules.made_pointers import ANY_FUNCTION, ANYWHERE, UNKNOWN, Flow, Form, Graph, Maker, Origins, member_of, memory_of, parameter_of, result_of
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.place_types import BYTES, UNKNOWN_TYPE, VOID, PlaceTypes, Shapes, behind, element, has_a_name, is_a_pointer_type, is_a_row_of, is_whole
from leanc.rules.pointer_bytes import COPIERS, UNION, fields_of
from leanc.rules.pointer_checks import INTEGER_TO_POINTER
from leanc.rules.pointer_sources import ASSIGNMENT, OTHER_TYPE, is_a_pointer, start_value

__all__ = ["Loose", "loose_pointers"]

BYTE, RETURN, PRODUCT, INTEGER_LITERAL, A_POINTER, BYTES_OF_A_POINTER = "char", "ReturnStmt", "*", "IntegerLiteral", "void*", 8
NEW_BLOCK = Flow(Maker(Form.BLOCK, "a block of a function that is called through a pointer"))


class Loose(Enum):
    USED_AS_ANOTHER_TYPE = "a pointer is used as another type than the place that it was made for, or behind that place"
    BLOCK_OF_SEVERAL_TYPES = "one block of the heap is used as two types, and one of them holds a pointer"
    MEMBERS_OF_A_UNION = "a union holds a pointer beside something that is no whole number and no pointer"
    BYTES_OF_A_POINTER = "a library function may write a part of a pointer"
    COPIED_AS_ANOTHER_TYPE = "a library function copies a pointer to a place of another type"
    VARIABLE_ARGUMENT = "a pointer is read as the next argument, whatever type the caller gave"
    UNKNOWN_RECORD = "an initialiser belongs to a record whose members are not known"
    NESTED_TOO_DEEPLY = "an expression is nested too deeply to be read"


class _Use(NamedTuple):
    flows: tuple[Flow, ...]
    wanted: str
    writes: Writes | None = None


def _is_a_parameter(declaration: dict) -> bool:
    return declaration["kind"] == PARAMETER_DECL


def _is_as_long_as_a_pointer(place: str) -> bool:
    return element(place) == place and is_whole(place)


def _start_of(argument: dict) -> dict:
    while argument["kind"] == PARENTHESES or (argument["kind"] in CASTS and argument["castKind"] in (OTHER_TYPE, "NoOp")):
        [argument] = inner(argument)
    return argument


def _is_reached_through_a_pointer(node: dict) -> bool:
    if node["kind"] == SUBSCRIPT or (node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE):
        return any(is_a_pointer(part) and without_parentheses(part).get("castKind") != ARRAY_DECAY for part in inner(node))
    return bool(node.get("isArrow"))


def _access_behind(lvalue: dict) -> dict | None:
    lvalue = without_parentheses(lvalue)
    while not _is_reached_through_a_pointer(lvalue):
        arrays = (part for part in map(without_parentheses, inner(lvalue)) if part.get("castKind") == ARRAY_DECAY)
        array = next(arrays, None)
        if array is None and lvalue["kind"] != MEMBER:
            return None
        lvalue = without_parentheses(*inner(lvalue if array is None else array))
    return lvalue


class _Program:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.shapes, self.graph = Shapes(), Graph()
        self.functions = {name: function for unit in units for name, function in unit.functions.items() if name not in unit.static_functions}
        self.uses: list[_Use] = []
        self.found: set[Loose] = set()
        self.used_as: defaultdict[str, set[tuple[str, frozenset[str]]]] = defaultdict(set)
        types = [PlaceTypes(unit, self.shapes, number) for number, unit in enumerate(units)]
        codes = [_Code(self, unit, types[number], number) for number, unit in enumerate(units)]
        self.shapes.numbers_hold_pointers = any(code.makes_a_pointer_of_a_number() for code in codes)
        for code in codes:
            code.read()
        for code in codes:
            code.join_members_of_unions({member for one in codes for member in one.read_members})

    def _stays(self, maker: Maker, *, is_a_byte: bool) -> bool:
        is_one_step = all(self.shapes.are_one_type(step, maker.place) or (is_a_byte and step in (*BYTES, VOID)) for step in maker.steps)
        return not maker.steps or (maker.form is not Form.PART and is_one_step)

    def is_made_for(self, maker: Maker, wanted: str) -> bool:
        place, holds_a_pointer = maker.place, self.shapes.holds_a_pointer
        if any(map(self.shapes.is_unknown, (place, wanted))):
            return False
        if maker.form is Form.WHOLE and not holds_a_pointer(place) and not holds_a_pointer(wanted):
            return True
        is_a_byte = wanted in BYTES and not holds_a_pointer(place)
        is_one_type = is_a_row_of(wanted, place) or (self.shapes.are_one_type(place, wanted) and (maker.form is Form.WHOLE or self.shapes.carries(place)))
        return (is_a_byte or is_one_type or self.shapes.is_the_first_member(wanted, place)) and self._stays(maker, is_a_byte=is_a_byte)

    def _is_loose(self, use: _Use, maker: Maker) -> bool:
        if use.writes in (Writes.A_TEXT, Writes.BYTES):
            maker = maker.moved(element(use.wanted))
        if maker.form is Form.BLOCK:
            self.used_as[maker.place].add((element(use.wanted), maker.steps))
            return False
        has_no_check = use.writes is Writes.ONE_UNCHECKED_ELEMENT or maker.was_a_number
        is_unchecked = maker.form is Form.ELEMENT and maker.steps != frozenset() and has_no_check
        return is_unchecked or not self.is_made_for(maker, use.wanted)

    def _joins_memory(self) -> bool:
        used: defaultdict[str, set[str]] = defaultdict(set)
        for use, maker in self._makers_in_use():
            used[maker.place] |= {element(use.wanted), *(() if maker.form is Form.BLOCK else (element(maker.place),))}
        whole = ({memory_of(place): place for place in places if self.shapes.carries(place)} for places in used.values())
        return any([self.graph.join_all(places) for places in whole if len(places) > 1])

    def _makers_in_use(self) -> Iterator[tuple[_Use, Maker]]:
        return ((use, maker) for use in self.uses for flow in use.flows for maker in self.graph.of(flow))

    def _is_in(self, member: str, place: str) -> bool:
        return self.shapes.are_one_type(member, place) or self.shapes.is_the_first_member(member, place)

    def _is_one_block_of_several_types(self, used: set[tuple[str, frozenset[str]]]) -> bool:
        places, steps = {wanted for wanted, _ in used}, frozenset().union(*(steps for _, steps in used))
        is_one_type = all(self._is_in(first, second) or self._is_in(second, first) for first, second in combinations(places, 2))
        return any(map(self.shapes.holds_a_pointer, places)) and not (is_one_type and all(self._is_in(place, step) for place in places for step in steps))

    def loose(self) -> set[Loose]:
        self.graph.solve()
        while self.graph.finds_blocks_that_leave_their_function() or self._joins_memory():
            self.graph.solve()
        if any([self._is_loose(*used) for used in self._makers_in_use()]):
            self.found.add(Loose.USED_AS_ANOTHER_TYPE)
        if any(map(self._is_one_block_of_several_types, self.used_as.values())):
            self.found.add(Loose.BLOCK_OF_SEVERAL_TYPES)
        return self.found


class _Code:
    def __init__(self, program: _Program, unit: Unit, types: PlaceTypes, number: int) -> None:
        self.program, self.shapes, self.graph, self.unit = program, program.shapes, program.graph, unit
        self.functions = {**program.functions, **unit.functions}
        self.origins = Origins(program.graph, types, unit, number, set(self.functions))
        self.read_members: set[str] = set()
        self.not_read: set[int] = set()

    def carries(self, node: dict) -> bool:
        return self.shapes.carries(self.origins.type_of(node))

    def _places_that_share_their_bytes(self, node: dict) -> list[str]:
        if node.get("tagUsed") == UNION:
            return list(map(self.origins.type_of, fields_of(node)))
        if node.get("castKind") == OTHER_TYPE and is_a_pointer(node):
            return [behind(self.origins.type_of(part)) for part in (node, *inner(node))]
        return list(map(self._pointee, inner(node)[1:3])) if node["kind"] == CALL and called_function(node) in COPIERS else []

    def makes_a_pointer_of_a_number(self) -> bool:
        for node in self.unit.nodes():
            holds_pointers = {is_a_pointer_type(place) for place in self._places_that_share_their_bytes(node) if is_whole(place)}
            if node.get("castKind") == INTEGER_TO_POINTER or len(holds_pointers) > 1:
                return True
        return False

    def read(self) -> None:
        for declaration in self.unit.declarations:
            if declaration["kind"] == VAR_DECL:
                self.origins.declare(declaration, is_at_file_scope=True)
        for declaration in self.unit.declarations:
            is_a_function = declaration["kind"] == FUNCTION_DECL
            self.origins.function = self.origins.key_of(declaration[NAME_KEY]) if is_a_function else ""
            if is_a_function:
                self.graph.owners[result_of(self.origins.function)] = {self.origins.function}
                for at, parameter in enumerate(filter(_is_a_parameter, inner(declaration))):
                    self.origins.variables[parameter["id"]] = parameter_of(self.origins.function, at)
            self._read_code(declaration)

    def _read_code(self, declaration: dict) -> None:
        code = list(nodes(declaration))
        for node in (node for node in code if node["kind"] == VAR_DECL and node is not declaration):
            self.origins.declare(node, is_at_file_scope=False)
        for taken in taken_addresses(declaration):
            place = without_parentheses(*inner(taken))
            if _is_reached_through_a_pointer(place) and place["kind"] != MEMBER:
                self.not_read.add(id(place))
            if self.carries(place):
                self.graph.join(self.origins.place(place), memory_of(self.origins.type_of(place)))
        for node in code:
            if node.get("castKind") == LOAD and not self.shapes.holds_a_pointer(self.origins.type_of(node)):
                self.not_read.add(id(_access_behind(*inner(node))))
        called = {id(without_casts(inner(node)[0])) for node in code if node["kind"] == CALL}
        for node in code:
            self._note_values(node, is_called=id(node) in called)
            if _is_reached_through_a_pointer(node) and id(node) not in self.not_read:
                self._use(node)

    def _use(self, access: dict) -> None:
        pointers = list(filter(is_a_pointer, inner(access)))
        flows = self.origins.behind_an_index(access) if access["kind"] == SUBSCRIPT else self.origins.made(pointers[0]) if pointers else (UNKNOWN,)
        self.program.uses.append(_Use(tuple(flows), behind(self.origins.type_of(pointers[0])) if pointers else UNKNOWN_TYPE))

    def _note_values(self, node: dict, *, is_called: bool) -> None:
        kind, opcode, parts = node["kind"], node.get("opcode"), inner(node)
        if kind == MEMBER:
            self.read_members.add(self.origins.place(node))
        if kind == BINARY_OPERATOR and opcode == ASSIGNMENT and self.carries(node):
            self.graph.add(self.origins.place(parts[0]), self.origins.made(parts[1]))
        elif (kind == COMPOUND_ASSIGNMENT or opcode in STEPS) and self.carries(node):
            self.graph.add(self.origins.place(parts[0]), (self.origins.step_of(parts[0]) if is_a_pointer(node) else UNKNOWN,))
        elif kind == VAR_DECL:
            for value in start_value(node):
                self._start(self.origins.variables[node["id"]], value)
        elif kind == COMPOUND_LITERAL:
            self._start(self.origins.literal(node), parts[0])
        elif kind == RETURN and parts and self.carries(parts[0]):
            self.graph.add(result_of(self.origins.function), self.origins.made(parts[0]))
        elif kind == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL and not is_called:
            self._take_the_address_of_a_function(node["referencedDecl"][NAME_KEY])
        elif kind == CALL:
            self._call(node)
        elif kind == VARIABLE_ARGUMENT and self.shapes.holds_a_pointer(self.origins.type_of(node)):
            self.program.found.add(Loose.VARIABLE_ARGUMENT)
        elif kind == ATOMIC_ACCESS:
            pointers = list(filter(is_a_pointer, parts))
            self._run_library_code(Library(dict.fromkeys(range(len(pointers)), Writes.ONE_UNCHECKED_ELEMENT)), pointers)

    def _start(self, carrier: str, value: dict) -> None:
        while value["kind"] == CONSTANT_EXPR:
            [value] = inner(value)
        place = self.origins.type_of(value)
        if value["kind"] != INITIALISER_LIST:
            self.graph.add(carrier, self.origins.made(value) if self.shapes.carries(place) else ())
        elif self.shapes.holds_a_pointer(place):
            carriers = self._carriers_of(place, value, carrier)
            for part in inner(value):
                self._start(next(carriers, memory_of(UNKNOWN_TYPE)), part)

    def _carriers_of(self, place: str, values: dict, carrier: str) -> Iterator[str]:
        shape = self.shapes.of(place)
        if "field" in values:
            return iter((member_of(place, values["field"].get(NAME_KEY)),))
        if shape is not None:
            return (member_of(place, field.name) for field in shape.fields)
        if element(place) == place and not is_whole(place):
            self.program.found.add(Loose.UNKNOWN_RECORD)
        return repeat(carrier)

    def _take_the_address_of_a_function(self, name: str) -> None:
        function, key = self.functions.get(name), self.origins.key_of(name)
        if function is None and name in LIBRARY and LIBRARY[name].result in (Result.A_NEW_BLOCK, Result.A_MOVED_BLOCK):
            self.graph.note_a_block(NEW_BLOCK.origin.place, ANYWHERE)
            moved = (Flow(parameter_of(ANY_FUNCTION, 0)),) if LIBRARY[name].result is Result.A_MOVED_BLOCK else ()
            self.graph.add(result_of(ANY_FUNCTION), (NEW_BLOCK, *moved))
        elif function is not None:
            self.graph.join(result_of(key), result_of(ANY_FUNCTION))
            for at in range(sum(map(_is_a_parameter, inner(function)))):
                self.graph.join(parameter_of(key, at), parameter_of(ANY_FUNCTION, at))

    def _call(self, call: dict) -> None:
        name, arguments = called_function(call), inner(call)[1:]
        if name is None or name in self.functions:
            key = ANY_FUNCTION if name is None else self.origins.key_of(name)
            for at, argument in enumerate(arguments):
                if self.carries(argument):
                    self.graph.add(parameter_of(key, at), self.origins.made(argument))
            return
        library = library_function(call)
        if library is not None:
            self._run_library_code(library, arguments)

    def _run_library_code(self, library: Library, arguments: list[dict]) -> None:
        for at, writes in library.writes.items():
            self._write(arguments[at], writes, None if library.length is None else arguments[library.length])
            if self.shapes.carries(self._pointee(arguments[at])) and writes is not Writes.BYTES:
                kept = library.keeps_a_place_of
                self.graph.add(self._object_of(arguments[at]), (UNKNOWN,) if kept is None else self.origins.moved(arguments[kept]))
        if library.copied_from is not None:
            self._copy(arguments[0], arguments[library.copied_from], arguments[library.length])

    def _pointee(self, argument: dict) -> str:
        place = behind(self.origins.type_of(_start_of(argument)))
        return BYTE if place == VOID else place

    def _object_of(self, argument: dict) -> str:
        start = _start_of(argument)
        is_an_address = start.get("opcode") == ADDRESS_OF or start.get("castKind") == ARRAY_DECAY
        return self.origins.place(*inner(start)) if is_an_address else memory_of(self._pointee(argument))

    def _write(self, argument: dict, writes: Writes, length: dict | None = None) -> None:
        wanted = self._pointee(argument)
        measured = "" if length is None else self._measured(length)
        is_one = measured == wanted or (_is_as_long_as_a_pointer(measured) and _is_as_long_as_a_pointer(wanted))
        self.program.uses.append(_Use(tuple(self.origins.made(_start_of(argument))), wanted, Writes.ONE_ELEMENT if is_one else writes))
        if writes is Writes.BYTES and self.shapes.holds_a_pointer(wanted) and not (is_one or self._counts(length, wanted) or self._is_checked(wanted)):
            self.program.found.add(Loose.BYTES_OF_A_POINTER)

    def _copy(self, target: dict, source: dict, length: dict) -> None:
        places = [self._pointee(target), self._pointee(source)]
        if self.shapes.holds_a_pointer(places[1]):
            self._write(source, Writes.BYTES, length)
        if all(map(self.shapes.carries, places)):
            self.graph.join_all({self._object_of(argument): place for argument, place in zip((target, source), places)})
        elif self.shapes.holds_a_pointer(places[0]) and element(places[0]) != element(places[1]):
            self.program.found.add(Loose.COPIED_AS_ANOTHER_TYPE)

    def _measured(self, length: dict) -> str:
        length = without_casts(length)
        if length["kind"] == INTEGER_LITERAL:
            pointers, rest = divmod(int(length["value"]), BYTES_OF_A_POINTER)
            return "" if rest else f"{A_POINTER}[{pointers}]" if pointers > 1 else A_POINTER
        if length["kind"] != UNEVALUATED or length[NAME_KEY] != "sizeof":
            return ""
        return self.origins.type_of({"type": length["argType"]} if "argType" in length else children(length)[0])

    def _counts(self, length: dict, place: str) -> bool:
        length, measured = without_casts(length), self._measured(length)
        if length["kind"] == BINARY_OPERATOR and length["opcode"] == PRODUCT:
            return any(self._counts(factor, place) for factor in inner(length))
        return element(measured) == element(place) or is_whole(measured)

    def _is_checked(self, place: str) -> bool:
        return is_a_pointer_type(place) or (has_a_name(place) and self._sees_every_pointer(place))

    def _sees_every_pointer(self, place: str) -> bool:
        if is_a_pointer_type(place) or not self.shapes.holds_a_pointer(place):
            return True
        shape = self.shapes.of(place)
        return shape is not None and shape.tag != UNION and all(field.name and self._sees_every_pointer(field.place) for field in shape.fields)

    def join_members_of_unions(self, read: set[str]) -> None:
        for union in (node for node in self.unit.nodes() if node.get("tagUsed") == UNION and self.shapes.holds_a_pointer(self.origins.types.place_of(node))):
            members = {self.origins.members[field["id"]]: self.origins.type_of(field) for field in fields_of(union)}
            bits = {self.origins.members[field["id"]] for field in fields_of(union) if BIT_FIELD_MARK in field}
            whole = {member: place for member, place in members.items() if self.shapes.carries(place) and member not in bits}
            self.graph.join_all(whole)
            used = {member: place for member, place in members.items() if member in read}
            if len(set(used.values())) > 1 and not used.keys() <= whole.keys():
                self.program.found.add(Loose.MEMBERS_OF_A_UNION)


def loose_pointers(units: Sequence[Unit]) -> set[Loose]:
    try:
        return _Program(units).loose()
    except RecursionError:
        return {Loose.NESTED_TOO_DEEPLY}
