from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, LOAD, UNARY_OPERATOR, called_function
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK,
    BOOL,
    COMPOUND_ASSIGNMENT,
    FIELD_DECL,
    IMPLICIT_CAST,
    INITIALISER_LIST,
    INT,
    INT_BITS,
    MEMBER,
    SELECTIONS,
    TYPEDEF_DECL,
    UNSIGNED_INT,
    IntegerType,
    Wrap,
    children,
    constant_of,
    end_offset,
    holds,
    nodes,
    source_offset,
    spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import FLOAT_TO_INTEGER, FLOATING_TYPES, EvaluatedCode
from leanc.rules.enum_operands import enum_kinds
from leanc.rules.inserted_checks import BEYOND_THE_BIT_FIELD, BEYOND_THE_NARROW_TYPE, CHECKED_VALUE, checked_place, checked_value

__all__ = ["CheckedConversions", "bit_fields_of_numbers", "checked_conversions", "checked_enum_reads", "refuse_unreported_wraps"]

CONDITIONAL = "ConditionalOperator"
STATEMENT_EXPRESSION = "StmtExpr"
LEFT_OUT_VALUE = "ImplicitValueInitExpr"
INTEGRAL_CAST = "IntegralCast"
INITIALISED_MEMBER_OF_A_UNION = "field"
ASSIGN, COMMA = "=", ","
NEWLINE = b"\n"
INCREMENTS = {"++": -1, "--": 0}
BITWISE = frozenset({"&=", "|=", "^="})
TOWARDS_ZERO = frozenset({">>=", "/=", "%="})
WRAPPING = frozenset({"+=", "-=", "*="})
NO_RECORD_ENDS, VECTOR = ("]", "*", ")"), "__vector_size__("
READ_AS_WRITTEN = SELECTIONS | {MEMBER}
CHANGED_IN_PLACE = (
    "CBMC does not report that the result of `{code}` does not fit the bit-field (check conversion of the spec); write `x = x + y` instead "
    "of `x += y`, and `x = x + 1` instead of `x++`"
)
WRAPS_UNREPORTED = (
    "CBMC computes `{code}` in the wider declared type of the bit-field, so it does not report that the unsigned result wraps around in the "
    "build (check unsigned-overflow of the spec); write `x = x + y` instead of `x += y`"
)
UNNAMED_ENUM = (
    "CBMC does not report that the member read by `{code}` holds no value of its enum type (check enum-range of the spec); give the enum a "
    "tag or a typedef name, so that Lean C can check it"
)
UNKNOWN_RECORD = "Lean C cannot tell which members `{code}` sets, one of which may be a bit-field; set the bit-fields in statements of their own"
SELECTED_BIT_FIELD = "Lean C cannot tell which bit-field `{code}` names, so it cannot check a conversion of its value; name the member itself"
UNNAMED_MARK = "(unnamed"
_UNNAMED_RE = re.compile(r"(?:struct|union) .*\((?:unnamed|anonymous) .*?(:\d+:\d+)\)")

KindOf = Callable[[object], IntegerType | None]


def _is_a_converted_number(value: dict) -> bool:
    return value["kind"] == IMPLICIT_CAST and value.get("castKind") == FLOAT_TO_INTEGER


def _updates_with_a_number(node: dict) -> bool:
    return node["kind"] == COMPOUND_ASSIGNMENT and spelled_type(node.get("computeResultType")) in FLOATING_TYPES


@dataclass(frozen=True)
class CheckedConversions:
    into_enums: tuple[Wrap, ...] = ()
    of_bit_fields: tuple[Wrap, ...] = ()
    checks: tuple[Wrap, ...] = ()


@dataclass(frozen=True)
class _BitField:
    kind: IntegerType
    width: int

    @property
    def values(self) -> range:
        return replace(self.kind, bits=self.width).values

    @property
    def fills_its_type(self) -> bool:
        return self.width >= self.kind.bits

    @property
    def condition(self) -> str:
        if self.fills_its_type:
            return "1"
        lowest = f"{CHECKED_VALUE} >= {self.values.start} && " if self.kind.signed else ""
        return f"{lowest}{CHECKED_VALUE} <= {self.values.stop - 1}"


def _last_operand(node: dict) -> dict:
    node = without_parentheses(node)
    while node.get("opcode") == COMMA:
        node = without_parentheses(children(node)[-1])
    return node


def _is_an_input(node: dict) -> bool:
    node = without_parentheses(node)
    return node["kind"] == CALL and (called_function(node) or "").startswith(HARNESS_INPUT_PREFIX)


def _outcomes(node: dict) -> list[dict]:
    node = _last_operand(node)
    if node["kind"] == STATEMENT_EXPRESSION:
        [block] = children(node)
        return _outcomes(children(block)[-1]) if children(block) else [node]
    return [found for arm in children(node)[1:] for found in _outcomes(arm)] if node["kind"] == CONDITIONAL else [node]


def _integers(code: EvaluatedCode) -> KindOf:
    return lambda described: code.integers.get(spelled_type(described))


def _kinds(code: EvaluatedCode) -> KindOf:
    of_an_enum = enum_kinds(code.root, code.text)
    return lambda described: code.integers.get(spelled_type(described)) or of_an_enum(spelled_type(described))


def _bit_fields(root: dict, kind_of: KindOf) -> dict[str, _BitField]:
    found = ((node, kind_of(node.get("type"))) for node in nodes(root) if node["kind"] == FIELD_DECL and node.get(BIT_FIELD_MARK))
    return {node["id"]: _BitField(kind, constant_of(node) or 0) for node, kind in found if kind is not None}


def _members(record: dict) -> tuple[str, ...]:
    return tuple(
        part["id"] for part in children(record) if part["kind"] == FIELD_DECL and (part.get("name") or not part.get(BIT_FIELD_MARK))
    )


def _records(root: dict, text: str) -> dict[str, set[tuple[str, ...]]]:
    code = text.encode("utf-8")
    named: dict[str, set[tuple[str, ...]]] = {}
    members: dict[str, tuple[str, ...]] = {}
    for node in nodes(root):
        if node["kind"] == RECORD_DECL and node.get("completeDefinition"):
            begin = source_offset(node)
            place = f":{code.count(NEWLINE, 0, begin) + 1}:{begin - code.rfind(NEWLINE, 0, begin)}"
            members[node["id"]] = _members(node)
            named.setdefault(f"{node['tagUsed']} {node['name']}" if node.get("name") else place, set()).add(members[node["id"]])
        elif node["kind"] == TYPEDEF_DECL:
            for owned in {(part.get("ownedTagDecl") or {}).get("id") for part in nodes(node)} & members.keys():
                named.setdefault(node["name"], set()).add(members[owned])
    return named


@dataclass
class _Reader:
    code: EvaluatedCode
    kind_of: KindOf
    fields: dict[str, _BitField]
    records: dict[str, set[tuple[str, ...]]]
    into_enums: list[Wrap] = field(default_factory=list)
    of_bit_fields: list[Wrap] = field(default_factory=list)
    checks: list[Wrap] = field(default_factory=list)

    def target_of(self, node: dict) -> _BitField | None:
        node = without_parentheses(node)
        if node["kind"] in SELECTIONS and any(part.get("referencedMemberDecl") in self.fields for part in nodes(node)):
            raise self.code.refusal(SELECTED_BIT_FIELD, node)
        return self.fields.get(node.get("referencedMemberDecl"))

    def held_by(self, node: dict) -> _BitField | None:
        return self.target_of(children(node)[0] if node.get("castKind") == LOAD else node)

    def value_of(self, node: dict) -> _BitField | None:
        found = _outcomes(node)
        if len(found) > 1:
            found = [_last_operand(*children(part)) if part.get("castKind") == INTEGRAL_CAST else part for part in found]
        return next(filter(None, map(self.held_by, found)), None)

    def range_of(self, node: dict) -> range | None:
        value = self.code.value(node)
        if isinstance(value, int):
            return range(value, value + 1)
        [*others, last] = _outcomes(node)
        if others:
            ranges = [self.range_of(part) for part in (*others, last)]
            return None if None in ranges else range(min(part.start for part in ranges), max(part.stop for part in ranges))
        held, kind = self.held_by(last), self.kind_of(last.get("type"))
        if held is not None or kind is None:
            return held.values if held is not None else None
        converted = self.range_of(*children(last)) if last.get("castKind") == INTEGRAL_CAST else None
        return converted if converted is not None and holds(kind.values, converted) else kind.values

    def always_fits(self, node: dict, values: range) -> bool:
        found = self.range_of(node)
        return found is not None and holds(values, found)

    def converted(self, node: dict, operand: dict) -> None:
        target, source, held = self.kind_of(node.get("type")), self.kind_of(operand.get("type")), self.value_of(operand)
        if target is None or source is None or self.always_fits(operand, target.values):
            return
        if target.enum and not holds(target.values, source.values) and not _is_an_input(operand):
            self.into_enums.append(Wrap.cast(operand, target))
        if held is not None:
            read = _last_operand(operand)
            is_a_member = read.get("castKind") == LOAD or read["kind"] == MEMBER
            is_promoted = is_a_member and target.bits == INT_BITS < held.kind.bits and held.width <= INT_BITS
            promoted = INT if holds(INT.values, held.values) else UNSIGNED_INT
            self.of_bit_fields.append(Wrap.cast(operand, promoted if is_promoted else source))

    def stored(self, target: _BitField | None, value: dict, is_checked: bool) -> None:
        if _is_a_converted_number(value):
            return
        converts = value["kind"] == IMPLICIT_CAST and value.get("castKind") == INTEGRAL_CAST
        before = children(value)[0] if converts else value
        if target is not None and target.kind != BOOL and not is_checked and not self.always_fits(before, target.values):
            self.checks.append(checked_value(value, target.kind.name, target.condition, BEYOND_THE_BIT_FIELD))

    def members_set_by(self, node: dict) -> list[tuple[_BitField | None, dict]]:
        name = spelled_type(node.get("type"))
        unnamed = _UNNAMED_RE.fullmatch(name)
        is_no_record = unnamed is None and (name.endswith(NO_RECORD_ENDS) or VECTOR in name)
        if is_no_record or self.kind_of(node.get("type")) is not None or not self.fields:
            return []
        listed = self.records.get(unnamed[1] if unnamed else name, set())
        if INITIALISED_MEMBER_OF_A_UNION in node:
            listed = {(node[INITIALISED_MEMBER_OF_A_UNION]["id"],)}
        values = children(node)
        if len(listed) != 1 and (not listed or any(member in self.fields for members in listed for member in members)):
            raise self.code.refusal(UNKNOWN_RECORD, node)
        return [(self.fields.get(member), value) for member, value in zip(next(iter(listed)), values) if value["kind"] != LEFT_OUT_VALUE]

    def keeps_the_range(self, node: dict, target: _BitField) -> bool:
        if node["kind"] == UNARY_OPERATOR:
            return False
        opcode, operand, computed = node["opcode"], children(node)[1], self.kind_of(node.get("computeResultType"))
        if computed is None or (target.kind.signed and not computed.signed):
            return False
        if opcode in TOWARDS_ZERO:
            amount = self.code.value(operand)
            return amount is not None and amount >= (opcode != ">>=")
        return opcode in BITWISE and (self.always_fits(operand, target.values) or (opcode == "&=" and not target.kind.signed))

    def changed_in_place(self, node: dict, counts: bool) -> None:
        changed = children(node)[0]
        target, kind = self.target_of(changed), self.kind_of(node.get("type"))
        if target is not None:
            if target.kind != BOOL and not _updates_with_a_number(node) and not self.keeps_the_range(node, target):
                raise self.code.refusal(CHANGED_IN_PLACE, node)
        elif node["kind"] == UNARY_OPERATOR and kind not in (None, BOOL) and kind.bits < INT_BITS and (kind.enum or (counts and not kind.signed)):
            limit = kind.values[INCREMENTS[node["opcode"]]]
            self.checks.append(checked_place(changed, kind.name, f"*{CHECKED_VALUE} != {limit}", BEYOND_THE_NARROW_TYPE))


def _reader(code: EvaluatedCode) -> _Reader:
    kind_of = _kinds(code)
    fields = _bit_fields(code.root, kind_of)
    return _Reader(code, kind_of, fields, _records(code.root, code.text) if fields else {})


def checked_conversions(code: EvaluatedCode, *, wraps_are_reported: bool) -> CheckedConversions:
    reader = _reader(code)
    for node in code.executed:
        if node.get("castKind") == INTEGRAL_CAST:
            reader.converted(node, *children(node))
        elif node["kind"] == BINARY_OPERATOR and node["opcode"] == ASSIGN:
            target = reader.target_of(children(node)[0])
            reader.stored(target, children(node)[1], is_checked=target is not None and target.fills_its_type)
        elif node["kind"] == INITIALISER_LIST:
            for target, value in reader.members_set_by(node):
                reader.stored(target, value, is_checked=False)
        elif node["kind"] == COMPOUND_ASSIGNMENT or node.get("opcode") in INCREMENTS:
            reader.changed_in_place(node, counts=not wraps_are_reported)
    return CheckedConversions(tuple(reader.into_enums), tuple(reader.of_bit_fields), tuple(reader.checks))


def _numbers_stored_by(reader: _Reader, node: dict) -> list[tuple[_BitField | None, dict]]:
    if node["kind"] == INITIALISER_LIST:
        return reader.members_set_by(node)
    return [(reader.target_of(children(node)[0]), node if node["kind"] == COMPOUND_ASSIGNMENT else children(node)[1])]


def bit_fields_of_numbers(code: EvaluatedCode) -> dict[int, IntegerType]:
    storing = [
        node
        for node, _ in code.evaluated
        if _updates_with_a_number(node)
        or ((node["kind"] == INITIALISER_LIST or node.get("opcode") == ASSIGN) and any(map(_is_a_converted_number, children(node))))
    ]
    kind_of = _integers(code)
    fields = _bit_fields(code.root, kind_of) if storing else {}
    if not fields:
        return {}
    reader = _Reader(code, kind_of, fields, _records(code.root, code.text))
    stored = (pair for node in storing for pair in _numbers_stored_by(reader, node))
    return {id(value): replace(target.kind, bits=target.width) for target, value in stored if target is not None}


def refuse_unreported_wraps(code: EvaluatedCode) -> None:
    changed = [node for node in code.executed if node.get("opcode") in WRAPPING]
    if not any("referencedMemberDecl" in part for node in changed for part in nodes(children(node)[0])):
        return
    reader = _reader(code)
    for node in changed:
        target, computed = reader.target_of(children(node)[0]), reader.kind_of(node.get("computeResultType"))
        if target is not None and computed is not None and not computed.signed and computed.bits < target.kind.bits:
            raise code.refusal(WRAPS_UNREPORTED, node)


def checked_enum_reads(code: EvaluatedCode) -> tuple[Wrap, ...]:
    kind_of = _kinds(code)
    held: list[Wrap] = []
    for node in (node for node in code.executed if node.get("castKind") == LOAD):
        kind, name = kind_of(node.get("type")), spelled_type(node.get("type"))
        if kind is not None and kind.enum and without_parentheses(*children(node))["kind"] in READ_AS_WRITTEN:
            if UNNAMED_MARK in name:
                raise code.refusal(UNNAMED_ENUM, node)
            held.append(Wrap(source_offset(node), end_offset(node), f"({{ {name} {CHECKED_VALUE} = (", f"); {CHECKED_VALUE}; }})"))
    return tuple(held)
