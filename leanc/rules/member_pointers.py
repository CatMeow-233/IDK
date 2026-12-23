from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Iterator
from itertools import chain

from leanc.lang.clang_ast import KIND_KEY, PLACE_KEY, VAR_DECL
from leanc.rules.clang_nodes import (
    ARRAY_DECAY,
    BINARY_OPERATOR,
    CALL,
    CASTS,
    COMPOUND_ASSIGNMENT,
    DEREFERENCE,
    LOAD,
    MEMBER,
    PARAMETER_DECL,
    PARENTHESES,
    REFERENCE,
    STEPS,
    SUBSCRIPT,
    UNARY_OPERATOR,
    Unit,
    called_function,
    inner,
    is_automatic,
    nodes,
    parts_of_the_object,
    taken_addresses,
    type_text,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL

__all__ = ["pointers_out_of_a_member"]

ALIGNMENT_REQUEST = "AlignedAttr"
CONDITIONAL = "ConditionalOperator"
STATEMENTS_WITH_A_CONDITION = frozenset({"IfStmt", "WhileStmt", "DoStmt", "ForStmt"})
QUALIFIER_CASTS = frozenset({"NoOp", "BitCast"})
TESTS = frozenset({"ToVoid", "PointerToBoolean"})
ASSIGNMENTS = frozenset({BINARY_OPERATOR, COMPOUND_ASSIGNMENT})
TEST_OPERATORS = frozenset({"!", "==", "!=", "<", ">", "<=", ">=", "&&", "||"})
INTEGER_LITERAL = "IntegerLiteral"
ARRAY_BOUND_RE = re.compile(r"\[(\d*)\]")
TYPE_WITH_ONE_MEANING_RE = re.compile(r"(?!.*\b(?:struct|union|enum)\b)[\w ]+|[\w ]+\*[\w* ]*")

Declared = tuple[str, str]


def _requests_an_alignment(unit: Unit) -> bool:
    in_the_project = [node for node in unit.declarations if not os.path.isabs(node[PLACE_KEY][0])]
    return any(node[KIND_KEY] == ALIGNMENT_REQUEST for declaration in in_the_project for node in nodes(declaration))


def _members_of_records_with_one_type(unit: Unit) -> set[Declared]:
    members: set[Declared] = set()
    if _requests_an_alignment(unit):
        return members
    for record in unit.nodes():
        fields = [node for node in inner(record) if node[KIND_KEY] == FIELD_DECL]
        types = {ARRAY_BOUND_RE.sub("", field["type"]["qualType"]) for field in fields}
        in_one_memory = len(types) == 1 and TYPE_WITH_ONE_MEANING_RE.fullmatch(*types)
        if (len(fields) == 1 or in_one_memory) and not any(BIT_FIELD_MARK in field for field in fields):
            members |= {(unit.name, field["id"]) for field in fields}
    return members


def _may_pass_the_end_of_a_member(subscript: dict) -> bool:
    operands = inner(subscript)
    arrays = [inner(operand)[0] for operand in operands if operand.get("castKind") == ARRAY_DECAY]
    parts = chain.from_iterable(map(parts_of_the_object, arrays))
    if not any(part[KIND_KEY] == MEMBER or part.get("opcode") == DEREFERENCE for part in parts):
        return False
    bound = min((int(size or 0) for array in arrays for size in ARRAY_BOUND_RE.findall(type_text(array))), default=0)
    return not any(operand[KIND_KEY] == INTEGER_LITERAL and int(operand["value"]) < bound for operand in operands)


class _PointerUses:
    def __init__(self, unit: Unit):
        self.unit = unit
        self.addresses = [node for declaration in unit.declarations for node in taken_addresses(declaration)]
        self.address_ids = {id(node) for node in self.addresses}
        self.users: dict[int, tuple[dict, int]] = {}
        self.references: dict[str, list[dict]] = defaultdict(list)
        self.automatic: set[Declared] = set()
        for node in unit.nodes():
            self.users.update({id(child): (node, index) for index, child in enumerate(inner(node))})
            if node[KIND_KEY] == REFERENCE:
                self.references[node["referencedDecl"]["id"]].append(node)
        for function in unit.functions.values():
            self.automatic |= {(unit.name, node["id"]) for node in nodes(function) if is_automatic(node)}


class _MemberPointers:
    def __init__(self, units: list[Unit]):
        self.uses = [_PointerUses(unit) for unit in units]
        self.interchangeable = set().union(*(_members_of_records_with_one_type(unit) for unit in units))
        self.parameters = {
            unit.key(name): [(unit.name, node["id"]) for node in inner(function) if node[KIND_KEY] == PARAMETER_DECL]
            for unit in units
            for name, function in unit.functions.items()
        }
        self.kept_in_place = set().union(*(uses.automatic for uses in self.uses))

    def found(self) -> Iterator[dict]:
        while moved := {pointer for uses in self.uses for pointer in uses.automatic & self.kept_in_place if self._moves(uses, pointer)}:
            self.kept_in_place -= moved
        for uses in self.uses:
            for address in uses.addresses:
                members = {
                    (uses.unit.name, part["referencedMemberDecl"])
                    for part in parts_of_the_object(inner(address)[0])
                    if part[KIND_KEY] == MEMBER
                }
                if members - self.interchangeable and not self._address_stays(uses, address):
                    yield address

    def _moves(self, uses: _PointerUses, pointer: Declared) -> bool:
        return not all(self._variable_stays(uses, reference) for reference in uses.references[pointer[1]])

    def _variable_stays(self, uses: _PointerUses, node: dict) -> bool:
        user, _ = uses.users[id(node)]
        if user[KIND_KEY] == PARENTHESES:
            return self._variable_stays(uses, user)
        return user.get("castKind") == LOAD and self._value_stays(uses, user)

    def _address_stays(self, uses: _PointerUses, address: dict) -> bool:
        subscripts = [part for part in parts_of_the_object(inner(address)[0]) if part[KIND_KEY] == SUBSCRIPT]
        return not any(map(_may_pass_the_end_of_a_member, subscripts)) and self._value_stays(uses, address)

    def _value_stays(self, uses: _PointerUses, value: dict) -> bool:
        user, position = uses.users[id(value)]
        kind, opcode = user[KIND_KEY], user.get("opcode")
        if kind == PARENTHESES or user.get("castKind") in QUALIFIER_CASTS:
            return self._value_stays(uses, user)
        if kind == CALL:
            return self._parameter_stays(uses.unit, user, position - 1)
        if kind == VAR_DECL:
            return (uses.unit.name, user["id"]) in self.kept_in_place
        if opcode == DEREFERENCE or user.get("isArrow"):
            return self._object_stays(uses, user)
        if kind in CASTS:
            return user["castKind"] in TESTS
        if kind in (UNARY_OPERATOR, BINARY_OPERATOR):
            return opcode in TEST_OPERATORS
        return (kind == CONDITIONAL and position == 0) or kind in STATEMENTS_WITH_A_CONDITION

    def _parameter_stays(self, unit: Unit, call: dict, position: int) -> bool:
        parameters = self.parameters.get(unit.key(called_function(call)), [])
        return 0 <= position < len(parameters) and parameters[position] in self.kept_in_place

    def _object_stays(self, uses: _PointerUses, lvalue: dict) -> bool:
        user, _ = uses.users[id(lvalue)]
        if id(user) in uses.address_ids:
            return self._address_stays(uses, user)
        if user[KIND_KEY] in (PARENTHESES, MEMBER, SUBSCRIPT) or user.get("castKind") == ARRAY_DECAY:
            return self._object_stays(uses, user)
        return user.get("castKind") == LOAD or user[KIND_KEY] in ASSIGNMENTS or user.get("opcode") in STEPS


def pointers_out_of_a_member(units: list[Unit]) -> Iterator[dict]:
    return _MemberPointers(units).found()
