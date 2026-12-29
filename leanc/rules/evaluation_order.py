from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, VAR_DECL
from leanc.rules import clang_tree
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, LOAD, PARENTHESES, STEPS, VARIABLE_ARGUMENT, FunctionKey, Unit, called_function, inner, nodes, type_text,
)
from leanc.rules.clang_tree import IMPLICIT_CAST, INITIALISER_LIST, POINTER_CAST, Wrap, source_offset, without_casts
from leanc.rules.inserted_checks import OPEN_ORDER, REPLACED_MEMBER, asserted_before
from leanc.rules.library_models import TEXT_WRITERS
from leanc.rules.memory_places import (
    ALL_MEMORY, ASSIGNMENT, CBMC, COMPOUND_LITERAL, INLINE_ASSEMBLY, POINTER_TYPE_RE, WP, Effects, FunctionPlaces, Location, PlaceKind,
    Program, Verifier, argument_at, is_a_null_pointer, is_written_out, joined, overlap,
)
from leanc.rules.order_checks import (
    CONDITIONALS, EXPRESSION_KINDS, OPERATORS_WITH_A_FIXED_ORDER, Access, Pair, apart, pairs_to_compare, start_of_the_value,
)

__all__ = [
    "STORED_BY_MEMBER",
    "UNFIXED_ORDER",
    "OpenPlaces",
    "OrderCheck",
    "expressions_cbmc_may_order_differently",
    "expressions_wp_may_order_differently",
]

ATOMIC_BUILT_IN = "AtomicExpr"
STATEMENT_EXPRESSION = "StmtExpr"
CODE_THAT_FINISHES_FIRST = frozenset({CALL, STATEMENT_EXPRESSION})
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {
        "strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr", "strspn", "strcspn",
        "strpbrk", "atoi", "atol", "atoll",
    }
)
MAY_CHANGE_ERRNO = TEXT_WRITERS | STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS
COPYING_LIBRARY_FUNCTIONS = ("memcpy", "memmove", "memset", "strcpy", "strncpy", "strcat", "strncat")
STEPS_OF_A_LIST = ("__builtin_va_start", "__builtin_va_copy", "__builtin_va_end")
WRITTEN_ARGUMENT = {**dict.fromkeys(MAY_CHANGE_ERRNO, 1), **dict.fromkeys((*COPYING_LIBRARY_FUNCTIONS, *TEXT_WRITERS, *STEPS_OF_A_LIST), 0)}
CHANGES_MEMORY = Effects(frozenset({ALL_MEMORY}), frozenset({ALL_MEMORY}))
UNFIXED_ORDER = (
    "one part of this expression or initializer changes what another part reads or changes, and the compiler may evaluate "
    "and store them in another order than the verifier; compute one of the parts in a statement of its own first, for example "
    "`c = next(in); out[n++] = c;` (a call that can reach a function without a body here counts as changing all memory)"
)
STORED_BY_MEMBER = (
    "the verifier stores this struct literal member by member, so a value it reads later may already be replaced by an earlier "
    "member; store the literal in a second variable first"
)
Place = tuple[str, int]


class OrderCheck(NamedTuple):
    unit: str
    place: Place
    clash: str
    failure: str
    wrap: Wrap

    @property
    def key(self) -> str:
        return f"{self.unit}@{self.wrap.begin}-{self.wrap.end}{self.wrap.opening}"


class OpenPlaces(NamedTuple):
    unfixed: dict[Place, str]
    stored_by_member: list[Place]
    checks: tuple[OrderCheck, ...] = ()


def _clashes(operands: list[Effects]) -> list[tuple[Location, Location]]:
    beside = (
        product(operand.writes, other.reads | other.writes)
        for index, operand in enumerate(operands)
        if operand.writes
        for at, other in enumerate(operands)
        if at != index
    )
    return [pair for pairs in beside for pair in pairs if overlap(*pair)]


def _is_out_of_sight(access: Access) -> bool:
    return access.node[KIND_KEY] == CALL and access.location.kind is PlaceKind.UNKNOWN


def _shown(function: FunctionPlaces, access: Access) -> str:
    if not _is_out_of_sight(access):
        return function.shown(access.location)
    callee = called_function(access.node)
    return f"memory that {callee}() may reach" if callee else "memory that a function behind a pointer may reach"


def _clash_text(function: FunctionPlaces, pair: Pair) -> str:
    changed, used = (_shown(function, access) for access in pair)
    return f"changes {changed} and uses " + ("it in another part" if changed == used else f"{used}, which may be the same object")


def _most_telling(function: FunctionPlaces, pairs: list[Pair]) -> Pair:
    return min(pairs, key=lambda pair: (not any(map(_is_out_of_sight, pair)), _clash_text(function, pair)))


def _of_unknown_places(effects: Effects, node: dict) -> Iterator[Access]:
    yield from (Access(location, False, node) for location in effects.reads)
    yield from (Access(location, True, node) for location in effects.writes)


def _inside(root: dict, accesses: list[Access]) -> list[Access]:
    parts = {id(node) for node in nodes(root)}
    return [access for access in accesses if id(access.node) in parts and not access.is_write]


def _outermost_literals(value: dict) -> list[dict]:
    def outside(node: dict) -> list[dict]:
        return [] if node[KIND_KEY] in CODE_THAT_FINISHES_FIRST | {COMPOUND_LITERAL} else inner(node)

    return [node for node in clang_tree.nodes(value, outside) if node[KIND_KEY] == COMPOUND_LITERAL]


def _is_an_assignment(node: dict) -> bool:
    return node.get("opcode") in (*STEPS, ASSIGNMENT) or node[KIND_KEY] == COMPOUND_ASSIGNMENT


def _keeps_its_type(argument: dict) -> bool:
    while argument[KIND_KEY] in (IMPLICIT_CAST, PARENTHESES):
        if argument.get("castKind") == POINTER_CAST:
            return False
        argument = inner(argument)[0]
    return True


def _names_the_place(argument: dict, location: Location, call: dict) -> bool:
    if POINTER_TYPE_RE.search(type_text(argument)) is None:
        return False
    if location.behind is None:
        return True
    return _keeps_its_type(argument) and is_written_out(call) and location.behind.declared_at < source_offset(call)


def _pairs_of_operands(operands: list[list[Access]]) -> list[Pair]:
    return [
        (one, other)
        for at, operand in enumerate(operands)
        for among, beside in enumerate(operands)
        for one, other in (product(operand, beside) if at != among else ())
        if one.is_write and (at < among or not other.is_write) and overlap(one.location, other.location)
    ]


class _EvaluationOrder:
    def __init__(self, units: list[Unit], verifier: Verifier):
        self.program = Program(units, verifier)
        self.functions: dict[FunctionKey, list[FunctionPlaces]] = defaultdict(list)
        for unit in units:
            for name, body in unit.functions.items():
                self.functions[unit.key(name)].append(FunctionPlaces(unit, body, self.program))
        self.known: dict[FunctionKey, Effects] = dict.fromkeys(self.functions, Effects())
        self.found: dict[Place, str] = {}
        self.clashing: dict[int, tuple[FunctionPlaces, dict]] = {}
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
        return function.seen_by_the_caller(known[id(function.body)])

    def _node_effects(self, function: FunctionPlaces, node: dict, operands: list[Effects]) -> Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        effects = joined(operands)
        if kind == VAR_DECL and function.changes_what_it_initialises(node, effects):
            self.report(node, f"changes {node[NAME_KEY]}, which it initializes")
        if own := list(self._own_accesses(function, node)):
            reads, writes = (frozenset(access.location for access in own if access.is_write is is_write) for is_write in (False, True))
            effects = joined([effects, Effects(reads, writes)])
        if not kind.endswith(EXPRESSION_KINDS):
            return effects._replace(unfinished=frozenset())
        if kind in CONDITIONALS or (kind == BINARY_OPERATOR and opcode in OPERATORS_WITH_A_FIXED_ORDER):
            return effects._replace(unfinished=joined(operands[1:]).unfinished)
        if _clashes(operands):
            self.clashing[id(node)] = (function, node)
        if kind == CALL:
            return effects._replace(unfinished=frozenset())
        if _is_an_assignment(node):
            return effects._replace(unfinished=self._unfinished(function, node, effects.unfinished))
        return effects

    def _unfinished(self, function: FunctionPlaces, node: dict, unfinished: frozenset[Location]) -> frozenset[Location]:
        target = function.locations(inner(node)[0])
        if node["opcode"] == ASSIGNMENT and (value := without_casts(inner(node)[1])).get("opcode") == ASSIGNMENT:
            unfinished -= function.locations(inner(value)[0])
        if changed := [function.shown(location) for location in target & unfinished if location.name]:
            self.report(node, f"changes {min(changed)} twice")
        return target | unfinished

    def _own_accesses(self, function: FunctionPlaces, node: dict) -> Iterator[Access]:
        kind = node[KIND_KEY]
        if kind == CALL:
            yield from self._accesses_of_a_call(function, node)
        elif kind == ATOMIC_BUILT_IN:
            yield from _of_unknown_places(CHANGES_MEMORY, node)
        elif kind == VARIABLE_ARGUMENT:
            moved = frozenset({function.behind(inner(node)[0])})
            yield from _of_unknown_places(Effects(moved, moved), node)
        elif kind.endswith(INLINE_ASSEMBLY):
            yield from _of_unknown_places(self.program.unknown_code, node)
        elif node.get("castKind") == LOAD or _is_an_assignment(node):
            place = inner(node)[0]
            yield from (Access(location, node.get("castKind") != LOAD, node, place) for location in function.locations(place))

    def _accesses_of_a_call(self, function: FunctionPlaces, call: dict) -> Iterator[Access]:
        arguments = inner(call)[1:]
        effects = self._call_effects(function, call)
        members_of = function.unit.name if called_function(call) else None
        for location, is_write in chain(product(effects.reads, [False]), product(effects.writes, [True])):
            if location.behind is not None and location.behind.unit != members_of:
                location = location._replace(behind=None)
            argument = argument_at(location.name if location.behind is None else location.behind.parameter, arguments)
            place = argument if argument is not None and _names_the_place(argument, location, call) else None
            member = "" if location.behind is None else location.behind.spelled
            yield Access(function.seen_in_a_call(location, arguments), is_write, call, place, member)

    def accesses(self, function: FunctionPlaces, root: dict) -> Iterator[Access]:
        pending = [(root, True)]
        while pending:
            node, is_certain = pending.pop()
            parts = inner(node)
            yield from (access._replace(is_certain=is_certain) for access in self._own_accesses(function, node))
            if node[KIND_KEY] == STATEMENT_EXPRESSION:
                yield from (access._replace(place=None) for part in parts for access in self.accesses(function, part))
                continue
            may_stop = node[KIND_KEY] in CONDITIONALS or node.get("opcode") in OPERATORS_WITH_A_FIXED_ORDER
            pending += [(part, is_certain and (at == 0 or not may_stop)) for at, part in enumerate(parts)]

    def _call_effects(self, function: FunctionPlaces, call: dict) -> Effects:
        callee = called_function(call)
        callees = self._callees(function, call)
        if callee in function.names.second_names:
            return self.program.unknown_code
        if callees and callees <= self.known.keys():
            return joined(self.known[key] for key in callees)
        return self._library_effects(callee, inner(call)[1:])

    def _library_effects(self, callee: str | None, arguments: list[dict]) -> Effects:
        if callee is None:
            return self.program.unknown_code
        if callee in self.program.library or callee.startswith(HARNESS_INPUT_PREFIX):
            return self.program.library.get(callee, Effects())
        pointers = [at for at, argument in enumerate(arguments) if POINTER_TYPE_RE.search(type_text(argument))]
        written = WRITTEN_ARGUMENT.get(callee, self.program.releases.get(callee))
        only_reads = callee in self.program.printers or (pointers and callee in READ_ONLY_LIBRARY_FUNCTIONS)
        if written not in pointers and not only_reads:
            return self.program.unknown_code
        behind = {at: Location(PlaceKind.ARGUMENT, str(at)) for at in pointers if not is_a_null_pointer(arguments[at])}
        changed = frozenset({behind[written]} if written in behind else ())
        return Effects(frozenset(behind.values()), changed | (self.program.changed_errno if callee in MAY_CHANGE_ERRNO | self.program.printers else frozenset()))

    def report(self, node: dict, clash: str) -> None:
        self.found[node[PLACE_KEY]] = clash


class _CheckedOrder:
    def __init__(self, units: list[Unit]):
        self.order = _EvaluationOrder(units, CBMC)
        self.stored_by_member: dict[Place, None] = {}
        self.checks: dict[OrderCheck, None] = {}
        for function, node in self.order.clashing.values():
            self._compare_operands(function, node)
        for function in chain.from_iterable(self.order.functions.values()):
            for node in nodes(function.body):
                if node.get("opcode") == ASSIGNMENT:
                    self._compare_members(function, node)

    @property
    def open_places(self) -> OpenPlaces:
        checks = sorted(self.checks, key=lambda check: (check.unit, check.wrap.begin, check.wrap.opening))
        return OpenPlaces(self.order.found, [*self.stored_by_member], tuple(checks))

    def _compare_operands(self, function: FunctionPlaces, node: dict) -> None:
        operands = [list(self.order.accesses(function, operand)) for operand in inner(node)]
        pairs = pairs_to_compare(_pairs_of_operands(operands), list(chain.from_iterable(operands)))
        refused = self._insert(function, node, pairs, OPEN_ORDER)
        if refused or not pairs:
            self.order.report(node, _clash_text(function, _most_telling(function, refused)))

    def _compare_members(self, function: FunctionPlaces, assignment: dict) -> None:
        target, value = inner(assignment)
        literals = _outermost_literals(value)
        accesses = list(self.order.accesses(function, assignment)) if literals else []
        stores = [access for access in accesses if access.node is assignment]
        replaced = [
            (store, access)
            for literal in literals
            for position, member in enumerate(inner(inner(literal)[0]))
            if (is_a_list := any(part[KIND_KEY] == INITIALISER_LIST for part in nodes(member))) or position > 0
            for store, access in product(stores, _inside(member, accesses))
            if overlap(store.location, access.location) and (is_a_list or not function.holds_from(position, store.location, access.location))
        ]
        if self._insert(function, assignment, pairs_to_compare(replaced, accesses), REPLACED_MEMBER):
            self.stored_by_member[assignment[PLACE_KEY]] = None

    def _insert(self, function: FunctionPlaces, node: dict, pairs: list[Pair], failure: str) -> list[Pair]:
        start = start_of_the_value(node, function.enclosing) if pairs else None
        conditions = [None if start is None else apart(pair, function) for pair in pairs]
        if None in conditions:
            return [pair for pair, condition in zip(pairs, conditions) if condition is None]
        for pair, condition in zip(pairs, conditions):
            wrap = asserted_before(start, condition, failure)
            self.checks[OrderCheck(function.unit.name, start[PLACE_KEY], _clash_text(function, pair), failure, wrap)] = None
        return []


def expressions_wp_may_order_differently(units: list[Unit]) -> list[tuple[str, int]]:
    order = _EvaluationOrder(units, WP)
    return list(dict.fromkeys([*order.found, *(node[PLACE_KEY] for _, node in order.clashing.values())]))


def expressions_cbmc_may_order_differently(units: list[Unit]) -> OpenPlaces:
    return _CheckedOrder(units).open_places
