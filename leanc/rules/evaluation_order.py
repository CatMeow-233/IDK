from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Callable, Iterable
from enum import Enum
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import (
    ASM_LABEL_KIND,
    FUNCTION_DECL,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    RECORD_DECL,
    EXTERN_STORAGE,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    VAR_DECL,
    is_constant_object,
)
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
    without_parentheses,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, without_casts
from leanc.rules.library_models import ERRNO_FUNCTION, TEXT_WRITERS

__all__ = [
    "STORED_BY_MEMBER",
    "UNFIXED_ORDER",
    "OpenPlaces",
    "expressions_cbmc_may_order_differently",
    "expressions_wp_may_order_differently",
]

ASSIGNMENT = "="
OFFSETS = frozenset({"+", "-"})
ATOMIC_BUILT_IN = "AtomicExpr"
VARIABLE_ARGUMENT = "VAArgExpr"
INLINE_ASSEMBLY = "AsmStmt"
ASSEMBLY = (INLINE_ASSEMBLY, "AsmDecl")
COMPOUND_LITERAL = "CompoundLiteralExpr"
CODE_THAT_FINISHES_FIRST = frozenset({CALL, "StmtExpr"})
QUALIFIER_CAST = "NoOp"
POINTER_CAST = "BitCast"
STRING_LITERAL = "StringLiteral"
VOLATILE = "volatile"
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
ALLOCATORS = frozenset({"malloc", "calloc"})
CHECKS_OF_THE_HARNESS = frozenset({"__CPROVER_assume", "__CPROVER_assert"})
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {
        "strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr", "strspn", "strcspn",
        "strpbrk",
    }
)
COPYING_LIBRARY_FUNCTIONS = frozenset({"memcpy", "memmove", "memset", "strcpy", "strncpy", "strcat", "strncat", *TEXT_WRITERS})
UNFIXED_ORDER = (
    "one part of this expression or initializer changes what another part reads or changes, and the compiler may evaluate "
    "and store them in another order than the verifier; compute the parts in separate statements (a call that can "
    "reach a function without a body here counts as changing all memory, and two pointers count as pointing to one object)"
)


STORED_BY_MEMBER = (
    "the verifier stores this struct literal member by member, so a value it reads later may already be replaced by an earlier "
    "member; store the literal in a second variable first"
)


class OpenPlaces(NamedTuple):
    unfixed: dict[tuple[str, int], str]
    stored_by_member: list[tuple[str, int]]


class _Object(Enum):
    PRIVATE = "an object that is never changed or that no pointer reaches"
    LOCAL = "another local variable"
    SHARED = "another variable"
    OUTSIDE = "what a parameter that is never replaced points to, no variable of the same call"
    POINTEE = "what another pointer variable points to"
    ARGUMENT = "what an argument of a call points to"
    UNKNOWN = "any memory"


class _Member(NamedTuple):
    name: str
    position: int


BEHIND_A_VARIABLE = frozenset({_Object.OUTSIDE, _Object.POINTEE})
UNKNOWN_FUNCTION: FunctionKey = (None, None)


class _Location(NamedTuple):
    kind: _Object = _Object.UNKNOWN
    name: str = ""
    path: tuple[_Member, ...] = ()
    memory: str = ""


class _Effects(NamedTuple):
    reads: frozenset[_Location] = frozenset()
    writes: frozenset[_Location] = frozenset()
    unfinished: frozenset[_Location] = frozenset()


APART = ({_Object.LOCAL}, {_Object.SHARED}, {_Object.LOCAL, _Object.SHARED}, {_Object.LOCAL, _Object.OUTSIDE})
ANY_MEMBER = _Member("*", 0)
ALL_MEMORY = _Location()
ERRNO = _Location(_Object.PRIVATE, ERRNO_FUNCTION)
LITERAL = _Location(_Object.PRIVATE, STRING_LITERAL)
CHANGES_MEMORY = _Effects(frozenset({ALL_MEMORY}), frozenset({ALL_MEMORY}))


def _joined(parts: Iterable[_Effects]) -> _Effects:
    return _Effects(*(frozenset(chain.from_iterable(sets)) for sets in zip(_Effects(), *parts)))


def _overlap(one: _Location, other: _Location) -> bool:
    if one[:2] == other[:2] and one.kind is not _Object.UNKNOWN:
        return all(ANY_MEMBER in pair or pair[0].name == pair[1].name for pair in zip(one.path, other.path))
    kinds, memories = {one.kind, other.kind}, {one.memory, other.memory}
    return _Object.PRIVATE not in kinds and kinds not in APART and ("" in memories or len(memories) == 1)


def _clashes(operands: list[_Effects]) -> list[tuple[_Location, _Location]]:
    beside = (
        product(operand.writes, other.reads | other.writes)
        for index, operand in enumerate(operands)
        if operand.writes
        for at, other in enumerate(operands)
        if at != index
    )
    return [pair for pairs in beside for pair in pairs if _overlap(*pair)]


def _clash_text(changed: str, used: str) -> str:
    return f"changes {changed} and uses " + ("it in another part" if changed == used else f"{used}, which may be the same object")


def _outermost_literals(value: dict) -> list[dict]:
    def outside(node: dict) -> list[dict]:
        return [] if node[KIND_KEY] in CODE_THAT_FINISHES_FIRST | {COMPOUND_LITERAL} else inner(node)

    return [node for node in clang_tree.nodes(value, outside) if node[KIND_KEY] == COMPOUND_LITERAL]


def _is_variable(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] in (VAR_DECL, PARAMETER_DECL)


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
    reads_every_caller: bool


WP = _Verifier(_wp_memory, reads_every_caller=False)
CBMC = _Verifier(lambda lvalue: "", reads_every_caller=True)


class _Program:
    def __init__(self, units: list[Unit], verifier: _Verifier):
        self.memory_of = verifier.memory_of
        self.names = {unit.name: _UnitNames(unit) for unit in units}
        whole = units if verifier.reads_every_caller else []
        in_units = [node for unit in whole for node in unit.nodes()]
        uses_of_errno = [node for node in in_units if _names_a_function(node) and node["referencedDecl"][NAME_KEY] == ERRNO_FUNCTION]
        self.errno = ERRNO if whole and not _has_a_pointer_to_errno(uses_of_errno, in_units) else ALL_MEMORY
        self.allocators = ALLOCATORS.difference(*(unit.functions for unit in units)) if whole else frozenset()
        self.changed_errno = frozenset({self.errno}) if uses_of_errno else frozenset()
        allocation = _Effects(writes=self.changed_errno)
        without_effects = FUNCTIONS_OF_THEIR_ARGUMENTS | (CHECKS_OF_THE_HARNESS if whole else frozenset())
        self.library = {**dict.fromkeys(without_effects, _Effects()), **dict.fromkeys(self.allocators, allocation)}
        self.used_as_values = {key for unit in whole for key in _functions_used_as_values(unit, self.names[unit.name].second_names)}
        unreached = (_Location(_Object.PRIVATE, name) for names in self.names.values() for name in names.unreached)
        everything = frozenset({ALL_MEMORY, self.errno, *unreached})
        self.unknown_code = _Effects(everything, everything)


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
        self.variables = {node["referencedDecl"]["id"]: node["referencedDecl"][NAME_KEY] for node in in_unit if _is_variable(node)}
        self.constants = {node["id"] for node in in_unit if _is_a_constant(node)}
        assembly = any(node[KIND_KEY].endswith(ASSEMBLY) for node in in_unit)
        self.unreached = frozenset() if self.second_names or assembly else _unreached_static_variables(unit, in_unit)


def _is_a_constant(node: dict) -> bool:
    return node[KIND_KEY] == VAR_DECL and "init" in node and is_constant_object(node) and VOLATILE not in type_text(node)


def _reached_variables(root: dict) -> list[dict]:
    assembly = (node for node in nodes(root) if node[KIND_KEY].endswith(ASSEMBLY))
    reachable = chain.from_iterable(inner(node) for node in chain(taken_addresses(root), assembly))
    return [variable for lvalue in reachable for variable in variables(lvalue)]


def _unreached_static_variables(unit: Unit, in_unit: list[dict]) -> frozenset[str]:
    declared = [node for node in in_unit if node[KIND_KEY] == VAR_DECL]
    static = {node[NAME_KEY] for node in declared if node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE}
    at_file_scope = {id(node) for node in unit.declarations}
    external = {
        node[NAME_KEY]
        for node in declared
        if node.get(STORAGE_CLASS_KEY) == EXTERN_STORAGE or (id(node) in at_file_scope and node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE)
    }
    reached = {variable[NAME_KEY] for declaration in unit.declarations for variable in _reached_variables(declaration)}
    return frozenset(static - external - reached)


def _names_a_function(node: dict) -> bool:
    return node[KIND_KEY] == REFERENCE and node["referencedDecl"][KIND_KEY] == FUNCTION_DECL


def _has_a_pointer_to_errno(uses: list[dict], in_units: list[dict]) -> bool:
    around = {id(part): node for node in in_units for part in inner(node)} if uses else {}

    def user_of(node: dict) -> dict:
        user = around[id(node)]
        while user[KIND_KEY] in CASTS | {PARENTHESES}:
            user = around[id(user)]
        return user

    def is_read_or_assigned(use: dict) -> bool:
        call = user_of(use)
        if call[KIND_KEY] != CALL or called_function(call) != ERRNO_FUNCTION:
            return False
        place = user_of(call)
        return _is_unary(place, DEREFERENCE) and not _is_unary(user_of(place), ADDRESS_OF)

    return not all(map(is_read_or_assigned, uses))


def _is_unary(node: dict, opcode: str) -> bool:
    return node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == opcode


def _functions_used_as_values(unit: Unit, second_names: frozenset[str]) -> Iterable[FunctionKey]:
    in_unit = list(unit.nodes())
    called = {id(without_casts(inner(node)[0])) for node in in_unit if node[KIND_KEY] == CALL}
    for node in in_unit:
        if _names_a_function(node) and id(node) not in called:
            name = node["referencedDecl"][NAME_KEY]
            yield UNKNOWN_FUNCTION if name in second_names else unit.key(name)


class _Function:
    def __init__(self, unit: Unit, body: dict, program: _Program):
        self.unit = unit
        self.body = body
        self.names = program.names[unit.name]
        self.program = program
        in_function = list(nodes(body))
        self.automatic = {node["id"] for node in in_function if is_automatic(node)}
        self.private = self.automatic - {variable["id"] for variable in _reached_variables(body)}
        assignments = [inner(node) for node in in_function if node.get("opcode") == ASSIGNMENT]
        replaced = {variable["id"] for target, _ in assignments for variable in variables(target)}
        parameters = [part["id"] for part in inner(body) if part[KIND_KEY] == PARAMETER_DECL]
        self.positions = {name: str(at) for at, name in enumerate(parameters) if name in self.private - replaced}
        stored = [(variable["id"], value) for target, value in assignments for variable in variables(target)]
        declared = [node for node in in_function if node[KIND_KEY] == VAR_DECL]
        stored += [(node["id"], inner(node)[0]) for node in declared if "init" in node]
        others = {name for name, value in stored if not self._is_a_new_block(value)}
        self.fresh = ({name for name, _ in stored} - others) & self.private & {node["id"] for node in declared}

    def _is_a_new_block(self, value: dict) -> bool:
        value = without_casts(value)
        return value.get("value") == "0" or (value[KIND_KEY] == CALL and called_function(value) in self.program.allocators)

    def locations(self, lvalue: dict) -> frozenset[_Location]:
        location = self._location(lvalue)
        named = [part["referencedDecl"] for part in nodes(lvalue) if _is_variable(part)] if location is None else []
        found = {location or ALL_MEMORY, *map(self._variable, named)}
        return frozenset(place._replace(memory=self.program.memory_of(lvalue)) for place in found)

    def changes_what_it_initialises(self, variable: dict, effects: _Effects) -> bool:
        named = (part["referencedDecl"]["id"] for part in nodes(variable) if _is_variable(part))
        return variable["id"] in named and any(_overlap(self._variable(variable), written) for written in effects.writes)

    def shown(self, location: _Location) -> str:
        if location.kind is _Object.UNKNOWN:
            return "what a pointer points to"
        name = "errno" if location == self.program.errno else self.names.variables.get(location.name, location.name)
        path = ".".join(member.name for member in location.path if member.name and member is not ANY_MEMBER)
        if location.kind in BEHIND_A_VARIABLE:
            return f"{name}->{path}" if path else f"*{name}"
        return f"{name}.{path}" if path else name

    def holds_from(self, position: int, target: _Location, read: _Location) -> bool:
        depth = len(target.path)
        if target.kind is _Object.UNKNOWN or read[:2] != target[:2] or read.path[:depth] != target.path or len(read.path) == depth:
            return False
        return read.path[depth].position >= position

    def seen_by_the_caller(self, locations: frozenset[_Location]) -> frozenset[_Location]:
        reachable = (
            _Location(_Object.ARGUMENT, self.positions.get(location.name, "")) if location.kind in BEHIND_A_VARIABLE else location
            for location in locations
            if location.name not in self.fresh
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
        if declaration["id"] in self.automatic:
            return _Location(_Object.PRIVATE if declaration["id"] in self.private else _Object.LOCAL, declaration["id"])
        is_out_of_reach = declaration["id"] in self.names.constants or declaration[NAME_KEY] in self.names.unreached
        return _Location(_Object.PRIVATE if is_out_of_reach else _Object.SHARED, declaration[NAME_KEY])

    def _location(self, lvalue: dict) -> _Location | None:
        if _is_variable(lvalue):
            return self._variable(lvalue["referencedDecl"])
        kind = lvalue[KIND_KEY]
        if kind == STRING_LITERAL:
            return LITERAL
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
        behind = self._pointee(pointers[0]) if pointers else None
        if behind is None or not behind.path or (node[KIND_KEY] == SUBSCRIPT and pointers[0].get("castKind") == ARRAY_DECAY):
            return behind
        return behind._replace(path=(ANY_MEMBER,))

    def _pointee(self, pointer: dict) -> _Location | None:
        value = without_parentheses(pointer)
        while value.get("castKind") == QUALIFIER_CAST:
            value = without_parentheses(inner(value)[0])
        if value.get("castKind") == POINTER_CAST:
            behind = self._pointee(inner(value)[0])
            return behind and behind._replace(path=(ANY_MEMBER,))
        if value.get("castKind") == ARRAY_DECAY or _is_unary(value, ADDRESS_OF):
            return self._location(inner(value)[0])
        if value[KIND_KEY] == CALL and called_function(value) == ERRNO_FUNCTION:
            return self.program.errno
        if value.get("opcode") in OFFSETS:
            return self._behind_an_offset(value)
        source = without_parentheses(inner(value)[0]) if value.get("castKind") == LOAD or value.get("opcode") in STEPS else value
        if not _is_variable(source):
            return ALL_MEMORY
        name = source["referencedDecl"]["id"]
        return _Location(_Object.OUTSIDE if name in self.positions else _Object.POINTEE, name)


class _EvaluationOrder:
    def __init__(self, units: list[Unit], verifier: _Verifier):
        self.program = _Program(units, verifier)
        self.functions: dict[FunctionKey, list[_Function]] = defaultdict(list)
        for unit in units:
            for name, body in unit.functions.items():
                self.functions[unit.key(name)].append(_Function(unit, body, self.program))
        self.known: dict[FunctionKey, _Effects] = dict.fromkeys(self.functions, _Effects())
        self.found: dict[tuple[str, int], str] = {}
        self.stored_by_member: dict[tuple[str, int], None] = {}
        self._follow_the_calls()

    def _follow_the_calls(self) -> None:
        callers = self._callers()
        pending = dict.fromkeys(self.functions)
        while pending:
            key = next(iter(pending))
            del pending[key]
            effects = _joined(map(self._effects_for_callers, self.functions[key]))
            if effects != self.known[key]:
                self.known[key] = effects
                pending |= callers[key]

    def _callers(self) -> dict[FunctionKey, dict[FunctionKey, None]]:
        callers: dict[FunctionKey, dict[FunctionKey, None]] = defaultdict(dict)
        for key, functions in self.functions.items():
            for function in functions:
                calls = (node for node in nodes(function.body) if node[KIND_KEY] == CALL)
                for callee in chain.from_iterable(self._callees(function, call) for call in calls):
                    callers[callee][key] = None
        return callers

    def _callees(self, function: _Function, call: dict) -> set[FunctionKey]:
        callee = called_function(call)
        return self.program.used_as_values if callee is None else {function.unit.key(callee)}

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
            return _joined([effects, self.program.unknown_code])
        if kind == VAR_DECL and function.changes_what_it_initialises(node, effects):
            self._report(node, f"changes {node[NAME_KEY]}, which it initializes")
        if not kind.endswith(EXPRESSION_KINDS):
            return effects._replace(unfinished=frozenset())
        if kind in CONDITIONALS or (kind == BINARY_OPERATOR and opcode in OPERATORS_WITH_A_FIXED_ORDER):
            return effects._replace(unfinished=_joined(operands[1:]).unfinished)
        if clashes := _clashes(operands):
            self._report(node, min(_clash_text(function.shown(changed), function.shown(used)) for changed, used in clashes))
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
        if node["opcode"] == ASSIGNMENT and (value := without_casts(inner(node)[1])).get("opcode") == ASSIGNMENT:
            unfinished -= function.locations(inner(value)[0])
        if changed := [function.shown(location) for location in target & unfinished if location.name]:
            self._report(node, f"changes {min(changed)} twice")
        return _Effects(writes=target, unfinished=target)

    def _call_effects(self, function: _Function, call: dict) -> _Effects:
        arguments = inner(call)[1:]
        callee = called_function(call)
        callees = self._callees(function, call)
        if callee in function.names.second_names:
            effects = self.program.unknown_code
        elif callees and callees <= self.known.keys():
            effects = _joined(self.known[key] for key in callees)
        else:
            effects = self._library_effects(callee, arguments)
        return _Effects(*(function.seen_in_a_call(locations, arguments) for locations in effects))

    def _library_effects(self, callee: str | None, arguments: list[dict]) -> _Effects:
        if callee is None:
            return self.program.unknown_code
        if callee in self.program.library or callee.startswith(HARNESS_INPUT_PREFIX):
            return self.program.library.get(callee, _Effects())
        given = [at for at, argument in enumerate(arguments) if POINTER_TYPE_RE.search(type_text(argument))]
        if not given or callee not in READ_ONLY_LIBRARY_FUNCTIONS | COPYING_LIBRARY_FUNCTIONS:
            return self.program.unknown_code
        behind = [_Location(_Object.ARGUMENT, str(at)) for at in given]
        written = frozenset(behind[:1] if callee in COPYING_LIBRARY_FUNCTIONS else ())
        return _Effects(frozenset(behind), written | (self.program.changed_errno if callee in TEXT_WRITERS else frozenset()))

    def _report(self, node: dict, clash: str) -> None:
        self.found[node[PLACE_KEY]] = clash


def expressions_wp_may_order_differently(units: list[Unit]) -> list[tuple[str, int]]:
    return list(_EvaluationOrder(units, WP).found)


def expressions_cbmc_may_order_differently(units: list[Unit]) -> OpenPlaces:
    order = _EvaluationOrder(units, CBMC)
    return OpenPlaces(order.found, [*order.stored_by_member])
