from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field

from leanc.rules.c_text import blanked, has_uncertain_literal_ends, without_certain_literals
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK,
    BOOL,
    COMPOUND_ASSIGNMENT,
    ENUM_DECL,
    ENUM_WORD,
    FIELD_DECL,
    INITIALISER_LIST,
    INT,
    INTEGERS,
    INT_BITS,
    MEMBER,
    PARENTHESES,
    TYPEDEF_DECL,
    UNSIGNED_INT,
    IntegerType,
    RefusedCode,
    Wrap,
    children,
    constant_of,
    hidden_definitions,
    nodes,
    shortened,
    shown_code,
    source_offset,
    spelled_type,
)
from leanc.rules.constant_values import FLOATING_TYPES

__all__ = ["bit_field_casts"]

IMPLICIT_CAST = "ImplicitCastExpr"
INTEGRAL_CAST = "IntegralCast"
INTEGER_TO_FLOAT = "IntegralToFloating"
TO_BOOLEAN = "ToBoolean"
STATEMENT_EXPRESSION = "StmtExpr"
INTEGER_LITERAL = "IntegerLiteral"
PLAIN_OBJECTS = frozenset({"ArraySubscriptExpr", "CompoundLiteralExpr", "DeclRefExpr"})
DEREFERENCE = "*"
GROUP, INDEX = "#", "@"
BITWISE = frozenset({"&=", "|=", "^="})
ADDITIONS = frozenset({"+=", "-="})
DIVISIONS = frozenset({"/=", "%="})
LEFT_SHIFT, RIGHT_SHIFT = "<<=", ">>="
SHIFTS = frozenset({LEFT_SHIFT, RIGHT_SHIFT})
TRUTH_OPERATORS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
KEEPS_ZERO_OR_ONE = DIVISIONS | {"&=", RIGHT_SHIFT}
KEEPS_ZERO_OR_ONE_WITH_A_TRUTH_VALUE = KEEPS_ZERO_OR_ONE | {"|=", "^=", "*=", "-="}
COMPUTED_OTHERWISE = (
    "CBMC computes `{code}` with the declared type of the bit-field, clang with the type it promotes the bit-field to, so the stored "
    "value or the overflow check can differ; write `x = x + y` instead of `x += y`"
)
TRUNCATED = (
    "CBMC keeps only the lowest bit of the value that `{code}` stores in the _Bool bit-field, C its truth; write `x = x | y` instead of "
    "`x |= y`"
)
NOT_SHOWN = (
    "CBMC keeps the width of a bit-field in the type of an expression, and clang's syntax tree does not show every use of the "
    "bit-field name {name} here (a typeof, an array size or offsetof); do not name the member there"
)
DEFINED_IN_AN_EXPRESSION = (
    "CBMC gives the values of bit-fields other types than clang, and clang's syntax tree does not show the bit-fields of `{code}`, which is "
    "defined inside an expression or a parameter list; define the type on its own first"
)
_STATEMENT_RE = re.compile(r"[^;{}]+")
_NAME = r"[A-Za-z_$\\\x80-\xff][\w$\\\x80-\xff]*"
_MEMBER_USE_RE = re.compile(rf"(?:->|\.)\s*({_NAME})")
_SUBSCRIPT = r"\[[^\[\]]*\]"
_SUBSCRIPT_RE = re.compile(_SUBSCRIPT)
_TYPEOF_RE = re.compile(r"(?<![\w$])(?:typeof|__typeof|__typeof__)\s*(?=\()")
_PARENTHESIS_RE = re.compile(r"[()]")
_OPENING_RE = re.compile(r"\(\s*")
_QUOTE_RE = re.compile(r"[\"']")
_INNERMOST_GROUP_RE = re.compile(r"\([^()\[\]]*\)|\[[^()\[\]]*\]")
_MEMBER_PATH_RE = re.compile(rf"\s*+(?:{GROUP}|{_NAME})\s*+(?:(?:{INDEX}|(?:->|\.)\s*+{_NAME})\s*+)*+")
_DESIGNATORS_RE = re.compile(rf"[{{,]\s*(?:{_SUBSCRIPT}\s*|\.\s*{_NAME}\s*)+=(?!=)")


def _may_hold_a_bit_field(definition: str) -> bool:
    statements = _STATEMENT_RE.findall(definition)
    return has_uncertain_literal_ends(definition) or any(statement.count(":") > statement.count("?") for statement in statements)


@dataclass(frozen=True)
class _BitField:
    name: str
    width: int
    declared: IntegerType | None

    @property
    def loses_its_promotion(self) -> bool:
        if self.declared is None or self.declared.bits < INT_BITS or self.width > INT_BITS:
            return False
        return self.declared != (INT if self.width < INT_BITS or self.declared.signed else UNSIGNED_INT)

    def is_computed_alike(self, opcode: str, computed: IntegerType | None, bits: int | None) -> bool:
        if computed is None:
            return False
        if not self.loses_its_promotion or opcode in BITWISE:
            return True
        product_fits = bits is not None and self.width + bits < INT_BITS
        if opcode == LEFT_SHIFT:
            return product_fits
        if opcode == RIGHT_SHIFT:
            return self.declared.bits == INT_BITS or (bits is not None and bits < INT_BITS)
        if computed.bits > self.declared.bits or (computed.bits == self.declared.bits and (self.declared.signed or not computed.signed)):
            return True
        if opcode in DIVISIONS:
            return bits is not None and (computed.signed or not self.declared.signed)
        sum_fits = bits is not None and opcode in ADDITIONS and max(self.width, bits) < INT_BITS - 1
        return product_fits or sum_fits or not computed.signed


def _spellings(name: str) -> set[str]:
    as_gcc_prints_it = "".join(char if char.isascii() else f"\\U{ord(char):08x}" for char in name)
    return {name.encode("utf-8").decode("latin-1"), as_gcc_prints_it}


def _member_uses(code: str) -> dict[int, str]:
    return {use.start(1): use[1] for use in _MEMBER_USE_RE.finditer(code)}


def _designated_members(code: str) -> set[int]:
    return {
        designators.start() + offset
        for designators in _DESIGNATORS_RE.finditer(code)
        for offset in _member_uses(_SUBSCRIPT_RE.sub(blanked, designators.group()))
    }


def _group_end(code: str, begin: int) -> int:
    depth = 0
    for found in _PARENTHESIS_RE.finditer(code, begin):
        depth += 1 if found.group() == "(" else -1
        if depth == 0:
            return found.end()
    return begin


def _grouped(found: re.Match[str]) -> str:
    return (GROUP if found.group().startswith("(") else INDEX) + " " * (len(found.group()) - 1)


def _members_of_no_bit_field(code: str) -> set[int]:
    known: set[int] = set()
    for word in _TYPEOF_RE.finditer(code):
        begin, end = word.end(), _group_end(code, word.end())
        while (opened := _OPENING_RE.match(code, begin)) is not None and _group_end(code, begin) == end:
            begin = opened.end()
            end = begin + len(code[begin : end - 1].rstrip())
        operand = code[begin:end]
        while (grouped := _INNERMOST_GROUP_RE.sub(_grouped, operand)) != operand:
            operand = grouped
        if _MEMBER_PATH_RE.fullmatch(operand) and _QUOTE_RE.search(code, begin, end) is None:
            known |= {begin + offset for offset in _member_uses(operand)}
    return known


def _is_truth_value(node: dict) -> bool:
    while node["kind"] in (IMPLICIT_CAST, PARENTHESES) and spelled_type(node.get("type")) != BOOL.name:
        [node] = children(node)
    is_literal = node["kind"] == INTEGER_LITERAL and node.get("value") in ("0", "1")
    return is_literal or spelled_type(node.get("type")) == BOOL.name or node.get("opcode") in TRUTH_OPERATORS


def _names_an_unnamed_enum(node: dict) -> bool:
    return node.get("kind") == TYPEDEF_DECL and any((part.get("ownedTagDecl") or {}).get("kind") == ENUM_DECL for part in nodes(node))


def _declared_bit_fields(root: dict) -> dict[str, _BitField]:
    enum_names = {node["name"] for node in nodes(root) if _names_an_unnamed_enum(node)}
    declared: dict[str, _BitField] = {}
    for node in nodes(root):
        if node.get("kind") == FIELD_DECL and node.get(BIT_FIELD_MARK) and node.get("name"):
            spelled = spelled_type(node.get("type"))
            kind = INTEGERS.get(spelled)
            if kind is None and spelled not in enum_names and not spelled.startswith(ENUM_WORD):
                raise RefusedCode(f"the bit-field {node['name']} has the type {spelled}, whose promotion by CBMC is not known")
            declared[node["id"]] = _BitField(node["name"], constant_of(node) or 0, kind)
    return declared


@dataclass
class _Reader:
    text: str
    fields: dict[str, _BitField]
    wraps: dict[Wrap, None] = field(default_factory=dict)
    shown: set[int] = field(default_factory=set)

    def cast(self, node: dict, kind: IntegerType) -> None:
        self.wraps.setdefault(Wrap.cast(node, kind))

    def holds_a_promoted_field(self, node: dict) -> bool:
        members = (self.fields.get(part.get("referencedMemberDecl")) for part in nodes(node))
        return any(member is not None and member.loses_its_promotion for member in members)

    def read(self, root: dict) -> None:
        for node in nodes(root):
            kind = node["kind"]
            if node.get("castKind") == INTEGER_TO_FLOAT:
                self.converted_to_floating(*children(node))
            if kind == MEMBER:
                self.shown.add(source_offset(node, "end"))
            elif kind == IMPLICIT_CAST and node.get("castKind") == INTEGRAL_CAST:
                self.converted(node, *children(node))
            elif kind == STATEMENT_EXPRESSION:
                self.value_of_statements(node)
            elif kind == COMPOUND_ASSIGNMENT:
                self.assigned(node, *children(node))
            elif kind == INITIALISER_LIST:
                self.initialised(children(node))

    def converted_to_floating(self, operand: dict) -> None:
        kind = INTEGERS.get(spelled_type(operand.get("type")))
        members = (self.fields.get(part.get("referencedMemberDecl")) for part in nodes(operand))
        if kind is not None and any(member is not None and member.declared in (BOOL, None) for member in members):
            self.cast(operand, kind)

    def converted(self, node: dict, operand: dict) -> None:
        target, source = (INTEGERS.get(spelled_type(part.get("type"))) for part in (node, operand))
        of_operands = target is not None and source is not None and target != source and min(target.bits, source.bits) >= INT_BITS
        if of_operands and operand["kind"] != IMPLICIT_CAST and self.holds_a_promoted_field(operand):
            self.cast(operand, target)

    def value_of_statements(self, node: dict) -> None:
        kind = INTEGERS.get(spelled_type(node.get("type")))
        [block] = children(node)
        if kind not in (None, INT) and kind.bits >= INT_BITS and self.holds_a_promoted_field(children(block)[-1]):
            self.cast(node, kind)

    def initialised(self, elements: list[dict]) -> None:
        for element in elements:
            if element["kind"] == IMPLICIT_CAST and element.get("castKind", "").endswith(TO_BOOLEAN):
                self.cast(*children(element), BOOL)

    def assigned(self, node: dict, target: dict, amount: dict) -> None:
        computed = INTEGERS.get(spelled_type(node.get("computeLHSType")))
        bits = self.shifted_by(amount) if node["opcode"] in SHIFTS else self.bits_of(amount)
        keeps_a_truth_value = KEEPS_ZERO_OR_ONE_WITH_A_TRUTH_VALUE if _is_truth_value(amount) else KEEPS_ZERO_OR_ONE
        for assigned in self.assigned_fields(target):
            if assigned.declared == BOOL and (computed is None or node["opcode"] not in keeps_a_truth_value):
                raise RefusedCode(TRUNCATED.format(code=shown_code(self.text, node)), source_offset(node))
            if assigned.declared is not None and spelled_type(node.get("computeResultType")) in FLOATING_TYPES:
                continue
            if not assigned.is_computed_alike(node["opcode"], computed, bits):
                raise RefusedCode(COMPUTED_OTHERWISE.format(code=shown_code(self.text, node)), source_offset(node))

    def shifted_by(self, amount: dict) -> int | None:
        return int(amount["value"]) if amount["kind"] == INTEGER_LITERAL else None

    def bits_of(self, amount: dict) -> int | None:
        while amount["kind"] in (IMPLICIT_CAST, PARENTHESES):
            [amount] = children(amount)
        if amount["kind"] == INTEGER_LITERAL:
            return int(amount["value"]).bit_length()
        if _is_truth_value(amount):
            return 1
        kind, member = INTEGERS.get(spelled_type(amount.get("type"))), self.fields.get(amount.get("referencedMemberDecl"))
        if kind is None or kind.signed:
            return None
        return member.width if member is not None else kind.bits

    def assigned_fields(self, target: dict) -> Iterator[_BitField]:
        if target["kind"] == MEMBER:
            if target.get("referencedMemberDecl") in self.fields:
                yield self.fields[target["referencedMemberDecl"]]
        elif target["kind"] not in PLAIN_OBJECTS and target.get("opcode") != DEREFERENCE:
            for part in children(target):
                yield from self.assigned_fields(part)

    def refuse_a_name_not_shown(self, code: str) -> None:
        known = self.shown | _designated_members(code) | _members_of_no_bit_field(code)
        names = {spelled: member.name for member in self.fields.values() for spelled in _spellings(member.name)}
        for offset, used in _member_uses(code).items():
            if used in names and offset not in known:
                raise RefusedCode(NOT_SHOWN.format(name=names[used]), offset)


def bit_field_casts(root: dict, text: str) -> tuple[Wrap, ...]:
    code = without_certain_literals(text.encode("utf-8").decode("latin-1"))
    for offset, definition in hidden_definitions(root, code):
        if not definition.startswith(ENUM_WORD) and _may_hold_a_bit_field(definition):
            raise RefusedCode(DEFINED_IN_AN_EXPRESSION.format(code=shortened(definition)), offset)
    fields = _declared_bit_fields(root)
    if not fields:
        return ()
    reader = _Reader(text, fields)
    reader.read(root)
    reader.refuse_a_name_not_shown(code)
    return tuple(reader.wraps)
