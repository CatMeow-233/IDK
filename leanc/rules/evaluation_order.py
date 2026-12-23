from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from enum import Enum
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import ASM_LABEL_KIND, FUNCTION_DECL, KIND_KEY, NAME_KEY, PLACE_KEY, RECORD_DECL, VAR_DECL
from leanc.rules import clang_tree
from leanc.rules.c_names import CTYPE_TABLE_FUNCTIONS
from leanc.rules.clang_nodes import (
    ADDRESS_OF,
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
    FunctionKey,
    Unit,
    called_function,
    inner,
    is_automatic,
    is_scalar,
    nodes,
    taken_addresses,
    type_text,
    variables,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST

__all__ = ["UNFIXED_ORDER", "expressions_cbmc_may_order_differently", "expressions_wp_may_order_differently"]

ASSIGNMENT = "="
OFFSETS = frozenset({"+", "-"})
ATOMIC_BUILT_IN = "AtomicExpr"
VARIABLE_ARGUMENT = "VAArgExpr"
INLINE_ASSEMBLY = "AsmStmt"
COMPOUND_LITERAL = "CompoundLiteralExpr"
CODE_THAT_FINISHES_FIRST = frozenset({CALL, "StmtExpr"})
QUALIFIER_CAST = "NoOp"
STRUCT = "struct"
SECOND_NAME_ATTRIBUTES = frozenset({ASM_LABEL_KIND, "AliasAttr"})
POINTER_TYPE_RE = re.compile(r"\*[^*()]*$|\(\*")
ARRAY_WITHOUT_A_LENGTH_RE = re.compile(r"\[0?\]")
EXPRESSION_KINDS = ("Expr", "Operator")
POINTERS = "*"
QUALIFIERS = frozenset({"const", "volatile"})
SAME_MEMORY = {"signed char": "char", "long long": "long", "unsigned long long": "unsigned long"}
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
FUNCTIONS_WITHOUT_EFFECTS_IN_CBMC = frozenset({"malloc", "calloc", "__CPROVER_assume", "__CPROVER_assert"})
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {
        "strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr", "strspn", "strcspn",
        "strpbrk",
    }
)
UNFIXED_ORDER = (
    "one part of this expression or initializer changes what another part reads or changes, and the compiler may evaluate "
    "and store them in another order than the verifier; compute the parts in separate statements (a call of a function "
    "without a body here counts as changing all memory, and a pointer as pointing to any object except a local one whose "
    "address is never taken)"
)


class _Object(Enum):
    PRIVATE = "a local variable whose address is not taken"
    SHARED = "another variable"
    POINTEE = "what a pointer variable points to"
    ARGUMENT = "what an argument of a call points to"
    UNKNOWN = "any memory"


class _Member(NamedTuple):
    name: str
    position: int


class _Location(NamedTuple):
    kind: _Object = _Object.UNKNOWN
    name: str = ""
    path: tuple[_Member, ...] = ()
    memory: str = ""


class _Effects(NamedTuple):
    reads: frozenset[_Location] = frozenset()
    writes: frozenset[_Location] = frozenset()
    unfinished: frozenset[_Location] = frozenset()


ANY_MEMBER = _Member("*", 0)
ALL_MEMORY = _Location()
READS_MEMORY = _Effects(reads=frozenset({ALL_MEMORY}))
CHANGES_MEMORY = _Effects(READS_MEMORY.reads, READS_MEMORY.reads)


def _joined(parts: Iterable[_Effects]) -> _Effects:
    return _Effects(*(frozenset(chain.from_iterable(sets)) for sets in zip(_Effects(), *parts)))


def _overlap(one: _Location, other: _Location) -> bool:
    if one[:2] == other[:2] and one.kind is not _Object.UNKNOWN:
        return all(ANY_MEMBER in pair or pair[0].name == pair[1].name for pair in zip(one.path, other.path))
    kinds, memories = {one.kind, other.kind}, {one.memory, other.memory}
    return _Object.PRIVATE not in kinds and kinds != {_Object.SHARED} and ("" in memories or len(memories) == 1)


def _clash(one: _Effects, other: _Effects) -> bool:
    return any(_overlap(*pair) for pair in product(one.writes, other.reads | other.writes))


def _any_clash(operands: list[_Effects]) -> bool:
    changing = [index for index, operand in enumerate(operands) if operand.writes]
    return any(_clash(operands[index], other) for index in changing for at, other in enumerate(operands) if at != index)


def _assigned_value(assignment: dict) -> dict:
    value = inner(assignment)[1]
    while value[KIND_KEY] in CASTS | {PARENTHESES}:
        value = inner(value)[0]
    return value


def _outermost_literals(value: dict) -> list[dict]:
    def outside(node: dict) -> list[dict]:
        return [] if node[KIND_KEY] in CODE_THAT_FINISHES_FIRST | {COMPOUND_LITERAL} else inner(node)

    return [node for node in clang_tree.nodes(value, outside) if node[KIND_KEY] == COMPOUND_LITERAL]


def _is_variable(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] in (VAR_DECL, PARAMETER_DECL)


def _unwrapped(node: dict) -> dict:
    while node[KIND_KEY] == PARENTHESES:
        node = inner(node)[0]
    return node


def _wp_memory(lvalue: dict) -> str:
    spelled = type_text(lvalue)
    if not is_scalar(lvalue) or "enum" in spelled:
        return ""
    if POINTERS in spelled:
        return POINTERS
    name = " ".join(word for word in spelled.split() if word not in QUALIFIERS)
    return SAME_MEMORY.get(name, name)


class _Verifier(NamedTuple):
    memory_of: Callable[[dict], str]
    functions_without_effects: frozenset[str]


WP = _Verifier(_wp_memory, FUNCTIONS_OF_THEIR_ARGUMENTS)
CBMC = _Verifier(lambda lvalue: "", FUNCTIONS_OF_THEIR_ARGUMENTS | FUNCTIONS_WITHOUT_EFFECTS_IN_CBMC)


class _UnitNames:
    def __init__(self, unit: Unit):
        in_unit = list(unit.nodes())
        structs = [node for node in in_unit if node[KIND_KEY] == RECORD_DECL and node.get("tagUsed") == STRUCT]
        self.members: dict[str, _Member] = {}
        for struct in structs:
            fields = [part for part in inner(struct) if part[KIND_KEY] == FIELD_DECL]
            stored = [field for field in fields if NAME_KEY in field or BIT_FIELD_MARK not in field]
            self.members.update({field["id"]: _Member(field.get(NAME_KEY, ""), at) for at, field in enumerate(stored)})
        self.second_names = frozenset(
            node[NAME_KEY]
            for node in in_unit
            if node[KIND_KEY] in (VAR_DECL, FUNCTION_DECL)
            and any(child[KIND_KEY] in SECOND_NAME_ATTRIBUTES for child in inner(node))
        )


class _Function:
    def __init__(self, unit: Unit, body: dict, names: _UnitNames, verifier: _Verifier):
        self.unit = unit
        self.body = body
        self.names = names
        self.verifier = verifier
        in_function = list(nodes(body))
        assembly = [node for node in in_function if node[KIND_KEY].endswith(INLINE_ASSEMBLY)]
        reachable = chain.from_iterable(inner(node) for node in chain(taken_addresses(body), assembly))
        self.automatic = {node["id"] for node in in_function if is_automatic(node)}
        self.private = self.automatic - {variable["id"] for lvalue in reachable for variable in variables(lvalue)}
        targets = [inner(node)[0] for node in in_function if node.get("opcode") == ASSIGNMENT]
        replaced = {variable["id"] for target in targets for variable in variables(target)}
        parameters = [part["id"] for part in inner(body) if part[KIND_KEY] == PARAMETER_DECL]
        self.positions = {name: str(at) for at, name in enumerate(parameters) if name in self.private - replaced}

    def locations(self, lvalue: dict) -> frozenset[_Location]:
        location = self._location(lvalue)
        named = [part["referencedDecl"] for part in nodes(lvalue) if _is_variable(part)] if location is None else []
        found = {location or ALL_MEMORY, *map(self._variable, named)}
        return frozenset(place._replace(memory=self.verifier.memory_of(lvalue)) for place in found)

    def changes_what_it_initialises(self, variable: dict, effects: _Effects) -> bool:
        named = (part["referencedDecl"]["id"] for part in nodes(variable) if _is_variable(part))
        return variable["id"] in named and any(_overlap(self._variable(variable), written) for written in effects.writes)

    def holds_from(self, position: int, target: _Location, read: _Location) -> bool:
        if target.kind is _Object.UNKNOWN or read[:2] != target[:2] or len(read.path) <= len(target.path):
            return False
        return read.path[len(target.path)].position >= position

    def seen_by_the_caller(self, locations: frozenset[_Location]) -> frozenset[_Location]:
        reachable = (
            _Location(_Object.ARGUMENT, self.positions.get(location.name, "")) if location.kind is _Object.POINTEE else location
            for location in locations
        )
        return frozenset(location for location in reachable if location.name not in self.automatic)

    def seen_in_a_call(self, locations: frozenset[_Location], arguments: list[dict]) -> frozenset[_Location]:
        behind = [self._pointee(argument) or ALL_MEMORY for argument in arguments]
        whole_objects = {str(at): location._replace(path=()) for at, location in enumerate(behind)}
        return frozenset(
            whole_objects.get(location.name, ALL_MEMORY) if location.kind is _Object.ARGUMENT else location for location in locations
        )

    def _variable(self, declaration: dict) -> _Location:
        if declaration[NAME_KEY] in self.names.second_names:
            return ALL_MEMORY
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
            return self._behind_an_offset(lvalue)
        return self._pointee(inner(lvalue)[0]) if lvalue.get("opcode") == DEREFERENCE else None

    def _member(self, member: dict) -> _Location | None:
        base = inner(member)[0]
        holder = self._pointee(base) if member.get("isArrow") else self._location(base)
        if holder is None or ANY_MEMBER in holder.path:
            return holder
        if ARRAY_WITHOUT_A_LENGTH_RE.search(type_text(member)):
            return holder._replace(path=(ANY_MEMBER,))
        return holder._replace(path=(*holder.path, self.names.members.get(member["referencedMemberDecl"], ANY_MEMBER)))

    def _behind_an_offset(self, node: dict) -> _Location | None:
        pointers = [operand for operand in inner(node) if POINTER_TYPE_RE.search(type_text(operand))]
        return self._pointee(pointers[0]) if pointers else None

    def _pointee(self, pointer: dict) -> _Location | None:
        value = _unwrapped(pointer)
        while value.get("castKind") == QUALIFIER_CAST:
            value = _unwrapped(inner(value)[0])
        if value.get("castKind") == ARRAY_DECAY or (value[KIND_KEY] == UNARY_OPERATOR and value["opcode"] == ADDRESS_OF):
            return self._location(inner(value)[0])
        if value.get("opcode") in OFFSETS:
            return self._behind_an_offset(value)
        source = _unwrapped(inner(value)[0]) if value.get("castKind") == LOAD or value.get("opcode") in STEPS else value
        if not _is_variable(source):
            return ALL_MEMORY
        return _Location(_Object.POINTEE, source["referencedDecl"]["id"])


class _EvaluationOrder:
    def __init__(self, units: list[Unit], verifier: _Verifier):
        self.functions: dict[FunctionKey, list[_Function]] = defaultdict(list)
        for unit in units:
            names = _UnitNames(unit)
            for name, body in unit.functions.items():
                self.functions[unit.key(name)].append(_Function(unit, body, names, verifier))
        self.known: dict[FunctionKey, _Effects] = dict.fromkeys(self.functions, _Effects())
        self.found: dict[tuple[str, int], None] = {}
        self.stored_by_member: dict[tuple[str, int], None] = {}

    def findings(self) -> list[tuple[str, int]]:
        before: dict[FunctionKey, _Effects] = {}
        while before != self.known:
            before = dict(self.known)
            for key, functions in self.functions.items():
                self.known[key] = _joined(map(self._effects_for_callers, functions))
        return list(self.found)

    def _effects_for_callers(self, function: _Function) -> _Effects:
        known: dict[int, _Effects] = {}
        for node in reversed(list(nodes(function.body))):
            known[id(node)] = self._node_effects(function, node, [known[id(child)] for child in inner(node)])
            if node.get("opcode") == ASSIGNMENT and self._reads_after_a_store(function, node, known):
                self.stored_by_member[node[PLACE_KEY]] = None
        effects = known[id(function.body)]
        return _Effects(function.seen_by_the_caller(effects.reads), function.seen_by_the_caller(effects.writes))

    def _reads_after_a_store(self, function: _Function, assignment: dict, known: dict[int, _Effects]) -> bool:
        target, value = inner(assignment)
        return any(
            _overlap(place, read) and (is_a_list or not function.holds_from(position, place, read))
            for literal in _outermost_literals(value)
            for position, member in enumerate(inner(inner(literal)[0]))
            if (is_a_list := any(part[KIND_KEY] == INITIALISER_LIST for part in nodes(member))) or position > 0
            for place, read in product(function.locations(target), known[id(member)].reads)
        )

    def _node_effects(self, function: _Function, node: dict, operands: list[_Effects]) -> _Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        effects = _joined(operands)
        if kind.endswith(INLINE_ASSEMBLY):
            return _joined([effects, CHANGES_MEMORY])
        if kind == VAR_DECL and function.changes_what_it_initialises(node, effects):
            self._report(node)
        if not kind.endswith(EXPRESSION_KINDS):
            return effects._replace(unfinished=frozenset())
        if kind in CONDITIONALS or (kind == BINARY_OPERATOR and opcode in OPERATORS_WITH_A_FIXED_ORDER):
            return effects._replace(unfinished=_joined(operands[1:]).unfinished)
        if _any_clash(operands):
            self._report(node)
        if kind == CALL:
            return _joined([effects._replace(unfinished=frozenset()), self._call_effects(function, node)])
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

    def _call_effects(self, function: _Function, call: dict) -> _Effects:
        callee = called_function(call)
        if callee is None or callee in function.names.second_names:
            return CHANGES_MEMORY
        key = function.unit.key(callee)
        if key in self.known:
            return _Effects(*(function.seen_in_a_call(locations, inner(call)[1:]) for locations in self.known[key]))
        if callee in function.verifier.functions_without_effects or callee.startswith(HARNESS_INPUT_PREFIX):
            return _Effects()
        return READS_MEMORY if callee in READ_ONLY_LIBRARY_FUNCTIONS else CHANGES_MEMORY

    def _report(self, node: dict) -> None:
        self.found[node[PLACE_KEY]] = None


def expressions_wp_may_order_differently(units: list[Unit]) -> list[tuple[str, int]]:
    return _EvaluationOrder(units, WP).findings()


def expressions_cbmc_may_order_differently(units: list[Unit]) -> list[tuple[str, int]]:
    order = _EvaluationOrder(units, CBMC)
    return [*order.findings(), *order.stored_by_member]
