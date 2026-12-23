from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from itertools import chain, product
from typing import NamedTuple

from leanc.lang.clang_ast import (
    FUNCTION_DECL,
    INNER_KEY,
    KIND_KEY,
    NAME_KEY,
    PLACE_KEY,
    RECORD_DECL,
    STATIC_STORAGE,
    STORAGE_CLASS_KEY,
    VAR_DECL,
)

__all__ = ["BIT_FIELD", "UNFIXED_ORDER", "VOLATILE_DROPPED", "UnmodelledCode", "unmodelled_code"]

PARAMETER_DECL = "ParmVarDecl"
FUNCTION_BODY = "CompoundStmt"
CALL = "CallExpr"
SUBSCRIPT = "ArraySubscriptExpr"
INITIALIZER_LIST = "InitListExpr"
BINARY_OPERATOR = "BinaryOperator"
COMPOUND_ASSIGNMENT = "CompoundAssignOperator"
UNARY_OPERATOR = "UnaryOperator"
MEMBER = "MemberExpr"
REFERENCE = "DeclRefExpr"
PARENTHESES = "ParenExpr"
UNEVALUATED = "UnaryExprOrTypeTraitExpr"
CHANGING_BUILT_INS = frozenset({"VAArgExpr", "AtomicExpr"})
CASTS = frozenset({"CStyleCastExpr", "ImplicitCastExpr"})
POINTER_CONVERSIONS = frozenset({"NoOp", "BitCast"})
LOAD = "LValueToRValue"
ARRAY_DECAY = "ArrayToPointerDecay"
OPERATORS_WITH_A_FIXED_ORDER = frozenset({",", "&&", "||"})
STEPS = frozenset({"++", "--"})
AUTOMATIC_STORAGE = frozenset({None, "auto", "register"})
LIBRARY_FUNCTIONS_WITHOUT_EFFECT = frozenset({"abs", "labs", "llabs", "__assert_fail", "__errno_location"})
READ_ONLY_LIBRARY_FUNCTIONS = frozenset(
    {"strlen", "strnlen", "strcmp", "strncmp", "memcmp", "memchr", "strchr", "strrchr", "strstr"}
)
UNNAMED_RECORD_WORDS = frozenset({"unnamed", "anonymous"})
VOLATILE_RE = re.compile(r"\bvolatile\b")
SCALAR_TYPE_RE = re.compile(
    r"\*[^*]*$|^(?:(?:const|volatile|signed|unsigned|char|short|int|long|float|double|_Bool|__int128|enum \w+)(?: |$))+$"
)
BIT_FIELD = (
    "WP gives a bit-field the whole range of its declared type, so it does not see that a value that does not fit is cut "
    "off; use a plain member and mask the value"
)
UNFIXED_ORDER = (
    "C does not fix the order in which two parts of this expression are evaluated, and one part changes what the other "
    "reads or changes: Frama-C proves one order and the compiler may use another; compute the parts in separate "
    "statements (a call counts as changing all memory unless its function only changes its own local variables)"
)
VOLATILE_DROPPED = (
    "this pointer conversion drops 'volatile': WP then takes two reads of the object to give the same value; keep the "
    "qualifier"
)


class UnmodelledCode(NamedTuple):
    file: str
    offset: int
    problem: str


class _Location(NamedTuple):
    name: str
    private: bool = False


class _Effects(NamedTuple):
    reads: frozenset[_Location] = frozenset()
    writes: frozenset[_Location] = frozenset()


class _FunctionKey(NamedTuple):
    unit: str | None
    name: str


MEMORY = _Location("")
READS_MEMORY = _Effects(reads=frozenset({MEMORY}))
CHANGES_MEMORY = _Effects(READS_MEMORY.reads, READS_MEMORY.reads)


def _inner(node: dict) -> list[dict]:
    if node[KIND_KEY] == UNEVALUATED:
        return []
    return [child for child in node.get(INNER_KEY, []) if KIND_KEY in child]


def _nodes(root: dict) -> Iterator[dict]:
    stack = [root]
    while stack:
        node = stack.pop()
        yield node
        stack.extend(reversed(_inner(node)))


def _unwrapped(node: dict) -> dict:
    while node[KIND_KEY] == PARENTHESES:
        node = _inner(node)[0]
    return node


def _type_spellings(node: dict) -> str:
    spelled = node.get("type", {})
    return f"{spelled.get('qualType', '')} {spelled.get('desugaredQualType', '')}"


def _is_scalar(node: dict) -> bool:
    spelled = node.get("type", {})
    return SCALAR_TYPE_RE.search(spelled.get("desugaredQualType") or spelled.get("qualType", "")) is not None


def _joined(parts: Iterable[_Effects]) -> _Effects:
    effects = list(parts)
    return _Effects(
        frozenset(chain.from_iterable(part.reads for part in effects)),
        frozenset(chain.from_iterable(part.writes for part in effects)),
    )


def _overlap(one: _Location, other: _Location) -> bool:
    return one == other or (MEMORY in (one, other) and not one.private and not other.private)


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


def _array_of(subscript: dict) -> dict | None:
    decayed = (_unwrapped(operand) for operand in _inner(subscript))
    return next((_unwrapped(_inner(operand)[0]) for operand in decayed if operand.get("castKind") == ARRAY_DECAY), None)


def _variable(lvalue: dict) -> dict | None:
    node: dict | None = _unwrapped(lvalue)
    while node is not None and node[KIND_KEY] != REFERENCE:
        if node[KIND_KEY] == MEMBER and not node.get("isArrow"):
            node = _unwrapped(_inner(node)[0])
        else:
            node = _array_of(node) if node[KIND_KEY] == SUBSCRIPT else None
    target = node["referencedDecl"] if node is not None else {}
    return target if target.get(KIND_KEY) in (VAR_DECL, PARAMETER_DECL) else None


def _private_variables(function: dict) -> set[str]:
    declared: set[str] = set()
    shared: set[str] = set()
    subscripted: set[int] = set()
    for node in _nodes(function):
        kind = node[KIND_KEY]
        if kind == PARAMETER_DECL or (kind == VAR_DECL and node.get(STORAGE_CLASS_KEY) in AUTOMATIC_STORAGE):
            declared.add(node["id"])
        elif kind == SUBSCRIPT:
            subscripted |= {id(_unwrapped(operand)) for operand in _inner(node)}
        elif (kind == UNARY_OPERATOR and node["opcode"] == "&") or (
            node.get("castKind") == ARRAY_DECAY and id(node) not in subscripted
        ):
            variable = _variable(_inner(node)[0])
            shared |= {variable["id"]} if variable else set()
    return declared - shared


class _Unit:
    def __init__(self, name: str, declarations: list[dict]):
        self.name = name
        self.declarations = declarations
        self.functions = {
            node[NAME_KEY]: node
            for node in declarations
            if node[KIND_KEY] == FUNCTION_DECL and any(child[KIND_KEY] == FUNCTION_BODY for child in _inner(node))
        }
        self.private = {name: _private_variables(node) for name, node in self.functions.items()}

    def nodes(self) -> list[dict]:
        return list(chain.from_iterable(_nodes(declaration) for declaration in self.declarations))

    def key(self, function: str) -> _FunctionKey:
        static = self.functions.get(function, {}).get(STORAGE_CLASS_KEY) == STATIC_STORAGE
        return _FunctionKey(self.name if static else None, function)


class _EvaluationOrder:
    def __init__(self, units: list[_Unit]):
        self.units = units
        self.changes_nothing = {_FunctionKey(None, name) for name in READ_ONLY_LIBRARY_FUNCTIONS} | {
            unit.key(function) for unit in units for function in unit.functions
        }
        self.found: dict[UnmodelledCode, None] = {}

    def findings(self) -> list[UnmodelledCode]:
        while changing := self._functions_that_change_memory():
            self.changes_nothing -= changing
        return list(self.found)

    def _functions_that_change_memory(self) -> set[_FunctionKey]:
        return {
            unit.key(name)
            for unit in self.units
            for name, function in unit.functions.items()
            if not all(location.private for location in self._effects(unit, name, function).writes)
        } & self.changes_nothing

    def _effects(self, unit: _Unit, name: str, function: dict) -> _Effects:
        known: dict[int, _Effects] = {}
        for node in reversed(list(_nodes(function))):
            operands = [known[id(child)] for child in _inner(node)]
            known[id(node)] = self._node_effects(unit, unit.private[name], node, operands)
        return known[id(function)]

    def _node_effects(self, unit: _Unit, private: set[str], node: dict, operands: list[_Effects]) -> _Effects:
        kind, opcode = node[KIND_KEY], node.get("opcode")
        if self._has_no_fixed_order(kind, opcode) and _any_clash(operands):
            self._report(node)
        effects = _joined(operands)
        if kind == CALL:
            return _joined([effects, self._call_effects(unit, node)])
        if kind in CHANGING_BUILT_INS:
            return CHANGES_MEMORY
        if node.get("castKind") == LOAD:
            return _joined([effects, _Effects(reads=frozenset({self._location(private, _inner(node)[0])}))])
        if opcode in STEPS or opcode == "=" or kind == COMPOUND_ASSIGNMENT:
            target = frozenset({self._location(private, _inner(node)[0])})
            if target & effects.writes - {MEMORY}:
                self._report(node)
            return _joined([effects, _Effects(frozenset() if opcode == "=" else target, target)])
        return effects

    @staticmethod
    def _has_no_fixed_order(kind: str, opcode: str | None) -> bool:
        if kind == BINARY_OPERATOR:
            return opcode not in OPERATORS_WITH_A_FIXED_ORDER
        return kind in (CALL, SUBSCRIPT, INITIALIZER_LIST, COMPOUND_ASSIGNMENT)

    def _call_effects(self, unit: _Unit, call: dict) -> _Effects:
        callee = _unwrapped(_inner(call)[0])
        while callee[KIND_KEY] in CASTS:
            callee = _unwrapped(_inner(callee)[0])
        target = callee.get("referencedDecl", {})
        if target.get(KIND_KEY) != FUNCTION_DECL:
            return CHANGES_MEMORY
        if target[NAME_KEY] in LIBRARY_FUNCTIONS_WITHOUT_EFFECT:
            return _Effects()
        return READS_MEMORY if unit.key(target[NAME_KEY]) in self.changes_nothing else CHANGES_MEMORY

    @staticmethod
    def _location(private: set[str], lvalue: dict) -> _Location:
        variable = _variable(lvalue)
        if variable is not None and variable["id"] in private:
            return _Location(variable["id"], private=True)
        node = _unwrapped(lvalue)
        if not _is_scalar(node):
            return MEMORY
        named = _array_of(node) if node[KIND_KEY] == SUBSCRIPT else node
        if named is not None and named[KIND_KEY] == MEMBER:
            return _Location(named["referencedMemberDecl"])
        return MEMORY if named is None or variable is None else _Location(variable[NAME_KEY])

    def _report(self, node: dict) -> None:
        self.found[UnmodelledCode(*node[PLACE_KEY], UNFIXED_ORDER)] = None


def _record_words(record: dict, declarations: list[dict]) -> frozenset[str]:
    if record.get(NAME_KEY):
        return frozenset({record[NAME_KEY]})
    aliases = {
        declaration[NAME_KEY]
        for declaration in declarations
        if declaration[KIND_KEY] == "TypedefDecl"
        and any(node.get("ownedTagDecl", {}).get("id") == record["id"] for node in _nodes(declaration))
    }
    return UNNAMED_RECORD_WORDS | aliases


def _used_bit_fields(unit: _Unit) -> Iterator[UnmodelledCode]:
    nodes = unit.nodes()
    initialized = [re.findall(r"\w+", _type_spellings(node)) for node in nodes if node[KIND_KEY] == INITIALIZER_LIST]
    initialized_words = frozenset(chain.from_iterable(initialized))
    for record in nodes:
        for member in _inner(record) if record[KIND_KEY] == RECORD_DECL else []:
            if member.get("isBitfield") and NAME_KEY in member and (
                member.get("isReferenced") or _record_words(record, unit.declarations) & initialized_words
            ):
                yield UnmodelledCode(*member[PLACE_KEY], f"bit-field '{member[NAME_KEY]}': {BIT_FIELD}")


def _dropped_volatile(unit: _Unit) -> Iterator[UnmodelledCode]:
    for node in unit.nodes():
        spelled = _type_spellings(node)
        if node.get("castKind") in POINTER_CONVERSIONS and "*" in spelled and not VOLATILE_RE.search(spelled):
            operand = _type_spellings(_inner(node)[0])
            if "*" in operand and VOLATILE_RE.search(operand):
                yield UnmodelledCode(*node[PLACE_KEY], VOLATILE_DROPPED)


def unmodelled_code(declarations: Mapping[str, list[dict]]) -> list[UnmodelledCode]:
    units = [_Unit(name, nodes) for name, nodes in declarations.items()]
    by_unit = chain.from_iterable(chain(_used_bit_fields(unit), _dropped_volatile(unit)) for unit in units)
    return sorted({*by_unit, *_EvaluationOrder(units).findings()})
