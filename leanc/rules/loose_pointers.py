from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Sequence
from enum import Enum
from itertools import chain, combinations, islice, permutations, product, repeat
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY, PLACE_KEY, RECORD_DECL, TYPEDEF_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, MEMBER, PARAMETER_DECL, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, VARIABLE_ARGUMENT, Unit,
    called_function, inner, nodes, taken_addresses,
)
from leanc.rules.clang_tree import CASTS, COMPOUND_ASSIGNMENT, CONSTANT_EXPR, INITIALISER_LIST, PARENTHESES, children, without_casts, without_parentheses
from leanc.rules.known_forms import ATOMIC_ACCESS, LIBRARY, Doubt, Library, Result, Writes, library_function
from leanc.rules.made_pointers import NOTHING, UNKNOWN, Flow, Form, Graph, Maker, Origins, kept, member_of, memory_of, parameter_of, result_of
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.place_types import (
    BYTES, FUNCTION, UNKNOWN_TYPE, VOID, Shapes, TypesOfAFile, behind, bytes_of_a_number, element, is_a_pointer_type, is_whole, lies_in_the_rows_of, members_of, shown,
)
from leanc.rules.pointer_bytes import COPIERS, UNION, fields_of
from leanc.rules.pointer_checks import INTEGER_TO_POINTER, code_run_by_assumptions
from leanc.rules.pointer_sources import ASSIGNMENT, OTHER_TYPE, is_a_pointer, start_value
from leanc.rules.reached_code import reached_declarations
from leanc.rules.whole_pointers import as_a_count

__all__ = ["Loose", "loose_pointers"]

BYTE, RETURN, PRODUCT, INTEGER_LITERAL, A_POINTER, BYTES_OF_A_POINTER = "char", "ReturnStmt", "*", "IntegerLiteral", "void*", 8
COMPARED = frozenset({"==", "!=", "<", "<=", ">", ">=", "-"})
PACKED, ALIGNED = frozenset({"PackedAttr", "MaxFieldAlignmentAttr"}), frozenset({"AlignedAttr"})
WRITTEN_BY_LENGTH = frozenset({Writes.A_TEXT, Writes.BYTES, Writes.COPIED_BYTES})


class Loose(Enum):
    MADE_BY_NOTHING_KNOWN = "Lean C does not know for which object the pointer that is used here was made"
    MADE_FOR_ANOTHER_TYPE = "a pointer that was made for {made} is used here as a pointer to {wanted}"
    MOVED_BY_ANOTHER_TYPE = "a pointer that was made for {made} moved by the size of another type before it is used here"
    WRITTEN_BEHIND_A_PART = "this call writes by a length, and {wanted} is only a part of the record there"
    MOVED_OUT_OF_A_MEMBER = "a pointer to one member ({made}) may move to the members beside it"
    WITHOUT_A_CHECK = "a pointer into an array of a struct is used here where no check holds it in the array"
    BLOCK_OF_SEVERAL_TYPES = "one block of the heap is used as {made} and as {wanted}"
    MEMBERS_OF_A_UNION = "a union holds a pointer beside something that is no whole number and no pointer"
    IN_A_PACKED_RECORD = "a pointer, or a number that may hold one, stands in a packed type"
    BYTES_OF_A_POINTER = "this call may write a part of a pointer in {wanted}"
    COPIED_AS_ANOTHER_TYPE = "this call copies {made} to {wanted}, and one of them holds a pointer"
    PASSED_AS_ANOTHER_TYPE = "this call passes a pointer to a function that takes {wanted}"
    VARIABLE_ARGUMENT = "a pointer is read as the next argument, whatever type the caller gave"
    UNKNOWN_RECORD = "Lean C cannot read the members of {wanted}"
    NESTED_TOO_DEEPLY = "an expression is nested too deeply to be read"

    def about(self, made: str, wanted: str) -> str:
        first, second = shown(made), shown(wanted)
        is_another = first == second and "{made}" in self.value and second.startswith("`")
        return self.value.format(made=first, wanted=f"another {second}" if is_another else second)


class _Use(NamedTuple):
    flows: tuple[Flow, ...]
    wanted: str
    node: dict
    writes: Writes | None = None

    def moves(self, maker: Maker) -> Maker:
        return maker.moved(element(self.wanted)) if self.writes in WRITTEN_BY_LENGTH else maker


class _Seen(NamedTuple):
    wanted: str
    steps: frozenset[str]
    is_cleared: bool
    line: tuple[str, int]


class _Call(NamedTuple):
    block: str
    callee: tuple[Flow, ...]
    node: dict


def _is_as_long_as_a_pointer(place: str) -> bool:
    return element(place) == place and is_whole(place)


def _start_of(argument: dict) -> dict:
    while argument["kind"] == PARENTHESES or (argument["kind"] in CASTS and argument["castKind"] in (OTHER_TYPE, "NoOp")):
        [argument] = inner(argument)
    return argument


def _is_a_cleared_block(call: dict) -> bool:
    return call["kind"] == CALL and called_function(call) == "calloc"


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
        self.functions = {name for unit in units for name in unit.functions.keys() - unit.static_functions}
        self.reached, self.assumed = reached_declarations(units), set(map(id, code_run_by_assumptions(units)))
        self.parameters: dict[str, dict[str, str]] = {}
        self.functions_as_values: set[str] = set()
        self.uses: list[_Use] = []
        self.calls: list[_Call] = []
        self.found: set[Doubt] = set()
        files = [TypesOfAFile(unit.declarations, self.shapes, number) for number, unit in enumerate(units)]
        codes = [_Code(self, unit, files[number], number) for number, unit in enumerate(units)]
        self.shapes.numbers_hold_pointers = any([code.makes_a_pointer_of_a_number() for code in codes])
        for code in codes:
            code.read()
        read = set().union(*(code.read_members for code in codes))
        for code in codes:
            code.look_at_records(read)

    def note(self, loose: Loose, node: dict, made: str = "", wanted: str = "") -> None:
        self.found.add(Doubt.about(loose.about(made, wanted), node))

    def _is_of_its_type(self, maker: Maker, wanted: str) -> bool:
        place, is_a_variable = maker.place, maker.form is Form.WHOLE
        if any(map(self.shapes.is_unknown, (place, wanted))):
            return False
        if not self.shapes.holds_a_pointer(place) and (wanted in BYTES or (is_a_variable and not self.shapes.holds_a_pointer(wanted))):
            return True
        is_one_type = self.shapes.are_one_type(place, wanted) and (is_a_variable or lies_in_the_rows_of(wanted, place))
        return is_one_type or self.shapes.is_the_first_member(wanted, place)

    def _is_moved_by_its_type(self, maker: Maker, wanted: str) -> bool:
        holds_a_pointer = self.shapes.holds_a_pointer
        if maker.form is Form.WHOLE and not holds_a_pointer(maker.place) and not holds_a_pointer(wanted):
            return True
        counts_bytes = wanted in BYTES and not holds_a_pointer(maker.place)
        return all(self.shapes.are_one_type(step, maker.place) or (counts_bytes and step in (*BYTES, VOID)) for step in maker.steps)

    def _why_loose(self, use: _Use, maker: Maker) -> Loose | None:
        if maker.form is Form.UNKNOWN:
            return Loose.MADE_BY_NOTHING_KNOWN
        if not self._is_of_its_type(maker, use.wanted):
            return Loose.MADE_FOR_ANOTHER_TYPE
        if (maker.form is Form.PART and maker.steps) or not self._is_moved_by_its_type(maker, use.wanted):
            if use.writes in WRITTEN_BY_LENGTH:
                return Loose.WRITTEN_BEHIND_A_PART
            return Loose.MOVED_OUT_OF_A_MEMBER if maker.form is Form.PART else Loose.MOVED_BY_ANOTHER_TYPE
        has_no_check = use.writes is Writes.ONE_UNCHECKED_ELEMENT or maker.was_a_number
        return Loose.WITHOUT_A_CHECK if maker.form is Form.ELEMENT and maker.steps and has_no_check else None

    def _makers_in_use(self) -> Iterator[tuple[_Use, Maker]]:
        used = ((use, use.moves(maker)) for use in self.uses for flow in use.flows for maker in self.graph.of(flow))
        return ((use, maker) for use, maker in used if maker.form is not Form.NOTHING)

    def _blocks_as_used(self) -> Iterator[set[_Seen]]:
        seen: defaultdict[str, set[_Seen]] = defaultdict(set)
        for use, maker in self._makers_in_use():
            if maker.form is Form.BLOCK:
                seen[maker.place].add(_Seen(element(use.wanted), maker.steps, use.writes is Writes.BYTES, tuple(use.node.get(PLACE_KEY, ("", 0)))))
        for block in self.graph.blocks:
            own = seen.get(block, set()) | seen.get(kept(block), set())
            for before in ("", *self.graph.names_before(block)) if own else ():
                yield own | seen.get(kept(before), set()) | {one for one in seen.get(before, ()) if not one.is_cleared}

    def _joins_memory(self) -> bool:
        used: defaultdict[str, set[str]] = defaultdict(set)
        for use, maker in self._makers_in_use():
            if maker.form is not Form.BLOCK:
                used[maker.place] |= {element(use.wanted), element(maker.place)}
        together = chain(used.values(), ({one.wanted for one in seen} for seen in self._blocks_as_used()))
        whole = ({memory_of(place): place for place in places if self.shapes.carries(place)} for places in together)
        return any([self.graph.join_all(places) for places in whole if len(places) > 1])

    def _pass(self, call: _Call, at: int, parameter: str, place: str) -> bool:
        argument, carries = parameter_of(call.block, at), self.shapes.carries(place)
        is_given = self.graph.is_given(argument)
        if is_given and not carries:
            self.note(Loose.PASSED_AS_ANOTHER_TYPE, call.node, wanted=place)
        return carries and self.graph.add(parameter, (Flow(argument) if is_given else UNKNOWN,))

    def _link(self, call: _Call, function: str) -> bool:
        gives = result_of(call.block)
        if function in self.parameters:
            given = [self._pass(call, at, carrier, place) for at, (carrier, place) in enumerate(self.parameters[function].items())]
            return any([*given, self.graph.add(gives, (Flow(result_of(function), call=call.block),) if self.graph.is_given(result_of(function)) else ())])
        new, result = Flow(Maker(Form.BLOCK, call.block)), LIBRARY[function].result if function in LIBRARY else Result.UNKNOWN
        known = {Result.A_NEW_BLOCK: (new,), Result.A_MOVED_BLOCK: (new, Flow(parameter_of(call.block, 0)))}
        return self.graph.add(gives, known.get(result, (UNKNOWN,)))

    def _links_calls(self) -> bool:
        called = ((call, maker) for call in self.calls for flow in call.callee for maker in self.graph.of(flow) if maker.form is not Form.NOTHING)
        return any([self._link(call, function) for call, maker in called for function in ({maker.place} if maker.form is Form.CODE else self.functions_as_values)])

    def _takes_what_nobody_passes(self) -> bool:
        pointers = [(name, behind(place)) for parameters in self.parameters.values() for name, place in parameters.items() if is_a_pointer_type(place)]
        return any([self.graph.add(name, (Flow(Maker(Form.WHOLE, place)),)) for name, place in pointers if not self.graph.is_given(name)])

    def _finds_pointers_that_nothing_made(self) -> bool:
        read = chain((use.flows for use in self.uses), (call.callee for call in self.calls))
        return self.graph.finds_pointers_that_nothing_made(chain.from_iterable(read))

    def _is_in(self, member: str, place: str) -> bool:
        return self.shapes.are_one_type(member, place) or self.shapes.is_the_first_member(member, place)

    def _look_at_a_block(self, seen: set[_Seen]) -> None:
        used, steps = sorted({one.wanted for one in seen}), sorted(frozenset().union(*(one.steps for one in seen)))
        if any(map(self.shapes.holds_a_pointer, used)):
            laid_over = (pair for pair in combinations(used, 2) if not (self._is_in(*pair) or self._is_in(*reversed(pair))))
            moved = (pair for pair in product(used, steps) if not self._is_in(*pair))
            for made, wanted in islice(chain(laid_over, moved), 1):
                line = min(one.line for one in seen if wanted in (one.wanted, *one.steps))
                self.found.add(Doubt(Loose.BLOCK_OF_SEVERAL_TYPES.about(made, wanted), line))

    def doubts(self) -> list[Doubt]:
        self._links_calls()
        self.graph.solve()
        while self._links_calls() or self._takes_what_nobody_passes() or self._joins_memory() or self._finds_pointers_that_nothing_made():
            self.graph.solve()
        for use, maker in self._makers_in_use():
            why = None if maker.form is Form.BLOCK else self._why_loose(use, maker)
            if why is not None:
                self.note(why, use.node, maker.place, use.wanted)
        for seen in self._blocks_as_used():
            self._look_at_a_block(seen)
        return sorted(self.found, key=lambda doubt: (doubt.why == Loose.MADE_BY_NOTHING_KNOWN.value, doubt.place or ("", 0), doubt.why))


class _Code:
    def __init__(self, program: _Program, unit: Unit, types: TypesOfAFile, number: int) -> None:
        self.program, self.shapes, self.graph, self.unit = program, program.shapes, program.graph, unit
        self.functions = program.functions | unit.functions.keys()
        self.origins = Origins(program.graph, types, unit, number, self.functions)
        self.read_members: set[str | None] = set()
        self.not_read: set[int] = set()
        self.typed_blocks: set[int] = set()
        self.cleared: set[str] = set()

    def _reached(self) -> Iterator[dict]:
        for declaration in self.unit.declarations:
            if declaration["kind"] not in (FUNCTION_DECL, VAR_DECL) or id(declaration) in self.program.reached:
                self.origins.enter(declaration)
                yield declaration

    def carries(self, node: dict) -> bool:
        return self.shapes.carries(self.origins.type_of(node))

    def _places_that_share_their_bytes(self, node: dict) -> list[str]:
        if node.get("tagUsed") == UNION:
            return list(map(self.origins.type_of, fields_of(node)))
        if node.get("castKind") == OTHER_TYPE and is_a_pointer(node):
            return [behind(self.origins.type_of(part)) for part in (node, *inner(node))]
        return list(map(self._pointee, inner(node)[1:3])) if node["kind"] == CALL and called_function(node) in COPIERS else []

    def makes_a_pointer_of_a_number(self) -> bool:
        for node in chain.from_iterable(map(nodes, self._reached())):
            holds_pointers = {is_a_pointer_type(place) for place in self._places_that_share_their_bytes(node) if is_whole(place)}
            if node.get("castKind") == INTEGER_TO_POINTER or len(holds_pointers) > 1:
                return True
        return False

    def read(self) -> None:
        for declaration in self._reached():
            if declaration["kind"] == VAR_DECL:
                self.origins.declare(declaration, is_at_file_scope=True)
            if declaration["kind"] == FUNCTION_DECL:
                self._declare_a_function(declaration)
            self._read_code(declaration)

    def _declare_a_function(self, declaration: dict) -> None:
        function = self.origins.function
        self.graph.seen_by[result_of(function)] = {function}
        parameters = {parameter["id"]: parameter for parameter in inner(declaration) if parameter["kind"] == PARAMETER_DECL}
        names = {key: parameter_of(function, at) for at, key in enumerate(parameters)}
        self.origins.variables |= names
        if declaration[NAME_KEY] in self.unit.functions:
            self.program.parameters[function] = {names[key]: self.origins.type_of(parameter) for key, parameter in parameters.items()}

    def _read_code(self, declaration: dict) -> None:
        code = list(nodes(declaration))
        for node in (node for node in code if node["kind"] == VAR_DECL and node is not declaration):
            self.origins.declare(node, is_at_file_scope=False)
        for taken in taken_addresses(declaration):
            place = without_parentheses(*inner(taken))
            if _is_reached_through_a_pointer(place) and place["kind"] != MEMBER and taken.get("castKind") != ARRAY_DECAY:
                self.not_read.add(id(place))
            if self.carries(place):
                self.graph.join(self.origins.place(place), memory_of(self.origins.type_of(place)))
        for node in code:
            if node.get("castKind") == LOAD and not self.shapes.holds_a_pointer(self.origins.type_of(node)):
                self.not_read.add(id(_access_behind(*inner(node))))
        called = {id(without_casts(inner(node)[0])) for node in code if node["kind"] == CALL}
        for node in code:
            if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL and id(node) not in called:
                self.program.functions_as_values.add(self.origins.key_of(node["referencedDecl"][NAME_KEY]))
            self._note_values(node)
            if _is_reached_through_a_pointer(node) and id(node) not in self.not_read:
                self._use(node)

    def _use(self, access: dict) -> None:
        pointers = list(filter(is_a_pointer, inner(access)))
        wanted = behind(self.origins.type_of(pointers[0])) if pointers else UNKNOWN_TYPE
        flows = self.origins.behind_an_index(access) if access["kind"] == SUBSCRIPT else self.origins.made(pointers[0]) if pointers else (UNKNOWN,)
        if wanted != FUNCTION:
            self.program.uses.append(_Use(tuple(flows), wanted, access))

    def _note_values(self, node: dict) -> None:
        kind, opcode, parts = node["kind"], node.get("opcode"), inner(node)
        if kind == MEMBER:
            self.read_members.add(self.origins.members.get(node.get("referencedMemberDecl")))
        elif kind == BINARY_OPERATOR and opcode == ASSIGNMENT and self.carries(node):
            self.graph.add(self.origins.place(parts[0]), self.origins.made(parts[1]))
        elif kind == BINARY_OPERATOR and opcode in COMPARED and id(node) in self.program.assumed and all(map(self.carries, parts)):
            for pointer, other in permutations(map(self.origins.made, parts)):
                self._is_chosen_as(pointer, other)
        elif (kind == COMPOUND_ASSIGNMENT or opcode in STEPS) and self.carries(node):
            self.graph.add(self.origins.place(parts[0]), (self.origins.step_of(parts[0]) if is_a_pointer(node) else UNKNOWN,))
        elif kind == VAR_DECL:
            for value in start_value(node):
                self._start(self.origins.variables[node["id"]], value)
            if self.origins.starts_as_zero(node):
                self._clear(self.origins.variables[node["id"]], self.origins.type_of(node))
        elif node.get("castKind") == OTHER_TYPE and is_a_pointer(node) and _is_a_cleared_block(_start_of(node)):
            self.typed_blocks.add(id(_start_of(node)))
            self._clear(memory_of(self._handed_over(node)), self._handed_over(node))
        elif kind == COMPOUND_LITERAL:
            self._start(self.origins.literal(node), parts[0])
        elif kind == RETURN and parts and self.carries(parts[0]):
            self.graph.add(result_of(self.origins.function), self.origins.made(parts[0]))
        elif kind == CALL:
            self._call(node)
        elif kind == VARIABLE_ARGUMENT and self.shapes.holds_a_pointer(self.origins.type_of(node)):
            self.program.note(Loose.VARIABLE_ARGUMENT, node)
        elif kind == ATOMIC_ACCESS:
            pointers = list(filter(is_a_pointer, parts))
            self._run_library_code(node, Library(dict.fromkeys(range(len(pointers)), Writes.ONE_UNCHECKED_ELEMENT)), pointers)

    def _clear(self, carrier: str, place: str) -> None:
        if self.shapes.carries(place):
            self.graph.add(carrier, (NOTHING,))
        elif element(place) not in self.cleared:
            self.cleared.add(element(place))
            for member, inside in self.origins.types.members_inside(element(place)):
                self._clear(member_of(element(place), member), inside)

    def _is_chosen_as(self, pointer: tuple[Flow, ...], other: tuple[Flow, ...]) -> None:
        for read in pointer:
            if not isinstance(read.origin, Maker):
                self.graph.add(read.origin, (flow._replace(steps=flow.steps | read.steps) for flow in other if flow is not NOTHING))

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
            return iter((self.origins.members.get(values["field"]["id"], memory_of(UNKNOWN_TYPE)),))
        if shape is not None:
            return (member_of(place, field.name) for field in shape.fields)
        if element(place) == place and not is_whole(place):
            self.program.note(Loose.UNKNOWN_RECORD, values, wanted=place)
        return repeat(carrier)

    def _call(self, call: dict) -> None:
        name, arguments = called_function(call), inner(call)[1:]
        if name is not None and name not in self.functions:
            library = library_function(call)
            if library is not None:
                self._run_library_code(call, library, arguments)
            self.graph.has_cleared_blocks |= _is_a_cleared_block(call) and id(call) not in self.typed_blocks
            return
        block = self.origins.named_by(call)
        self.graph.seen_by[result_of(block)] = {self.origins.function}
        self.program.calls.append(_Call(block, self.origins.made(inner(call)[0]), call))
        for at, argument in enumerate(arguments):
            if self.carries(argument):
                self.graph.add(parameter_of(block, at), self.origins.made(argument))

    def _run_library_code(self, call: dict, library: Library, arguments: list[dict]) -> None:
        length = None if library.length is None else arguments[library.length]
        for at, writes in library.writes.items():
            self._write(call, arguments[at], writes, length)
            if writes is Writes.BYTES:
                self._clear(self._object_of(arguments[at]), self._pointee(arguments[at]))
                self.graph.has_cleared_blocks |= self.origins.type_of(_start_of(arguments[at])) == A_POINTER
            if self.shapes.carries(self._handed_over(arguments[at])) and writes not in WRITTEN_BY_LENGTH:
                held = library.keeps_a_place_of
                self.graph.add(self._object_of(arguments[at]), (UNKNOWN,) if held is None else self.origins.moved(arguments[held]))
        if library.copied_from is not None:
            self._copy(call, arguments[0], arguments[library.copied_from], length)

    def _handed_over(self, argument: dict) -> str:
        place = behind(self.origins.type_of(argument))
        return BYTE if place == VOID else place

    def _pointee(self, argument: dict) -> str:
        return self._handed_over(_start_of(argument))

    def _object_of(self, argument: dict) -> str:
        start = _start_of(argument)
        is_an_address = start.get("opcode") == ADDRESS_OF or start.get("castKind") == ARRAY_DECAY
        return self.origins.place(*inner(start)) if is_an_address else memory_of(self._handed_over(argument))

    def _write(self, call: dict, argument: dict, writes: Writes, length: dict | None) -> None:
        wanted = self._pointee(argument) if length is not None and writes in WRITTEN_BY_LENGTH else self._handed_over(argument)
        measured = "" if length is None else self._measured(length)
        is_one = measured == wanted or (_is_as_long_as_a_pointer(measured) and _is_as_long_as_a_pointer(wanted)) or self._is_inside_a_number(length, wanted)
        self.program.uses.append(_Use(self.origins.made(argument), wanted, call, Writes.ONE_ELEMENT if is_one else writes))
        if length is not None and self.shapes.holds_a_pointer(wanted) and not (is_one or self._counts(length, wanted) or self._is_checked(wanted)):
            self.program.note(Loose.BYTES_OF_A_POINTER, call, wanted=wanted)

    def _copy(self, call: dict, target: dict, source: dict, length: dict) -> None:
        places = [self._pointee(target), self._pointee(source)]
        if self.shapes.holds_a_pointer(places[1]):
            self._write(call, source, Writes.COPIED_BYTES, length)
        if all(map(self.shapes.carries, places)):
            self.graph.join_all({self._object_of(argument): place for argument, place in zip((target, source), places)})
        elif self.shapes.holds_a_pointer(places[0]) and element(places[0]) != element(places[1]):
            self.program.note(Loose.COPIED_AS_ANOTHER_TYPE, call, places[1], places[0])

    def _is_inside_a_number(self, length: dict | None, place: str) -> bool:
        length, size = length and as_a_count(length), bytes_of_a_number(place)
        if length is None or size is None or self.shapes.holds_a_pointer(place):
            return False
        written = int(length["value"]) if length["kind"] == INTEGER_LITERAL else bytes_of_a_number(self._measured(length))
        return written is not None and written <= size

    def _measured(self, length: dict) -> str:
        length = as_a_count(length)
        if length["kind"] == INTEGER_LITERAL:
            pointers, rest = divmod(int(length["value"]), BYTES_OF_A_POINTER)
            return "" if rest else f"{A_POINTER}[{pointers}]" if pointers > 1 else A_POINTER
        if length["kind"] != UNEVALUATED or length[NAME_KEY] != "sizeof":
            return ""
        return self.origins.type_of({"type": length["argType"]} if "argType" in length else children(length)[0])

    def _counts(self, length: dict, place: str) -> bool:
        length, measured = as_a_count(length), self._measured(length)
        if length["kind"] == BINARY_OPERATOR and length["opcode"] == PRODUCT:
            return any(self._counts(factor, place) for factor in inner(length))
        return element(measured) == element(place) or is_whole(measured)

    def _is_checked(self, place: str) -> bool:
        return is_a_pointer_type(place) or (self.origins.file.is_one_named_record(place) and self._sees_every_pointer(place))

    def _sees_every_pointer(self, place: str) -> bool:
        if is_a_pointer_type(place) or not self.shapes.holds_a_pointer(place):
            return True
        shape = self.shapes.of(place)
        return shape is not None and shape.tag != UNION and all(field.name and self._sees_every_pointer(field.place) for field in shape.fields)

    def look_at_records(self, read: set[str | None]) -> None:
        for declaration in self._reached():
            for node in nodes(declaration):
                if node["kind"] == RECORD_DECL and self.shapes.holds_a_pointer(self.origins.types.place_of(node)):
                    self._join_members(node, read)
                    if any(part["kind"] in PACKED for holder in (node, *fields_of(node)) for part in inner(holder)):
                        self.program.note(Loose.IN_A_PACKED_RECORD, node)
                elif node["kind"] == TYPEDEF_DECL and self.shapes.holds_a_pointer(self.origins.type_of(node)) and any(part["kind"] in ALIGNED for part in inner(node)):
                    self.program.note(Loose.IN_A_PACKED_RECORD, node)

    def _join_members(self, record: dict, read: set[str | None]) -> None:
        members = [(self.origins.members[field["id"]], self.origins.type_of(field), field["id"] in self.origins.bit_fields) for field in members_of(record)]
        if record["tagUsed"] != UNION:
            return
        whole = {member: place for member, place, is_a_part in members if self.shapes.carries(place) and not is_a_part}
        self.graph.join_all(whole)
        used = {(place, is_a_part): member in whole for member, place, is_a_part in members if member in read}
        if len(used) > 1 and not all(used.values()):
            self.program.note(Loose.MEMBERS_OF_A_UNION, record)


def loose_pointers(units: Sequence[Unit]) -> list[Doubt]:
    try:
        return _Program(units).doubts()
    except RecursionError:
        return [Doubt(Loose.NESTED_TOO_DEEPLY.value)]
