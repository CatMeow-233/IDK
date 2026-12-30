from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY
from leanc.rules.clang_nodes import (
    ADDRESS_OF, CALL, DEREFERENCE, LOAD, MEMBER, PARAMETER_DECL, REFERENCE, UNARY_OPERATOR, UNEVALUATED, Unit, called_function, inner, is_automatic, nodes,
)
from leanc.rules.clang_tree import INTEGERS, as_written, children, spelled_type, without_parentheses
from leanc.rules.pointer_bytes import COMPARISON, POINTER, WRITERS, library_name, pointee, record_name, records_by_name
from leanc.rules.pointer_sources import (
    ASSIGNMENT, BLOCK, CASTS_OF_A_POINTER, CONDITIONALS, OTHER_TYPE, STATEMENT_EXPRESSION, is_a_pointer, start_value,
)

__all__ = ["addresses_that_stay"]

SIZE, NUMBER, RETURN, NO_CODE, NAMED_FUNCTION = "sizeof", "IntegerLiteral", "ReturnStmt", "NullStmt", "FunctionToPointerDecay"
STATEMENTS_THAT_KEEP_NO_VALUE = frozenset({BLOCK, "IfStmt", "WhileStmt", "DoStmt", "ForStmt"})
LOOKS_AT_THE_ADDRESS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!", "PointerToBoolean", "ToVoid"})
WORKS_ON_A_LENGTH = WRITERS | {COMPARISON}
NO_PROTOTYPE, ARRAY = "()", "["
BYTES_OF_A_NUMBER = {"float": 4, "double": 8, **{name: max(kind.bits // 8, 1) for name, kind in INTEGERS.items()}}

Holder = tuple[int, str | int]


def _is_unary(node: dict, opcode: str) -> bool:
    return node["kind"] == UNARY_OPERATOR and node["opcode"] == opcode


def _named(pointer: dict, *, of_any_type: bool = False) -> dict:
    left_out = {LOAD, *CASTS_OF_A_POINTER} - (set() if of_any_type else {OTHER_TYPE})
    while (pointer := without_parentheses(pointer)).get("castKind") in left_out:
        [pointer] = inner(pointer)
    return pointer


def _callee(call: dict) -> dict:
    pointer = without_parentheses(inner(call)[0])
    return without_parentheses(inner(pointer)[0]) if pointer.get("castKind") == NAMED_FUNCTION else pointer


def _is_the_place_behind(named: dict, pointer: dict) -> bool:
    if pointer["kind"] == REFERENCE:
        behind = _named(*inner(named)) if _is_unary(named, DEREFERENCE) else {}
        return behind.get("kind") == REFERENCE and behind["referencedDecl"]["id"] == pointer["referencedDecl"]["id"]
    place = without_parentheses(inner(pointer)[0]) if _is_unary(pointer, ADDRESS_OF) else {}
    return place.get("kind") == named["kind"] == MEMBER and place["referencedMemberDecl"] == named["referencedMemberDecl"]


def _values_of_statement_expressions(code: list[dict]) -> set[int]:
    blocks = (inner(node)[0] for node in code if node["kind"] == STATEMENT_EXPRESSION)
    return {id(last) for block in blocks for last in [part for part in inner(block) if part["kind"] != NO_CODE][-1:]}


class _Pointers:
    def __init__(self, units: Sequence[Unit], typedefs: Mapping[str, set[str]]) -> None:
        self.units, self.typedefs = units, typedefs
        self.records = [records_by_name([unit.declarations]) for unit in units]
        self.shared: defaultdict[str, list[tuple[int, dict]]] = defaultdict(list)
        for at, unit in enumerate(units):
            for name in unit.functions.keys() - unit.static_functions:
                self.shared[name].append((at, unit.functions[name]))
        self.goes_to: dict[int, set[Holder]] = {}
        self.named_at: defaultdict[Holder, list[int]] = defaultdict(list)
        self.holders: set[Holder] = set()
        for at, unit in enumerate(units):
            for function in unit.functions.values():
                self._read(at, function)

    def _definitions(self, at: int, name: str | None) -> list[tuple[int, dict]]:
        unit = self.units[at]
        is_private = name in unit.functions and name in unit.static_functions
        return [(at, unit.functions[name])] if is_private else self.shared.get(name, [])

    def _read(self, at: int, function: dict) -> None:
        code = list(nodes(function))
        chosen = [id(node) for node in code if node["kind"] in CONDITIONALS]
        variables = (node["id"] for node in code if is_automatic(node))
        self.holders |= {(at, holder) for holder in (function[NAME_KEY], *variables, *chosen)}
        self.named_at.update({(at, choice): [choice] for choice in chosen})
        calls = {id(_callee(node)): id(node) for node in code if node["kind"] == CALL}
        for name in (node for node in code if node["kind"] == REFERENCE):
            declared = name["referencedDecl"]
            self.named_at[at, declared["id"]].append(id(name))
            for unit, _ in self._definitions(at, declared[NAME_KEY]) if declared["kind"] == FUNCTION_DECL else ():
                self.named_at[unit, declared[NAME_KEY]].append(calls.get(id(name), id(name)))
        self.goes_to.update({id(pointer): holders for pointer, holders in self._uses(at, function[NAME_KEY], code)})

    def _uses(self, at: int, function: str, code: list[dict]) -> Iterator[tuple[dict, set[Holder]]]:
        addressed = {id(without_parentheses(inner(node)[0])) for node in code if _is_unary(node, ADDRESS_OF)}
        values = _values_of_statement_expressions(code)
        for node in code:
            kind, parts = node["kind"], inner(node)
            if node.get("isArrow") or (_is_unary(node, DEREFERENCE) and id(node) not in addressed):
                yield _named(parts[0]), set()
            elif kind in CONDITIONALS:
                yield _named(parts[0]), set()
                yield from ((_named(part), {(at, id(node))}) for part in parts[1:])
            elif not LOOKS_AT_THE_ADDRESS.isdisjoint((node.get("opcode"), node.get("castKind"))):
                yield from ((_named(part), set()) for part in parts)
            elif kind in STATEMENTS_THAT_KEEP_NO_VALUE:
                for part in (part for part in parts if id(part) not in values):
                    yield from self._statement(at, without_parentheses(part))
            elif is_automatic(node):
                yield from ((_named(value), {(at, node["id"])}) for value in start_value(node))
            elif kind == RETURN:
                yield from ((_named(value), {(at, function)}) for value in parts)
            elif kind == CALL:
                yield from self._arguments(at, node)

    def _statement(self, at: int, statement: dict) -> Iterator[tuple[dict, set[Holder]]]:
        yield _named(statement), set()
        if statement.get("opcode") == ASSIGNMENT:
            variable, value = map(without_parentheses, inner(statement))
            if variable["kind"] == REFERENCE:
                yield variable, set()
                yield _named(value), {(at, variable["referencedDecl"]["id"])}

    def _arguments(self, at: int, call: dict) -> Iterator[tuple[dict, set[Holder]]]:
        definitions, arguments = self._definitions(at, called_function(call)), inner(call)[1:]
        parameters = [[(unit, part) for part in inner(function) if part["kind"] == PARAMETER_DECL] for unit, function in definitions]
        has_a_prototype = NO_PROTOTYPE not in _callee(call)["type"]["qualType"]
        for argument, *given in zip(arguments, *parameters) if definitions and has_a_prototype else ():
            if all(spelled_type(part["type"]) == spelled_type(argument["type"]) for _, part in given):
                yield _named(argument), {(unit, part["id"]) for unit, part in given}
        if not definitions and library_name(call) in WORKS_ON_A_LENGTH:
            for place in (_named(argument, of_any_type=True) for argument in arguments[:2]):
                if is_a_pointer(place) and self._stays_within(at, place, arguments[-1], only_reads=library_name(call) == COMPARISON):
                    yield place, set()

    def _names_one_record(self, at: int, spelled: str) -> bool:
        is_a_record = POINTER not in spelled and ARRAY not in spelled
        return is_a_record and len(self.records[at].get(record_name(spelled), ())) == 1

    def _stays_within(self, at: int, pointer: dict, length: dict, *, only_reads: bool) -> bool:
        size, measured = as_written(length), {}
        if size["kind"] == UNEVALUATED and size[NAME_KEY] == SIZE:
            [measured] = children(size) or [{"kind": "", "type": size.get("argType")}]
            is_named_alike = spelled_type(measured["type"]) == pointee(pointer)
            if _is_the_place_behind(without_parentheses(measured), pointer) or (is_named_alike and (only_reads or self._names_one_record(at, pointee(pointer)))):
                return True
        written = int(size["value"]) if size["kind"] == NUMBER else self._bytes_of(spelled_type(measured.get("type")))
        return 0 < written <= self._bytes_of(pointee(pointer))

    def _bytes_of(self, spelled: str) -> int:
        meanings = self.typedefs.get(spelled, ())
        return BYTES_OF_A_NUMBER.get(next(iter(meanings)) if len(meanings) == 1 else spelled, 0)

    def that_stay(self, addresses: Iterable[int]) -> set[int]:
        still = set(self.holders)
        while moved := {holder for holder in still if not all(self._stays(place, still) for place in self.named_at[holder])}:
            still -= moved
        return {address for address in addresses if self._stays(address, still)}

    def _stays(self, place: int, still: set[Holder]) -> bool:
        return place in self.goes_to and self.goes_to[place] <= still


def addresses_that_stay(units: Sequence[Unit], typedefs: Mapping[str, set[str]], addresses: Iterable[dict]) -> set[int]:
    return _Pointers(units, typedefs).that_stay(map(id, addresses))
