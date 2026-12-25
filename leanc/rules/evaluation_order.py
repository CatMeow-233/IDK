from __future__ import annotations

from collections import defaultdict
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, VAR_DECL
from leanc.rules import clang_tree
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, LOAD, STEPS, FunctionKey, Unit, called_function, inner, nodes, type_text,
)
from leanc.rules.clang_tree import INITIALISER_LIST, without_casts
from leanc.rules.memory_places import (
    ALL_MEMORY, ASSIGNMENT, CBMC, INLINE_ASSEMBLY, POINTER_TYPE_RE, WP, Effects, FunctionPlaces, Location, PlaceKind, Program, Verifier,
    joined, overlap,
)

__all__ = [
    "STORED_BY_MEMBER",
    "UNFIXED_ORDER",
    "OpenPlaces",
    "expressions_cbmc_may_order_differently",
    "expressions_wp_may_order_differently",
]

ATOMIC_BUILT_IN = "AtomicExpr"
VARIABLE_ARGUMENT = "VAArgExpr"
COMPOUND_LITERAL = "CompoundLiteralExpr"
CODE_THAT_FINISHES_FIRST = frozenset({CALL, "StmtExpr"})
EXPRESSION_KINDS = ("Expr", "Operator")
CONDITIONALS = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
OPERATORS_WITH_A_FIXED_ORDER = frozenset({",", "&&", "||"})
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {
        "strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr", "strspn", "strcspn",
        "strpbrk",
    }
)
COPYING_LIBRARY_FUNCTIONS = frozenset({"memcpy", "memmove", "memset", "strcpy", "strncpy", "strcat", "strncat"})
CHANGES_MEMORY = Effects(frozenset({ALL_MEMORY}), frozenset({ALL_MEMORY}))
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


def _clashes(operands: list[Effects]) -> list[tuple[Location, Location]]:
    beside = (
        product(operand.writes, other.reads | other.writes)
        for index, operand in enumerate(operands)
        if operand.writes
        for at, other in enumerate(operands)
        if at != index
    )
    return [pair for pairs in beside for pair in pairs if overlap(*pair)]


def _clash_text(changed: str, used: str) -> str:
    return f"changes {changed} and uses " + ("it in another part" if changed == used else f"{used}, which may be the same object")


def _outermost_literals(value: dict) -> list[dict]:
    def outside(node: dict) -> list[dict]:
        return [] if node[KIND_KEY] in CODE_THAT_FINISHES_FIRST | {COMPOUND_LITERAL} else inner(node)

    return [node for node in clang_tree.nodes(value, outside) if node[KIND_KEY] == COMPOUND_LITERAL]


class _EvaluationOrder:
    def __init__(self, units: list[Unit], verifier: Verifier):
        self.program = Program(units, verifier)
        self.functions: dict[FunctionKey, list[FunctionPlaces]] = defaultdict(list)
        for unit in units:
            for name, body in unit.functions.items():
                self.functions[unit.key(name)].append(FunctionPlaces(unit, body, self.program))
        self.known: dict[FunctionKey, Effects] = dict.fromkeys(self.functions, Effects())
        self.found: dict[tuple[str, int], str] = {}
        self.stored_by_member: dict[tuple[str, int], None] = {}
        self._follow_the_calls()

    def _follow_the_calls(self) -> None:
        callers = self._callers()
        pending = dict.fromkeys(self.functions)
        while pending:
            key = next(iter(pending))
            del pending[key]
            effects = joined(map(self._effects_for_callers, self.functions[key]))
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

    def _callees(self, function: FunctionPlaces, call: dict) -> set[FunctionKey]:
        callee = called_function(call)
        return self.program.used_as_values if callee is None else {function.unit.key(callee)}

    def _effects_for_callers(self, function: FunctionPlaces) -> Effects:
        known: dict[int, Effects] = {}
        for node in reversed(list(nodes(function.body))):
            known[id(node)] = self._node_effects(function, node, [known[id(child)] for child in inner(node)])
            if node.get("opcode") == ASSIGNMENT and self._reads_after_a_store(function, node, known):
                self.stored_by_member[node[PLACE_KEY]] = None
        effects = known[id(function.body)]
        return Effects(function.seen_by_the_caller(effects.reads), function.seen_by_the_caller(effects.writes))

    def _reads_after_a_store(self, function: FunctionPlaces, assignment: dict, known: dict[int, Effects]) -> bool:
        target, value = inner(assignment)
        return any(
            overlap(place, read) and (is_a_list or not function.holds_from(position, place, read))
            for literal in _outermost_literals(value)
            for position, member in enumerate(inner(inner(literal)[0]))
            if (is_a_list := any(part[KIND_KEY] == INITIALISER_LIST for part in nodes(member))) or position > 0
            for place, read in product(function.locations(target), known[id(member)].reads)
        )

    def _node_effects(self, function: FunctionPlaces, node: dict, operands: list[Effects]) -> Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        effects = joined(operands)
        if kind.endswith(INLINE_ASSEMBLY):
            return joined([effects, self.program.unknown_code])
        if kind == VAR_DECL and function.changes_what_it_initialises(node, effects):
            self._report(node, f"changes {node[NAME_KEY]}, which it initializes")
        if not kind.endswith(EXPRESSION_KINDS):
            return effects._replace(unfinished=frozenset())
        if kind in CONDITIONALS or (kind == BINARY_OPERATOR and opcode in OPERATORS_WITH_A_FIXED_ORDER):
            return effects._replace(unfinished=joined(operands[1:]).unfinished)
        if clashes := _clashes(operands):
            self._report(node, min(_clash_text(function.shown(changed), function.shown(used)) for changed, used in clashes))
        if kind == CALL:
            return joined([effects._replace(unfinished=frozenset()), self._call_effects(function, node)])
        if kind in (ATOMIC_BUILT_IN, VARIABLE_ARGUMENT):
            return joined([effects, CHANGES_MEMORY])
        if node.get("castKind") == LOAD:
            return joined([effects, Effects(reads=function.locations(inner(node)[0]))])
        if opcode in STEPS or opcode == ASSIGNMENT or kind == COMPOUND_ASSIGNMENT:
            return joined([effects, self._assignment_effects(function, node, effects.unfinished)])
        return effects

    def _assignment_effects(self, function: FunctionPlaces, node: dict, unfinished: frozenset[Location]) -> Effects:
        target = function.locations(inner(node)[0])
        if node["opcode"] == ASSIGNMENT and (value := without_casts(inner(node)[1])).get("opcode") == ASSIGNMENT:
            unfinished -= function.locations(inner(value)[0])
        if changed := [function.shown(location) for location in target & unfinished if location.name]:
            self._report(node, f"changes {min(changed)} twice")
        return Effects(writes=target, unfinished=target)

    def _call_effects(self, function: FunctionPlaces, call: dict) -> Effects:
        arguments = inner(call)[1:]
        callee = called_function(call)
        callees = self._callees(function, call)
        if callee in function.names.second_names:
            effects = self.program.unknown_code
        elif callees and callees <= self.known.keys():
            effects = joined(self.known[key] for key in callees)
        else:
            effects = self._library_effects(callee, arguments)
        return Effects(*(function.seen_in_a_call(locations, arguments) for locations in effects))

    def _library_effects(self, callee: str | None, arguments: list[dict]) -> Effects:
        if callee is None:
            return self.program.unknown_code
        if callee in self.program.library or callee.startswith(HARNESS_INPUT_PREFIX):
            return self.program.library.get(callee, Effects())
        given = [at for at, argument in enumerate(arguments) if POINTER_TYPE_RE.search(type_text(argument))]
        if not given or callee not in READ_ONLY_LIBRARY_FUNCTIONS | COPYING_LIBRARY_FUNCTIONS:
            return self.program.unknown_code
        behind = [Location(PlaceKind.ARGUMENT, str(at)) for at in given]
        return Effects(frozenset(behind), frozenset(behind[:1] if callee in COPYING_LIBRARY_FUNCTIONS else ()))

    def _report(self, node: dict, clash: str) -> None:
        self.found[node[PLACE_KEY]] = clash


def expressions_wp_may_order_differently(units: list[Unit]) -> list[tuple[str, int]]:
    return list(_EvaluationOrder(units, WP).found)


def expressions_cbmc_may_order_differently(units: list[Unit]) -> OpenPlaces:
    order = _EvaluationOrder(units, CBMC)
    return OpenPlaces(order.found, [*order.stored_by_member])
