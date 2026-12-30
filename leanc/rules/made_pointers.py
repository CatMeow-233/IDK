from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator, Mapping
from enum import Enum
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import EXTERN_STORAGE, FUNCTION_DECL, RECORD_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, MEMBER, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, Unit, called_function, inner, nodes,
)
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, COMPOUND_ASSIGNMENT, EXTENSION, INITIALISER_LIST, INT_BITS, PARENTHESES, spelled_type, without_casts, without_parentheses,
)
from leanc.rules.known_forms import Result, library_function
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.rules.place_types import UNKNOWN_TYPE, TypesOfAFile, behind, element, is_a_pointer_type, is_whole, members_of
from leanc.rules.pointer_checks import INTEGER_TO_POINTER
from leanc.rules.pointer_sources import ASSIGNMENT, CONDITIONAL_WITHOUT_A_MIDDLE, NULL_POINTER, ONLY_THE_LAST, OTHER_TYPE, STATEMENT_EXPRESSION, is_a_pointer

__all__ = ["NOTHING", "UNKNOWN", "Flow", "Form", "Graph", "Maker", "Origins", "kept", "member_of", "memory_of", "parameter_of", "result_of"]

ZERO, NEGATIVE, ANYWHERE = "0", "-", "a place that more than one function sees"
INTEGER_LITERAL, ENUM_CONSTANT = "IntegerLiteral", "EnumConstantDecl"
LITERALS, PARTS_OF_A_COMPLEX = frozenset({"StringLiteral", "PredefinedExpr"}), frozenset({"__real", "__imag"})


class Form(Enum):
    WHOLE = "a variable, a literal or an object of the library"
    BLOCK = "a block of the heap"
    ELEMENT = "an array in a struct"
    PART = "one member of a struct"
    CODE = "a function"
    NOTHING = "no object, the pointer is null"
    UNKNOWN = "a form that no table names"


class Maker(NamedTuple):
    form: Form
    place: str
    steps: frozenset[str] = frozenset()
    was_a_number: bool = False

    def moved(self, *steps: str) -> Maker:
        return self if self.form is Form.NOTHING else self._replace(steps=self.steps.union(steps))


class Flow(NamedTuple):
    origin: str | Maker
    steps: frozenset[str] = frozenset()
    call: str = ""


UNKNOWN, NOTHING = Flow(Maker(Form.UNKNOWN, UNKNOWN_TYPE)), Flow(Maker(Form.NOTHING, ""))


def kept(block: str) -> str:
    return f"{block} kept by another function"


PLACES_IN_MEMORY = ("memory of ", "member ")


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
        self.seen_by: dict[str, set[str]] = {}
        self.makers: dict[str, set[Maker]] = {}
        self.blocks: dict[str, str] = {}
        self.given_by: defaultdict[str, set[str]] = defaultdict(set)
        self.has_cleared_blocks = False

    def find(self, carrier: str) -> str:
        while carrier in self.joined:
            carrier = self.joined[carrier]
        return carrier

    def add(self, carrier: str, flows: Iterable[Flow]) -> bool:
        known = self.flows[self.find(carrier)]
        new = set(flows) - known
        known |= new
        return bool(new)

    def is_given(self, carrier: str) -> bool:
        return bool(self.flows.get(self.find(carrier)))

    def join(self, first: str, second: str) -> bool:
        first, second = self.find(first), self.find(second)
        if first != second:
            self.joined[first] = second
            self.flows[second] |= self.flows.pop(first, set())
            self.seen_by[second] = self._seen_by(first) | self._seen_by(second)
            self.kept_as_numbers.update({second} if first in self.kept_as_numbers else ())
        return first != second

    def join_all(self, carriers: Mapping[str, str]) -> bool:
        first, *others = carriers or [memory_of(UNKNOWN_TYPE)]
        is_new = any([self.join(first, other) for other in others])
        if not all(map(is_a_pointer_type, carriers.values())):
            self.kept_as_numbers.add(self.find(first))
        return is_new

    def _seen_by(self, carrier: str) -> set[str]:
        return self.seen_by.get(carrier, {ANYWHERE})

    def _name_seen_from(self, carrier: str, block: str, call: str) -> str:
        if block not in self.blocks:
            return block
        if self._seen_by(carrier) != {self.blocks[block]}:
            return kept(block)
        if call:
            self.given_by[call].add(block)
        return call or block

    def names_before(self, block: str) -> set[str]:
        found, pending = {block}, [block]
        while pending:
            new = self.given_by.get(pending.pop(), set()) - found
            found |= new
            pending += new
        return found - {block}

    def of(self, flow: Flow) -> Iterator[Maker]:
        if isinstance(flow.origin, Maker):
            yield flow.origin.moved(*flow.steps)
            return
        carrier = self.find(flow.origin)
        for maker in self.makers.get(carrier, ()):
            place = self._name_seen_from(carrier, maker.place, flow.call) if maker.form is Form.BLOCK else maker.place
            yield maker._replace(place=place, was_a_number=maker.was_a_number or carrier in self.kept_as_numbers).moved(*flow.steps)

    def solve(self) -> None:
        self.makers = {carrier: set() for carrier in self.flows}
        is_growing = True
        while is_growing:
            is_growing = False
            for carrier, flows in self.flows.items():
                new = {maker for flow in flows for maker in self.of(flow)} - self.makers[carrier]
                self.makers[carrier] |= new
                is_growing |= bool(new)

    def finds_pointers_that_nothing_made(self, used: Iterable[Flow]) -> bool:
        read = {self.find(flow.origin) for flow in chain(used, *self.flows.values()) if not isinstance(flow.origin, Maker)}
        empty = [carrier for carrier in read if not self.makers.get(carrier)]
        never_filled = [carrier for carrier in empty if not self.flows.get(carrier)]
        cleared = {carrier for carrier in never_filled if self.has_cleared_blocks and carrier.startswith(PLACES_IN_MEMORY)}
        return any([self.add(carrier, (NOTHING if carrier in cleared else UNKNOWN,)) for carrier in never_filled or empty])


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
    def __init__(self, graph: Graph, types: TypesOfAFile, unit: Unit, number: int, functions: set[str]) -> None:
        self.graph, self.file, self.types, self.unit, self.number, self.functions = graph, types, types.at_file_scope, unit, number, functions
        self.function, self.variables = ANYWHERE, {}
        self.members: dict[str, str] = {}
        self.bit_fields: set[str] = set()
        self.private = {node["name"] for node in unit.declarations if node["kind"] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}

    def enter(self, declaration: dict) -> None:
        self.function = self.key_of(declaration["name"]) if declaration["kind"] == FUNCTION_DECL else ANYWHERE
        self.types = self.file.seen_from(declaration)
        for record in (node for node in nodes(declaration) if node["kind"] == RECORD_DECL):
            place = self.types.place_of(record)
            self.members |= {field["id"]: member_of(place, field.get("name")) for field in members_of(record)}
            self.bit_fields |= {field["id"] for field in members_of(record) if BIT_FIELD_MARK in field}

    def type_of(self, node: dict) -> str:
        return self.types.of(spelled_type(node.get("type")))

    def key_of(self, function: str) -> str:
        return f"{self.number}:{function}" if function in self.unit.static_functions else function

    def declare(self, declaration: dict, *, is_at_file_scope: bool) -> str:
        name, storage = declaration.get("name"), declaration.get(STORAGE_CLASS_KEY)
        has_linkage = is_at_file_scope or storage == EXTERN_STORAGE
        is_shared = has_linkage and name not in self.private
        carrier = f"variable {name}" if is_shared else f"variable {self.number}:{name if has_linkage else declaration['id']}"
        self.variables[declaration["id"]] = carrier
        if not has_linkage and storage != STATIC_STORAGE:
            self.graph.seen_by[carrier] = {self.function}
        return carrier

    def starts_as_zero(self, declaration: dict) -> bool:
        storage = declaration.get(STORAGE_CLASS_KEY)
        return storage == STATIC_STORAGE or (self.function == ANYWHERE and storage != EXTERN_STORAGE)

    def literal(self, literal: dict) -> str:
        return f"literal {self.number}:{literal['id']}"

    def place(self, lvalue: dict) -> str:
        lvalue = without_parentheses(lvalue)
        kind, parts = lvalue["kind"], inner(lvalue)
        if kind == REFERENCE:
            return self.variables.get(lvalue["referencedDecl"]["id"], memory_of(UNKNOWN_TYPE))
        if kind == MEMBER and lvalue.get("referencedMemberDecl") not in self.bit_fields:
            return self.members.get(lvalue.get("referencedMemberDecl"), memory_of(UNKNOWN_TYPE))
        if kind == COMPOUND_LITERAL:
            return self.literal(lvalue)
        if any(map(is_a_pointer, parts)) and (kind == SUBSCRIPT or lvalue.get("opcode") == DEREFERENCE):
            arrays = [array for array in map(without_parentheses, parts) if array.get("castKind") == ARRAY_DECAY]
            return self.place(*inner(arrays[0])) if arrays else memory_of(self.type_of(lvalue))
        return memory_of(UNKNOWN_TYPE)

    def address(self, lvalue: dict) -> Iterable[Flow]:
        lvalue = without_parentheses(lvalue)
        kind, opcode, place = lvalue["kind"], lvalue.get("opcode"), self.type_of(lvalue)
        if kind == REFERENCE and lvalue["referencedDecl"]["kind"] == FUNCTION_DECL:
            return (Flow(Maker(Form.CODE, self.key_of(lvalue["referencedDecl"]["name"]))),)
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
        if step is not None and without_casts(step).get("value") == ZERO:
            return self.made(pointer)
        return (flow._replace(steps=flow.steps | {self.step_behind(pointer)}) for flow in self.made(pointer))

    def made(self, value: dict) -> tuple[Flow, ...]:
        read = READERS.get(_form_of(value))
        return tuple(read(self, value) if read else ()) or (UNKNOWN,)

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
        return (NOTHING,)

    def of_the_place(self, node: dict) -> Iterable[Flow]:
        return (Flow(self.place(node if node["kind"] == MEMBER else inner(node)[0])),)

    def of_the_address(self, node: dict) -> Iterable[Flow]:
        return self.address(*inner(node))

    def of_a_sum(self, node: dict) -> Iterable[Flow]:
        return self.behind_an_index(node) if is_a_pointer(node) else (UNKNOWN,)

    def of_a_constant(self, number: dict) -> Iterable[Flow]:
        return (NOTHING if _names_no_object(number) else UNKNOWN,)

    def of_a_number(self, node: dict) -> Iterable[Flow]:
        [number] = inner(node)
        if _names_no_object(number):
            return (NOTHING,)
        return self.made(number) if is_whole(self.type_of(number)) else (UNKNOWN,)

    def named_by(self, call: dict) -> str:
        block = f"{self.number}:{call['id']}"
        self.graph.blocks[block] = self.function
        return block

    def of_a_call(self, call: dict) -> Iterable[Flow]:
        name, arguments, block = called_function(call), inner(call)[1:], self.named_by(call)
        if name is None or name in self.functions:
            return (Flow(result_of(block)),)
        library, new = library_function(call), Flow(Maker(Form.BLOCK, block))
        if library is None or not is_a_pointer(call):
            return (UNKNOWN,)
        if library.result is Result.AN_OBJECT_OF_THE_LIBRARY:
            return (Flow(Maker(Form.WHOLE, behind(self.type_of(call)))),)
        first = arguments[:1] if library.result in (Result.ITS_ARGUMENT, Result.INSIDE_ITS_ARGUMENT, Result.A_MOVED_BLOCK) else ()
        flows = chain.from_iterable(map(self.moved if library.result is Result.INSIDE_ITS_ARGUMENT else self.made, first))
        return chain(flows, (new,) if library.result in (Result.A_NEW_BLOCK, Result.A_MOVED_BLOCK) else ())


READERS: dict[str, Reader] = {
    **dict.fromkeys((OTHER_TYPE, "NoOp", "PointerToIntegral"), Origins.of_its_parts),
    **dict.fromkeys((PARENTHESES, INITIALISER_LIST, f"{UNARY_OPERATOR} {EXTENSION}"), Origins.of_its_parts),
    **dict.fromkeys(("ConditionalOperator", "ChooseExpr"), Origins.of_its_arms),
    CONDITIONAL_WITHOUT_A_MIDDLE: Origins.of_the_first_and_the_last,
    **dict.fromkeys((f"{BINARY_OPERATOR} {ASSIGNMENT}", f"{BINARY_OPERATOR} {ONLY_THE_LAST}"), Origins.of_the_last),
    STATEMENT_EXPRESSION: Origins.of_the_last_statement,
    **dict.fromkeys((NULL_POINTER, "BuiltinFnToFnPtr", "ImplicitValueInitExpr"), Origins.of_no_place),
    **dict.fromkeys((LOAD, MEMBER, COMPOUND_ASSIGNMENT, f"{UNARY_OPERATOR} ++", f"{UNARY_OPERATOR} --"), Origins.of_the_place),
    **dict.fromkeys((ARRAY_DECAY, "FunctionToPointerDecay", f"{UNARY_OPERATOR} {ADDRESS_OF}"), Origins.of_the_address),
    **dict.fromkeys((f"{BINARY_OPERATOR} +", f"{BINARY_OPERATOR} -"), Origins.of_a_sum),
    **dict.fromkeys(("IntegralCast", INTEGER_TO_POINTER), Origins.of_a_number),
    INTEGER_LITERAL: Origins.of_a_constant,
    CALL: Origins.of_a_call,
}
