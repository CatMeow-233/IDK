from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from enum import Enum
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, RECORD_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, MEMBER, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, Unit, called_function, inner,
)
from leanc.rules.clang_tree import (
    COMPOUND_ASSIGNMENT, EXTENSION, INITIALISER_LIST, INT_BITS, PARENTHESES, spelled_type, without_casts, without_parentheses,
)
from leanc.rules.known_forms import Result, library_function
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.place_types import UNKNOWN_TYPE, PlaceTypes, behind, element, is_a_pointer_type, is_whole
from leanc.rules.pointer_bytes import fields_of
from leanc.rules.pointer_checks import INTEGER_TO_POINTER
from leanc.rules.pointer_sources import ASSIGNMENT, CONDITIONAL_WITHOUT_A_MIDDLE, NULL_POINTER, ONLY_THE_LAST, OTHER_TYPE, STATEMENT_EXPRESSION, is_a_pointer

__all__ = ["ANYWHERE", "ANY_FUNCTION", "OWN", "Flow", "Form", "Graph", "Maker", "Origins", "UNKNOWN", "member_of", "memory_of", "parameter_of", "result_of"]

NOTHING, NEGATIVE, OWN = "0", "-", ""
INTEGER_LITERAL, ENUM_CONSTANT = "IntegerLiteral", "EnumConstantDecl"
LITERALS, PARTS_OF_A_COMPLEX = frozenset({"StringLiteral", "PredefinedExpr"}), frozenset({"__real", "__imag"})
ANY_FUNCTION, ANYWHERE = "any function whose address is taken", "a function of the library"


class Form(Enum):
    WHOLE = "a variable, a literal or an object of the library"
    BLOCK = "a block of the heap"
    ELEMENT = "an array in a struct"
    PART = "one member of a struct"
    UNKNOWN = "a form that no table names"


class Maker(NamedTuple):
    form: Form
    place: str
    steps: frozenset[str] = frozenset()
    was_a_number: bool = False

    def moved(self, *steps: str) -> Maker:
        return self._replace(steps=self.steps.union(steps))


class Flow(NamedTuple):
    origin: str | Maker
    steps: frozenset[str] = frozenset()
    call: str = ""


UNKNOWN = Flow(Maker(Form.UNKNOWN, UNKNOWN_TYPE))


def memory_of(place: str) -> str:
    return f"memory of {element(place)}"


def result_of(function: str) -> str:
    return f"result of {function}"


def parameter_of(function: str, at: int) -> str:
    return f"parameter {at} of {function}"


def member_of(record: str, name: str | None) -> str:
    return f"member {name} of {record}"


class Graph:
    def __init__(self) -> None:
        self.flows: defaultdict[str, set[Flow]] = defaultdict(set, {memory_of(UNKNOWN_TYPE): {UNKNOWN}})
        self.joined: dict[str, str] = {}
        self.kept_as_numbers: set[str] = set()
        self.owners: dict[str, set[str]] = {}
        self.makers: dict[str, set[Maker]] = {}
        self.blocks: dict[str, str] = {}
        self.new_with_each_call: set[str] = set()

    def find(self, carrier: str) -> str:
        while carrier in self.joined:
            carrier = self.joined[carrier]
        return carrier

    def add(self, carrier: str, flows: Iterable[Flow]) -> None:
        self.flows[self.find(carrier)].update(flows)

    def join(self, first: str, second: str) -> bool:
        first, second = self.find(first), self.find(second)
        if first != second:
            self.joined[first] = second
            self.flows[second] |= self.flows.pop(first, set())
            self.owners[second] = self._owners(first) | self._owners(second)
            self.kept_as_numbers.update({second} if first in self.kept_as_numbers else ())
        return first != second

    def join_all(self, carriers: Mapping[str, str]) -> bool:
        first, *others = carriers or [memory_of(UNKNOWN_TYPE)]
        is_new = any([self.join(first, other) for other in others])
        if not all(map(is_a_pointer_type, carriers.values())):
            self.kept_as_numbers.add(self.find(first))
        return is_new

    def _owners(self, carrier: str) -> set[str]:
        return self.owners.get(carrier, {OWN})

    def note_a_block(self, block: str, function: str) -> None:
        self.blocks[block] = function
        self.new_with_each_call.add(block)

    def of(self, flow: Flow) -> Iterator[Maker]:
        if isinstance(flow.origin, Maker):
            yield flow.origin.moved(*flow.steps)
            return
        carrier = self.find(flow.origin)
        for maker in self.makers.get(carrier, ()):
            place = flow.call if flow.call and maker.place in self.new_with_each_call else maker.place
            yield Maker(maker.form, place, maker.steps, maker.was_a_number or carrier in self.kept_as_numbers).moved(*flow.steps)

    def solve(self) -> None:
        self.makers = {carrier: set() for carrier in self.flows}
        is_growing = True
        while is_growing:
            is_growing = False
            for carrier, flows in self.flows.items():
                new = {maker for flow in flows for maker in self.of(flow)} - self.makers[carrier]
                self.makers[carrier] |= new
                is_growing |= bool(new)

    def finds_blocks_that_leave_their_function(self) -> bool:
        left = {
            maker.place
            for carrier, makers in self.makers.items()
            for maker in makers
            if maker.place in self.new_with_each_call and self._owners(carrier) != {self.blocks[maker.place]} != {ANYWHERE}
        }
        self.new_with_each_call -= left
        return bool(left)


Reader = Callable[["Origins", dict], Iterable[Flow]]


def _form_of(node: dict) -> str:
    return node.get("castKind") or (f"{node['kind']} {node['opcode']}" if node["kind"] in (UNARY_OPERATOR, BINARY_OPERATOR) else node["kind"])


def _names_no_object(number: dict) -> bool:
    number = without_casts(number)
    if number["kind"] == UNARY_OPERATOR and number["opcode"] == NEGATIVE:
        return _names_no_object(*inner(number))
    is_small = number["kind"] == INTEGER_LITERAL and int(number["value"]) < 1 << INT_BITS
    return is_small or number.get("referencedDecl", {}).get("kind") == ENUM_CONSTANT


class Origins:
    def __init__(self, graph: Graph, types: PlaceTypes, unit: Unit, number: int, functions: set[str]) -> None:
        self.graph, self.types, self.unit, self.number, self.functions = graph, types, unit, number, functions
        self.function, self.variables, self.members = OWN, {}, {}
        for record in (node for node in unit.nodes() if node["kind"] == RECORD_DECL):
            self.members |= {field["id"]: member_of(types.place_of(record), field.get("name")) for field in fields_of(record)}

    def type_of(self, node: dict) -> str:
        return self.types.of(spelled_type(node.get("type")))

    def key_of(self, function: str) -> str:
        return f"{self.number}:{function}" if function in self.unit.static_functions else function

    def declare(self, declaration: dict, *, is_at_file_scope: bool) -> str:
        name, storage = declaration.get("name"), declaration.get(STORAGE_CLASS_KEY)
        is_shared = storage == EXTERN_STORAGE or (is_at_file_scope and storage != STATIC_STORAGE)
        carrier = f"variable {name}" if is_shared else f"variable {self.number}:{name if is_at_file_scope else declaration['id']}"
        self.variables[declaration["id"]] = carrier
        if not is_shared and storage != STATIC_STORAGE:
            self.graph.owners[carrier] = {self.function}
        return carrier

    def literal(self, literal: dict) -> str:
        return f"literal {self.number}:{literal['id']}"

    def place(self, lvalue: dict) -> str:
        lvalue = without_parentheses(lvalue)
        kind, parts = lvalue["kind"], inner(lvalue)
        if kind == REFERENCE:
            return self.variables.get(lvalue["referencedDecl"]["id"], memory_of(UNKNOWN_TYPE))
        if kind == MEMBER:
            return self.members.get(lvalue.get("referencedMemberDecl"), memory_of(UNKNOWN_TYPE))
        if kind == COMPOUND_LITERAL:
            return self.literal(lvalue)
        if kind == SUBSCRIPT or lvalue.get("opcode") == DEREFERENCE:
            arrays = [array for array in map(without_parentheses, parts) if array.get("castKind") == ARRAY_DECAY]
            return self.place(*inner(arrays[0])) if arrays else memory_of(self.type_of(lvalue))
        return memory_of(UNKNOWN_TYPE)

    def address(self, lvalue: dict) -> Iterable[Flow]:
        lvalue = without_parentheses(lvalue)
        kind, opcode, place = lvalue["kind"], lvalue.get("opcode"), self.type_of(lvalue)
        if kind == REFERENCE and lvalue["referencedDecl"]["kind"] == FUNCTION_DECL:
            return ()
        if kind in (REFERENCE, COMPOUND_LITERAL) or kind in LITERALS:
            return (Flow(Maker(Form.WHOLE, place)),)
        if kind == MEMBER or opcode in PARTS_OF_A_COMPLEX:
            return (Flow(Maker(Form.PART if element(place) == place else Form.ELEMENT, place)),)
        if opcode == DEREFERENCE:
            return self.made(*inner(lvalue))
        return self.behind_an_index(lvalue) if kind == SUBSCRIPT else (UNKNOWN,)

    def behind_an_index(self, subscript: dict) -> Iterable[Flow]:
        [first, second] = inner(subscript)
        if is_a_pointer(first) == is_a_pointer(second):
            return (UNKNOWN,)
        return self.moved(*((first, second) if is_a_pointer(first) else (second, first)))

    def step_of(self, pointer: dict) -> Flow:
        return Flow(self.place(pointer), frozenset({self.step_behind(pointer)}))

    def step_behind(self, pointer: dict) -> str:
        return element(behind(self.type_of(pointer)))

    def moved(self, pointer: dict, step: dict | None = None) -> Iterable[Flow]:
        if step is not None and without_casts(step).get("value") == NOTHING:
            return self.made(pointer)
        return (flow._replace(steps=flow.steps | {self.step_behind(pointer)}) for flow in self.made(pointer))

    def made(self, value: dict) -> Iterable[Flow]:
        read = READERS.get(_form_of(value))
        return (UNKNOWN,) if read is None else read(self, value)

    def of_its_parts(self, node: dict) -> Iterable[Flow]:
        return chain.from_iterable(map(self.made, inner(node)))

    def of_its_arms(self, node: dict) -> Iterable[Flow]:
        return chain.from_iterable(self.made(arm) for arm in inner(node)[1:] if is_whole(self.type_of(arm)))

    def of_the_first_and_the_last(self, node: dict) -> Iterable[Flow]:
        return chain(self.made(inner(node)[0]), self.made(inner(node)[-1]))

    def of_the_last(self, node: dict) -> Iterable[Flow]:
        return self.made(inner(node)[-1])

    def of_the_last_statement(self, node: dict) -> Iterable[Flow]:
        [block] = inner(node)
        return self.of_the_last(block)

    def of_no_place(self, node: dict) -> Iterable[Flow]:
        return ()

    def of_the_place(self, node: dict) -> Iterable[Flow]:
        return (Flow(self.place(node if node["kind"] == MEMBER else inner(node)[0])),)

    def of_the_address(self, node: dict) -> Iterable[Flow]:
        return self.address(*inner(node))

    def of_a_sum(self, node: dict) -> Iterable[Flow]:
        return self.behind_an_index(node) if is_a_pointer(node) else (UNKNOWN,)

    def of_a_number(self, node: dict) -> Iterable[Flow]:
        [number] = inner(node)
        if _names_no_object(number):
            return ()
        return self.made(number) if is_whole(self.type_of(number)) else (UNKNOWN,)

    def of_a_call(self, call: dict) -> Iterable[Flow]:
        name, arguments, block = called_function(call), inner(call)[1:], f"{self.number}:{call['id']}"
        self.graph.note_a_block(block, self.function)
        if name is None or name in self.functions:
            return (Flow(result_of(ANY_FUNCTION if name is None else self.key_of(name)), call=block),)
        library, new = library_function(call), Flow(Maker(Form.BLOCK, block))
        if library is None or not is_a_pointer(call):
            return (UNKNOWN,)
        first = () if library.result in (Result.NO_PLACE_OF_THE_PROGRAM, Result.A_NEW_BLOCK) else arguments[:1]
        flows = chain.from_iterable(map(self.moved if library.result is Result.INSIDE_ITS_ARGUMENT else self.made, first))
        return chain(flows, (new,) if library.result in (Result.A_NEW_BLOCK, Result.A_MOVED_BLOCK) else ())


READERS: dict[str, Reader] = {
    **dict.fromkeys((OTHER_TYPE, "NoOp", "PointerToIntegral"), Origins.of_its_parts),
    **dict.fromkeys((PARENTHESES, INITIALISER_LIST, f"{UNARY_OPERATOR} {EXTENSION}"), Origins.of_its_parts),
    **dict.fromkeys(("ConditionalOperator", "ChooseExpr"), Origins.of_its_arms),
    CONDITIONAL_WITHOUT_A_MIDDLE: Origins.of_the_first_and_the_last,
    **dict.fromkeys((f"{BINARY_OPERATOR} {ASSIGNMENT}", f"{BINARY_OPERATOR} {ONLY_THE_LAST}"), Origins.of_the_last),
    STATEMENT_EXPRESSION: Origins.of_the_last_statement,
    **dict.fromkeys((NULL_POINTER, "FunctionToPointerDecay", "BuiltinFnToFnPtr", "ImplicitValueInitExpr"), Origins.of_no_place),
    **dict.fromkeys((LOAD, MEMBER, COMPOUND_ASSIGNMENT, f"{UNARY_OPERATOR} ++", f"{UNARY_OPERATOR} --"), Origins.of_the_place),
    **dict.fromkeys((ARRAY_DECAY, f"{UNARY_OPERATOR} {ADDRESS_OF}"), Origins.of_the_address),
    **dict.fromkeys((f"{BINARY_OPERATOR} +", f"{BINARY_OPERATOR} -"), Origins.of_a_sum),
    **dict.fromkeys(("IntegralCast", INTEGER_TO_POINTER), Origins.of_a_number),
    CALL: Origins.of_a_call,
}
