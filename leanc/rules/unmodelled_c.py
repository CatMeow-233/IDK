from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY, PLACE_KEY, TYPEDEF_DECL
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR,
    CALL,
    COMPOUND_ASSIGNMENT,
    LOAD,
    MEMBER,
    STEPS,
    FunctionKey,
    Unit,
    called_function,
    inner,
    is_automatic,
    is_scalar,
    nodes,
    parts_of_the_object,
    taken_addresses,
    type_text,
    variables,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST
from leanc.rules.member_pointers import pointers_out_of_a_member

__all__ = ["BIT_FIELD", "HIDDEN_TYPE", "MEMBER_POINTER", "UNFIXED_ORDER", "VOLATILE_DROPPED", "UnmodelledCode", "unmodelled_code"]

ATOMIC_BUILT_IN = "AtomicExpr"
INLINE_ASSEMBLY = "AsmStmt"
EXPRESSION_KINDS = ("Expr", "Operator")
EXPRESSIONS_WITH_A_FIXED_ORDER = frozenset({"ConditionalOperator", "BinaryConditionalOperator"})
OPERATORS_WITH_A_FIXED_ORDER = frozenset({",", "&&", "||"})
POINTER_CONVERSIONS = frozenset({"NoOp", "BitCast", "PointerToIntegral"})
LIBRARY_FUNCTIONS_WITHOUT_EFFECT = frozenset(
    {"abs", "labs", "llabs", "__assert_fail", "__errno_location", "__ctype_b_loc"}
)
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {"strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr"}
)
POINTERS = "*"
QUALIFIERS = frozenset({"const", "volatile"})
SAME_MEMORY = {"signed char": "char", "long long": "long", "unsigned long long": "unsigned long"}
UNNAMED_RECORD_WORDS = frozenset({"unnamed", "anonymous"})
MAYBE_VOLATILE_RE = re.compile(r"\b(?:volatile|typeof)\b")
QUALIFIED_NAME_RE = re.compile(r"((?:\b(?:const|volatile|restrict) )*)((?:\b(?:struct|union|enum) )?\b[A-Za-z_]\w*)")
BIT_FIELD = (
    "WP gives a bit-field the whole range of its declared type, so it does not see that a value that does not fit is cut "
    "off; use a plain member and mask the value"
)
HIDDEN_TYPE = (
    "this member belongs to a type that is defined inside an expression; clang's syntax tree does not show such a type, so "
    "Lean C cannot tell whether the member is a bit-field, which WP misreads; define the type on its own first"
)
UNFIXED_ORDER = (
    "C does not fix the order in which two parts of this expression are evaluated, and one part may change what the other "
    "reads or changes: Frama-C proves one order and the compiler may use another; compute the parts in separate "
    "statements (a pointer may reach every variable and member of the type it points to; a call counts as changing all "
    "memory unless its function changes only its own local variables, and none of them through a pointer or another "
    "function)"
)
VOLATILE_DROPPED = (
    "this pointer conversion drops 'volatile': WP then takes two reads of the object to give the same value; keep the "
    "qualifier"
)
MEMBER_POINTER = (
    "this pointer into a struct may leave its member: it is stored, returned, indexed or moved, here or in a function it "
    "is passed to, or it points to an element whose index is not written as a plain number below every bound of the array; "
    "WP checks it only against the whole struct and keeps the memory of each scalar type apart, so it does not see an "
    "access that runs from one member into another; index the member itself, or pass a pointer to the struct"
)


class UnmodelledCode(NamedTuple):
    file: str
    offset: int
    problem: str


class _Location(NamedTuple):
    name: str = ""
    private: bool = False
    memory: str = ""


class _Effects(NamedTuple):
    reads: frozenset[_Location] = frozenset()
    writes: frozenset[_Location] = frozenset()


ANYWHERE = _Location()
READS_MEMORY = _Effects(reads=frozenset({ANYWHERE}))
CHANGES_MEMORY = _Effects(READS_MEMORY.reads, READS_MEMORY.reads)


def _joined(parts: Iterable[_Effects]) -> _Effects:
    effects = list(parts)
    return _Effects(
        frozenset(chain.from_iterable(part.reads for part in effects)),
        frozenset(chain.from_iterable(part.writes for part in effects)),
    )


def _memory_of_scalar(lvalue: dict) -> str:
    spelled = type_text(lvalue)
    if "*" in spelled:
        return POINTERS
    name = " ".join(word for word in spelled.split() if word not in QUALIFIERS)
    return "" if name.startswith("enum") else SAME_MEMORY.get(name, name)


def _overlap(one: _Location, other: _Location) -> bool:
    if one.name and other.name:
        return one.name == other.name
    return not one.private and not other.private and (one.memory == other.memory or "" in (one.memory, other.memory))


def _clash(one: _Effects, other: _Effects) -> bool:
    pairs = chain(product(one.writes, other.reads | other.writes), product(other.writes, one.reads))
    return any(_overlap(*pair) for pair in pairs)


def _any_clash(operands: list[_Effects]) -> bool:
    evaluated = _Effects()
    for operand in operands:
        if _clash(evaluated, operand):
            return True
        evaluated = _joined([evaluated, operand])
    return False


def _private_variables(function: dict) -> set[str]:
    in_function = list(nodes(function))
    assembly = [node for node in in_function if node[KIND_KEY].endswith(INLINE_ASSEMBLY)]
    escaping = chain(taken_addresses(function), assembly)
    shared = {variable["id"] for node in escaping for operand in inner(node) for variable in variables(operand)}
    return {node["id"] for node in in_function if is_automatic(node)} - shared


def _has_no_fixed_order(kind: str, opcode: str | None) -> bool:
    if kind == BINARY_OPERATOR:
        return opcode not in OPERATORS_WITH_A_FIXED_ORDER
    return kind.endswith(EXPRESSION_KINDS) and kind not in EXPRESSIONS_WITH_A_FIXED_ORDER


class _EvaluationOrder:
    def __init__(self, units: list[Unit]):
        self.units = units
        self.private = {id(function): _private_variables(function) for unit in units for function in unit.functions.values()}
        self.changes_nothing: set[FunctionKey] = {(None, name) for name in READ_ONLY_LIBRARY_FUNCTIONS} | {
            unit.key(function) for unit in units for function in unit.functions
        }
        self.found: dict[UnmodelledCode, None] = {}

    def findings(self) -> list[UnmodelledCode]:
        while changing := self._functions_that_change_memory():
            self.changes_nothing -= changing
        return list(self.found)

    def _functions_that_change_memory(self) -> set[FunctionKey]:
        return {
            unit.key(name)
            for unit in self.units
            for name, function in unit.functions.items()
            if not all(location.private for location in self._effects(unit, function).writes)
        } & self.changes_nothing

    def _effects(self, unit: Unit, function: dict) -> _Effects:
        known: dict[int, _Effects] = {}
        for node in reversed(list(nodes(function))):
            operands = [known[id(child)] for child in inner(node)]
            known[id(node)] = self._node_effects(unit, self.private[id(function)], node, operands)
        return known[id(function)]

    def _node_effects(self, unit: Unit, private: set[str], node: dict, operands: list[_Effects]) -> _Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        if _has_no_fixed_order(kind, opcode) and _any_clash(operands):
            self._report(node)
        effects = _joined(operands)
        if kind == CALL:
            return _joined([effects, self._call_effects(unit, node)])
        if kind == ATOMIC_BUILT_IN or kind.endswith(INLINE_ASSEMBLY):
            return _joined([effects, CHANGES_MEMORY])
        if node.get("castKind") == LOAD:
            return _joined([effects, _Effects(reads=self._locations(private, inner(node)[0]))])
        if opcode in STEPS or opcode == "=" or kind == COMPOUND_ASSIGNMENT:
            target = self._locations(private, inner(node)[0])
            if any(location.name for location in target & effects.writes):
                self._report(node)
            return _joined([effects, _Effects(writes=target)])
        return effects

    def _call_effects(self, unit: Unit, call: dict) -> _Effects:
        callee = called_function(call)
        if callee in LIBRARY_FUNCTIONS_WITHOUT_EFFECT:
            return _Effects()
        return READS_MEMORY if unit.key(callee) in self.changes_nothing else CHANGES_MEMORY

    @staticmethod
    def _locations(private: set[str], lvalue: dict) -> frozenset[_Location]:
        based_on = variables(lvalue)
        locations = {_Location(variable["id"], private=True) for variable in based_on if variable["id"] in private}
        if locations and len(locations) == len(based_on):
            return frozenset(locations)
        if not is_scalar(lvalue):
            return frozenset({*locations, ANYWHERE})
        memory = _memory_of_scalar(lvalue)
        members = [part["referencedMemberDecl"] for part in parts_of_the_object(lvalue) if part[KIND_KEY] == MEMBER]
        names = members[:1] or [variable[NAME_KEY] for variable in based_on]
        return frozenset({*locations, *(_Location(name, memory=memory) for name in names or [""])})

    def _report(self, node: dict) -> None:
        self.found[UnmodelledCode(*node[PLACE_KEY], UNFIXED_ORDER)] = None


def _type_spellings(node: dict) -> str:
    spelled = node.get("type", {})
    return f"{spelled.get('qualType', '')} {spelled.get('desugaredQualType', '')}"


def _record_words(record: dict, declarations: list[dict]) -> frozenset[str]:
    if record.get(NAME_KEY):
        return frozenset({record[NAME_KEY]})
    aliases = {
        declaration[NAME_KEY]
        for declaration in declarations
        if declaration[KIND_KEY] == TYPEDEF_DECL
        and any(node.get("ownedTagDecl", {}).get("id") == record["id"] for node in nodes(declaration))
    }
    return UNNAMED_RECORD_WORDS | aliases


def _used_bit_fields(unit: Unit) -> Iterator[UnmodelledCode]:
    in_unit = list(unit.nodes())
    initialized = [re.findall(r"\w+", _type_spellings(node)) for node in in_unit if node[KIND_KEY] == INITIALISER_LIST]
    initialized_words = frozenset(chain.from_iterable(initialized))
    for record in in_unit:
        for member in inner(record):
            if member.get(BIT_FIELD_MARK) and NAME_KEY in member and (
                member.get("isReferenced") or _record_words(record, unit.declarations) & initialized_words
            ):
                yield UnmodelledCode(*member[PLACE_KEY], f"bit-field '{member[NAME_KEY]}': {BIT_FIELD}")


def _members_of_hidden_types(unit: Unit) -> Iterator[UnmodelledCode]:
    in_unit = list(unit.nodes())
    shown = {node["id"] for node in in_unit if node[KIND_KEY] == FIELD_DECL}
    for node in in_unit:
        if node[KIND_KEY] == MEMBER and node["referencedMemberDecl"] not in shown:
            yield UnmodelledCode(*node[PLACE_KEY], HIDDEN_TYPE)


class _VolatileTypes:
    def __init__(self, unit: Unit):
        self.meanings: dict[str, set[str]] = {}
        for node in unit.nodes():
            if node[KIND_KEY] == TYPEDEF_DECL:
                self.meanings.setdefault(node[NAME_KEY], set()).add(node["type"]["qualType"])

    def _written_out(self, spelled: str) -> str:
        def meaning(match: re.Match[str]) -> str:
            qualifiers, name = match.groups()
            meanings = self.meanings.get(name, {name})
            if len(meanings) > 1:
                return "volatile "
            (text,) = meanings
            return f"{text if text == name else self._written_out(text)} {qualifiers}"

        return QUALIFIED_NAME_RE.sub(meaning, spelled)

    def levels(self, node: dict) -> list[bool]:
        pointed_to = self._written_out(node["type"]["qualType"]).split("*")[:-1]
        return [MAYBE_VOLATILE_RE.search(level) is not None for level in pointed_to]


def _dropped_volatile(unit: Unit) -> Iterator[UnmodelledCode]:
    types = _VolatileTypes(unit)
    for node in unit.nodes():
        if node.get("castKind") in POINTER_CONVERSIONS:
            before = types.levels(inner(node)[0])
            if any(before) and types.levels(node) != before:
                yield UnmodelledCode(*node[PLACE_KEY], VOLATILE_DROPPED)


def unmodelled_code(declarations: Mapping[str, list[dict]]) -> list[UnmodelledCode]:
    units = [Unit(name, declared) for name, declared in declarations.items()]
    by_unit = chain.from_iterable(
        chain(_used_bit_fields(unit), _members_of_hidden_types(unit), _dropped_volatile(unit)) for unit in units
    )
    members = (UnmodelledCode(*node[PLACE_KEY], MEMBER_POINTER) for node in pointers_out_of_a_member(units))
    return sorted({*by_unit, *_EvaluationOrder(units).findings(), *members})
