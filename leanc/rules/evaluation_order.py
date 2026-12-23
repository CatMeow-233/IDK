from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable
from enum import Enum
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, RECORD_DECL, VAR_DECL
from leanc.rules.c_names import CTYPE_TABLE_FUNCTIONS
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
    FunctionKey,
    Unit,
    called_function,
    inner,
    is_automatic,
    nodes,
    taken_addresses,
    unwrapped,
    variables,
)

__all__ = ["UNFIXED_ORDER", "expressions_without_a_fixed_order"]

ASSIGNMENT = "="
ATOMIC_BUILT_IN = "AtomicExpr"
VARIABLE_ARGUMENT = "VAArgExpr"
INLINE_ASSEMBLY = "AsmStmt"
STATEMENT_EXPRESSION = "StmtExpr"
QUALIFIER_CAST = "NoOp"
STRUCT = "struct"
ANY_MEMBER = "*"
POINTER_TYPE_RE = re.compile(r"\*[^*()]*$|\(\*")
EXPRESSION_KINDS = ("Expr", "Operator")
CONDITIONALS = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
OPERATORS_WITH_A_FIXED_ORDER = frozenset({",", "&&", "||"})
INTEGER_SUFFIXES = ("", "l", "ll")
FLOATING_SUFFIXES = ("", "f", "l")
FUNCTIONS_OF_THEIR_ARGUMENTS = frozenset(
    {
        "abs", "labs", "llabs", "div", "ldiv", "lldiv", "__assert_fail", "__errno_location",
        "htons", "htonl", "ntohs", "ntohl", "__bswap_16", "__bswap_32", "__bswap_64",
        "__builtin_bswap16", "__builtin_bswap32", "__builtin_bswap64", "__builtin_expect", "__builtin_constant_p",
        "__builtin_isnan", "__builtin_isinf", "__builtin_isinf_sign", "__builtin_isfinite", "__builtin_isnormal",
        "__builtin_fpclassify",
        *chain(CTYPE_TABLE_FUNCTIONS, *CTYPE_TABLE_FUNCTIONS.values()),
        *(f"__builtin_{name}{suffix}" for name in ("clz", "ctz", "popcount", "parity", "ffs") for suffix in INTEGER_SUFFIXES),
        *(f"__builtin_{name}{suffix}" for name in ("inf", "nan", "huge_val", "signbit") for suffix in FLOATING_SUFFIXES),
        *(
            prefix + name + suffix
            for name in ("fabs", "copysign", "fmin", "fmax", "floor", "ceil", "trunc", "round")
            for prefix in ("", "__builtin_")
            for suffix in FLOATING_SUFFIXES
        ),
    }
)
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {
        "strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr", "strspn", "strcspn",
        "strpbrk",
    }
)
UNFIXED_ORDER = (
    "C does not fix the order in which two parts of this expression are evaluated, and one part changes what the other "
    "reads or changes: the verifier proves one order and the compiler may use another; compute the parts in separate "
    "statements (a call of a function without a body here counts as changing all memory, and a pointer as pointing to any "
    "object except a local one whose address is never taken)"
)


class _Object(Enum):
    PRIVATE = "a local variable whose address is not taken"
    SHARED = "another variable"
    POINTEE = "what a pointer variable points to"
    UNKNOWN = "any memory"


class _Location(NamedTuple):
    kind: _Object = _Object.UNKNOWN
    name: str = ""
    path: tuple[str, ...] = ()


class _Effects(NamedTuple):
    reads: frozenset[_Location] = frozenset()
    writes: frozenset[_Location] = frozenset()
    unfinished: frozenset[_Location] = frozenset()


ALL_MEMORY = _Location()
READS_MEMORY = _Effects(reads=frozenset({ALL_MEMORY}))
CHANGES_MEMORY = _Effects(READS_MEMORY.reads, READS_MEMORY.reads)


def _joined(parts: Iterable[_Effects]) -> _Effects:
    return _Effects(*(frozenset(chain.from_iterable(sets)) for sets in zip(_Effects(), *parts)))


def _overlap(one: _Location, other: _Location) -> bool:
    if one[:2] == other[:2]:
        return one.kind is _Object.UNKNOWN or all(field == other_field for field, other_field in zip(one.path, other.path))
    kinds = {one.kind, other.kind}
    return _Object.PRIVATE not in kinds and kinds != {_Object.SHARED}


def _clash(one: _Effects, other: _Effects) -> bool:
    pairs = chain(product(one.writes, other.reads | other.writes), product(other.writes, one.reads))
    return any(_overlap(*pair) for pair in pairs)


def _any_clash(operands: list[_Effects]) -> bool:
    changing = [index for index, operand in enumerate(operands) if operand.writes]
    return any(_clash(operands[index], other) for index in changing for at, other in enumerate(operands) if at != index)


def _assigned_value(assignment: dict) -> dict:
    value = inner(assignment)[1]
    while value[KIND_KEY] in CASTS | {PARENTHESES}:
        value = inner(value)[0]
    return value


def _is_variable(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] in (VAR_DECL, PARAMETER_DECL)


def _is_pointer(expression: dict) -> bool:
    spelled = expression["type"]
    return POINTER_TYPE_RE.search(spelled.get("desugaredQualType", spelled["qualType"])) is not None


class _Function:
    def __init__(self, unit: Unit, body: dict, struct_members: frozenset[str]):
        self.unit = unit
        self.body = body
        self.struct_members = struct_members
        in_function = list(nodes(body))
        assembly = [node for node in in_function if node[KIND_KEY].endswith(INLINE_ASSEMBLY)]
        reachable = chain.from_iterable(inner(node) for node in chain(taken_addresses(body), assembly))
        self.automatic = {node["id"] for node in in_function if is_automatic(node)}
        self.private = self.automatic - {variable["id"] for lvalue in reachable for variable in variables(lvalue)}

    def locations(self, lvalue: dict) -> frozenset[_Location]:
        location = self._location(lvalue)
        if location is not None:
            return frozenset({location})
        named = (part["referencedDecl"] for part in nodes(lvalue) if _is_variable(part))
        return frozenset({ALL_MEMORY, *map(self._variable, named)})

    def seen_by_the_caller(self, locations: frozenset[_Location]) -> frozenset[_Location]:
        reachable = (ALL_MEMORY if location.kind is _Object.POINTEE else location for location in locations)
        return frozenset(location for location in reachable if location.name not in self.automatic)

    def _variable(self, declaration: dict) -> _Location:
        if declaration["id"] not in self.automatic:
            return _Location(_Object.SHARED, declaration[NAME_KEY])
        kind = _Object.PRIVATE if declaration["id"] in self.private else _Object.SHARED
        return _Location(kind, declaration["id"])

    def _location(self, lvalue: dict) -> _Location | None:
        if _is_variable(lvalue):
            return self._variable(lvalue["referencedDecl"])
        kind = lvalue[KIND_KEY]
        if kind == PARENTHESES:
            return self._location(inner(lvalue)[0])
        if kind == MEMBER:
            return self._member(lvalue)
        if kind == SUBSCRIPT:
            pointers = [operand for operand in inner(lvalue) if _is_pointer(operand)]
            return self._pointee(pointers[0]) if pointers else None
        return self._pointee(inner(lvalue)[0]) if lvalue.get("opcode") == DEREFERENCE else None

    def _member(self, member: dict) -> _Location | None:
        base = inner(member)[0]
        holder = self._pointee(base) if member.get("isArrow") else self._location(base)
        if holder is None or ANY_MEMBER in holder.path:
            return holder
        part = member[NAME_KEY] if member["referencedMemberDecl"] in self.struct_members else ANY_MEMBER
        return holder._replace(path=(*holder.path, part))

    def _pointee(self, pointer: dict) -> _Location | None:
        value = unwrapped(pointer)
        while value.get("castKind") == QUALIFIER_CAST:
            value = unwrapped(inner(value)[0])
        if value.get("castKind") == ARRAY_DECAY:
            return self._location(inner(value)[0])
        source = unwrapped(inner(value)[0]) if value.get("castKind") == LOAD else value
        if not _is_variable(source):
            return ALL_MEMORY
        return _Location(_Object.POINTEE, source["referencedDecl"]["id"])


def _struct_members(unit: Unit) -> frozenset[str]:
    structs = [node for node in unit.nodes() if node[KIND_KEY] == RECORD_DECL and node.get("tagUsed") == STRUCT]
    return frozenset(member["id"] for struct in structs for member in inner(struct))


class _EvaluationOrder:
    def __init__(self, units: list[Unit]):
        self.functions: dict[FunctionKey, list[_Function]] = defaultdict(list)
        for unit in units:
            struct_members = _struct_members(unit)
            for name, body in unit.functions.items():
                self.functions[unit.key(name)].append(_Function(unit, body, struct_members))
        self.known: dict[FunctionKey, _Effects] = dict.fromkeys(self.functions, _Effects())
        self.found: dict[tuple[str, int], None] = {}

    def findings(self) -> list[tuple[str, int]]:
        while (effects := self._effects_of_functions()) != self.known:
            self.known = effects
        return list(self.found)

    def _effects_of_functions(self) -> dict[FunctionKey, _Effects]:
        return {key: _joined(map(self._effects_for_callers, functions)) for key, functions in self.functions.items()}

    def _effects_for_callers(self, function: _Function) -> _Effects:
        known: dict[int, _Effects] = {}
        for node in reversed(list(nodes(function.body))):
            known[id(node)] = self._node_effects(function, node, [known[id(child)] for child in inner(node)])
        effects = known[id(function.body)]
        return _Effects(function.seen_by_the_caller(effects.reads), function.seen_by_the_caller(effects.writes))

    def _node_effects(self, function: _Function, node: dict, operands: list[_Effects]) -> _Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        effects = _joined(operands)
        if kind.endswith(INLINE_ASSEMBLY):
            return _joined([effects, CHANGES_MEMORY])
        if not kind.endswith(EXPRESSION_KINDS) or kind == STATEMENT_EXPRESSION:
            return effects._replace(unfinished=frozenset())
        if kind in CONDITIONALS or (kind == BINARY_OPERATOR and opcode in OPERATORS_WITH_A_FIXED_ORDER):
            return effects._replace(unfinished=_joined(operands[1:]).unfinished)
        if _any_clash(operands):
            self._report(node)
        if kind == CALL:
            return _joined([effects._replace(unfinished=frozenset()), self._call_effects(function.unit, node)])
        if kind in (ATOMIC_BUILT_IN, VARIABLE_ARGUMENT):
            return _joined([effects, CHANGES_MEMORY])
        if node.get("castKind") == LOAD:
            return _joined([effects, _Effects(reads=function.locations(inner(node)[0]))])
        if opcode in STEPS or opcode == ASSIGNMENT or kind == COMPOUND_ASSIGNMENT:
            return _joined([effects, self._assignment_effects(function, node, effects.unfinished)])
        return effects

    def _assignment_effects(self, function: _Function, node: dict, unfinished: frozenset[_Location]) -> _Effects:
        target = function.locations(inner(node)[0])
        if node["opcode"] == ASSIGNMENT and (value := _assigned_value(node)).get("opcode") == ASSIGNMENT:
            unfinished -= function.locations(inner(value)[0])
        if any(location.name for location in target & unfinished):
            self._report(node)
        return _Effects(writes=target, unfinished=target)

    def _call_effects(self, unit: Unit, call: dict) -> _Effects:
        callee = called_function(call)
        if callee is None:
            return CHANGES_MEMORY
        key = unit.key(callee)
        if key in self.known:
            return self.known[key]
        if callee in FUNCTIONS_OF_THEIR_ARGUMENTS or callee.startswith(HARNESS_INPUT_PREFIX):
            return _Effects()
        return READS_MEMORY if callee in READ_ONLY_LIBRARY_FUNCTIONS else CHANGES_MEMORY

    def _report(self, node: dict) -> None:
        self.found[node[PLACE_KEY]] = None


def expressions_without_a_fixed_order(units: list[Unit]) -> list[tuple[str, int]]:
    return _EvaluationOrder(units).findings()
