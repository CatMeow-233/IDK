from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any

__all__ = ["EnumOperandError", "EnumRewrite", "clang_view", "enum_rewrite", "same_code", "uses_enum_type"]

ENUM_DECL = "EnumDecl"
ENUM_CONSTANT_DECL = "EnumConstantDecl"
CONSTANT_EXPR = "ConstantExpr"
TYPEDEF_DECL = "TypedefDecl"
FIELD_DECL = "FieldDecl"
RECOVERY_EXPR = "RecoveryExpr"
CASTS = frozenset({"ImplicitCastExpr", "CStyleCastExpr"})
BINARY = "BinaryOperator"
COMPOUND_ASSIGNMENT = "CompoundAssignOperator"
SUBSCRIPT = "ArraySubscriptExpr"
UNARY = "UnaryOperator"
PARENTHESES = "ParenExpr"
CONDITIONAL = "ConditionalOperator"
SWITCH = "SwitchStmt"
SAME_VALUE_KINDS = frozenset({
    PARENTHESES, "StmtExpr", "CompoundStmt", "BinaryConditionalOperator", "OpaqueValueExpr", "GenericSelectionExpr",
    "ChooseExpr", CONSTANT_EXPR,
})
SIGN_READING_OPERATORS = frozenset({"<", ">", "<=", ">=", "/", "%", ">>"})
SIGN_FREE_OPERATORS = frozenset({"+", "-", "*", "&", "|", "^", "<<", ","})
SIGN_FREE_UNARY_OPERATORS = frozenset({"+", "-", "~", "__extension__"})
SIGN_READING_ASSIGNMENTS = frozenset({"/=", "%=", ">>="})
POINTER_SUFFIX = "*"
INT_BITS = 32
SIGNED_NAMES = {8: "signed char", 16: "short", INT_BITS: "int"}
UNSIGNED_NAMES = {8: "unsigned char", 16: "unsigned short", INT_BITS: "unsigned int"}
SIGNED_ENUMERATOR = "leanc_signed_enum"
PLAIN_TYPE_SPECIFIER = "typeof "
SIGN_ONLY_WORDS_RE = re.compile(r" (?:nsw|nuw|signext|zeroext)\b")
FILE_NAME_LINES = ("; ModuleID", "source_filename")

_WORD_RE = re.compile(r"\benum\b")
_DEFINITION_WITHOUT_OBJECT_RE = re.compile(r"\benum\b(?:\s+[A-Za-z_]\w*)?\s*\{[^{};\"']*\}\s*;")
_LINE_MARKER_RE = re.compile(r"^[ \t]*#[ \t]*\d+[ \t]+\"[^\n]*$", re.MULTILINE)
_ATOMIC_RE = re.compile(r"\b_Atomic\b(?P<specifier>(?=\s*\())?")
_QUALIFIER_RE = re.compile(r"\b(?:const|volatile|restrict)\b\s*")
_TAGGED_RE = re.compile(r"enum (?:\w+::)*(\w+)")
_UNNAMED_RE = re.compile(r"enum .*\(unnamed .*?(:\d+:\d+)\)")


class EnumOperandError(ValueError):
    pass


@dataclass(frozen=True)
class _Integer:
    name: str
    bits: int
    signed: bool = True
    enum: bool = False


LONG_TYPES = ("long", "long long")
INTEGERS = {
    kind.name: kind
    for kind in (
        _Integer("void", 0), _Integer("_Bool", 1, False), _Integer("char", 8), _Integer("short", 16), _Integer("int", 32),
        _Integer("signed char", 8), _Integer("unsigned char", 8, False), _Integer("unsigned short", 16, False),
        _Integer("unsigned int", 32, False), *(_Integer(f"{sign}{name}", 64, not sign) for sign in ("", "unsigned ") for name in LONG_TYPES),
    )
}


@dataclass(frozen=True)
class _Wrap:
    begin: int
    end: int
    opening: str
    closing: str


@dataclass(frozen=True)
class EnumRewrite:
    operands: tuple[_Wrap, ...]
    signed_types: tuple[_Wrap, ...]

    def converted(self, text: str) -> str:
        return _wrapped(text, self.operands)

    def with_signed_enums(self, text: str) -> str:
        return _wrapped(text, (*self.operands, *self.signed_types))


def _wrapped(text: str, wraps: tuple[_Wrap, ...]) -> str:
    data = text.encode("utf-8")
    edits = [(wrap.begin, 1, -wrap.end, order, wrap.opening) for order, wrap in enumerate(wraps)]
    edits += [(wrap.end, 0, -wrap.begin, -order, wrap.closing) for order, wrap in enumerate(wraps)]
    pieces: list[bytes] = []
    position = 0
    for offset, *_, inserted in sorted(edits):
        pieces += [data[position:offset], inserted.encode("ascii")]
        position = offset
    return b"".join([*pieces, data[position:]]).decode("utf-8")


def _blanked(match: re.Match[str]) -> str:
    return " " * len(match.group())


def _without_atomic(match: re.Match[str]) -> str:
    return PLAIN_TYPE_SPECIFIER if match["specifier"] is not None else _blanked(match)


def clang_view(text: str) -> str:
    unmarked = _LINE_MARKER_RE.sub(_blanked, text.encode("utf-8").decode("latin-1"))
    return _ATOMIC_RE.sub(_without_atomic, unmarked).encode("latin-1").decode("utf-8")


def _type_uses(text: str) -> str:
    return _DEFINITION_WITHOUT_OBJECT_RE.sub(_blanked, _LINE_MARKER_RE.sub(_blanked, text))


def uses_enum_type(text: str) -> bool:
    return _WORD_RE.search(_type_uses(text)) is not None


def same_code(left: str, right: str, *, whatever_the_sign: bool = False) -> bool:
    return _code_lines(left, whatever_the_sign) == _code_lines(right, whatever_the_sign)


def _code_lines(module: str, whatever_the_sign: bool) -> list[str]:
    lines = [line for line in module.split("\n") if not line.startswith(FILE_NAME_LINES)]
    return [SIGN_ONLY_WORDS_RE.sub("", line) for line in lines] if whatever_the_sign else lines


def _children(node: dict) -> list[dict]:
    return [child for child in node.get("inner") or [] if isinstance(child, dict) and child.get("kind")]


def _nodes(root: dict) -> Iterator[dict]:
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(_children(node)))


def _spelled(described: Any) -> str:
    if not isinstance(described, dict):
        return ""
    return _QUALIFIER_RE.sub("", described.get("desugaredQualType") or described.get("qualType") or "").strip()


def _offset(node: dict, key: str) -> int:
    offset = ((node.get("range") or {}).get(key) or {}).get("offset")
    if not isinstance(offset, int):
        raise EnumOperandError(f"clang gave a {node.get('kind')} no plain source position")
    return offset


def _end(node: dict) -> int:
    length = node["range"]["end"].get("tokLen")
    if not isinstance(length, int):
        raise EnumOperandError(f"clang gave a {node.get('kind')} no token length")
    return _offset(node, "end") + length


def _enumerator_value(node: dict, previous: int) -> int:
    for part in _nodes(node):
        if part.get("kind") == CONSTANT_EXPR and "value" in part:
            return int(part["value"])
    return previous + 1


def _underlying(values: list[int], packed: bool) -> _Integer | None:
    low, high = min(values), max(values)
    for bits in SIGNED_NAMES if packed else (INT_BITS,):
        if low >= 0 and high < 1 << bits:
            return _Integer(UNSIGNED_NAMES[bits], bits, False, True)
        if low < 0 and low >= -(1 << bits - 1) and high < 1 << bits - 1:
            return _Integer(SIGNED_NAMES[bits], bits, True, True)
    return None


@dataclass
class _Enums:
    text: str
    names: dict[str, set[_Integer]] = field(default_factory=dict)
    signed_types: list[_Wrap] = field(default_factory=list)
    bit_fields: set[str] = field(default_factory=set)

    @classmethod
    def declared(cls, root: dict, text: str) -> _Enums:
        enums = cls(text.encode("utf-8").decode("latin-1"))
        uses = _type_uses(enums.text)
        by_id: dict[str, _Integer] = {}
        for node in _nodes(root):
            if node.get("kind") == ENUM_DECL and any(child["kind"] == ENUM_CONSTANT_DECL for child in _children(node)):
                kind = enums.define(node, uses)
                if kind is not None:
                    by_id[node["id"]] = kind
            elif node.get("kind") == FIELD_DECL and node.get("isBitfield"):
                enums.bit_fields.add(node["id"])
            elif node.get("kind") == TYPEDEF_DECL:
                owned = {(part.get("ownedTagDecl") or {}).get("id") for part in _nodes(node)}
                for identity in owned & by_id.keys():
                    enums.names.setdefault(node["name"], set()).add(by_id[identity])
        return enums

    def define(self, node: dict, uses: str) -> _Integer | None:
        constants = [child for child in _children(node) if child["kind"] == ENUM_CONSTANT_DECL]
        values: list[int] = []
        for constant in constants:
            values.append(_enumerator_value(constant, values[-1] if values else -1))
        kind = _underlying(values, any(child["kind"] == "PackedAttr" for child in _children(node)))
        begin, tag = _offset(node, "begin"), node.get("name")
        if kind is None:
            if uses.startswith("enum", begin) or (tag and re.search(rf"\b{re.escape(tag)}\b", uses)):
                raise EnumOperandError(
                    f"the {f'enum {tag}' if tag else 'unnamed enum'} has an enumerator that fits neither int nor unsigned int "
                    "and is used as a type; CBMC computes with its objects as int"
                )
            return None
        line, column = self.text.count("\n", 0, begin) + 1, begin - self.text.rfind("\n", 0, begin)
        self.names.setdefault(f"enum {tag}" if tag else f":{line}:{column}", set()).add(kind)
        if not kind.signed:
            lowest = f"{SIGNED_ENUMERATOR}_{len(self.signed_types)} = -{(1 << kind.bits - 1) - 1} - (int)!!sizeof(enum {{"
            self.signed_types.append(_Wrap(_offset(constants[0], "begin"), _offset(node, "end"), lowest, "})"))
        return kind

    def integer(self, spelled: str) -> _Integer | None:
        tagged, unnamed = _TAGGED_RE.fullmatch(spelled), _UNNAMED_RE.fullmatch(spelled)
        name = f"enum {tagged.group(1)}" if tagged else unnamed.group(1) if unnamed else spelled
        kinds = self.names.get(name, set())
        if len(kinds) > 1:
            raise EnumOperandError(f"{name} names enum types of different sizes or signs")
        if not kinds and (tagged or unnamed):
            raise EnumOperandError(f"clang uses {spelled}, a type without a definition Lean C can read")
        return next(iter(kinds), None) or INTEGERS.get(spelled)

    def of(self, node: dict) -> _Integer | None:
        return self.integer(_spelled(node.get("type")))


@dataclass
class _Operands:
    enums: _Enums
    wraps: dict[tuple[int, int], _Wrap] = field(default_factory=dict)
    bit_fields: dict[int, _Wrap] = field(default_factory=dict)

    def wrap(self, node: dict, opening: str, closing: str) -> None:
        begin, end = _offset(node, "begin"), _end(node)
        self.wraps.setdefault((begin, end), _Wrap(begin, end, opening, closing))

    def cast(self, node: dict, kind: _Integer) -> None:
        self.wrap(node, f"(({kind.name})(", "))")

    def bit_field(self, node: dict) -> None:
        kind = self.enums.of(node)
        if kind is not None and kind.enum and not kind.signed and node.get("name"):
            begin, name = _offset(node, "begin"), node["loc"].get("offset")
            if not isinstance(name, int):
                raise EnumOperandError("clang gave a bit-field no plain source position")
            self.bit_fields.setdefault(begin, _Wrap(begin, name, f"__typeof__(({kind.name})sizeof(", ")) "))

    def read(self, root: dict) -> None:
        pending = [(root, False)]
        while pending:
            node, sign_read = pending.pop()
            if node["kind"] == RECOVERY_EXPR:
                raise EnumOperandError("clang could not type an expression")
            if node["kind"] == FIELD_DECL and node.get("isBitfield"):
                self.bit_field(node)
            pending.extend(self.parts(node, sign_read))

    def parts(self, node: dict, sign_read: bool) -> Iterable[tuple[dict, bool]]:
        kind, children = node["kind"], _children(node)
        if kind in CASTS and len(children) == 1:
            return [(children[0], self.converted(node, children[0], sign_read))]
        if kind in SAME_VALUE_KINDS or (kind == UNARY and node.get("opcode") in SIGN_FREE_UNARY_OPERATORS):
            return [(child, sign_read) for child in children]
        if kind == SWITCH:
            return [(child, any(part.get("isGNURange") for part in _nodes(node))) for child in children]
        if kind == CONDITIONAL:
            return [(child, sign_read and index > 0) for index, child in enumerate(children)]
        if kind == SUBSCRIPT or (kind == BINARY and _spelled(node.get("type")).endswith(POINTER_SUFFIX)):
            return [(child, self.indexed(child)) for child in children]
        if kind == BINARY:
            operator = node.get("opcode")
            read = operator in SIGN_READING_OPERATORS or (sign_read and operator in SIGN_FREE_OPERATORS)
            return [(child, read) for child in children]
        if kind == COMPOUND_ASSIGNMENT and len(children) == 2:
            self.assigned(node, children[0])
            return [(children[0], False), (children[1], node.get("opcode") in SIGN_READING_ASSIGNMENTS)]
        return [(child, False) for child in children]

    def converted(self, node: dict, operand: dict, sign_read: bool) -> bool:
        target, source = self.enums.of(node), self.enums.of(operand)
        if source is None:
            return True
        widened = target is None or target.bits > source.bits
        promoted = target is not None and not target.enum and not target.signed and target.bits == source.bits
        if source.enum and (widened or (promoted and sign_read and not source.signed)):
            self.cast(operand, source)
        return widened

    def indexed(self, operand: dict) -> bool:
        kind = self.enums.of(operand)
        if kind is not None and kind.enum and not kind.signed:
            self.cast(operand, kind)
        return True

    def assigned(self, node: dict, target: dict) -> None:
        kind, computed = self.enums.of(target), self.enums.integer(_spelled(node.get("computeLHSType")))
        if kind is None or not kind.enum or (computed == INTEGERS["int"] and kind.bits == INT_BITS):
            return
        sign_read = computed is None or node.get("opcode") in SIGN_READING_ASSIGNMENTS
        if sign_read or not (computed.bits == kind.bits or self.is_bit_field(target)):
            self.wrap(target, f"(*({kind.name} *)&(", "))")

    def is_bit_field(self, target: dict) -> bool:
        while target["kind"] == PARENTHESES:
            target = _children(target)[0]
        return target.get("referencedMemberDecl") in self.enums.bit_fields


def _parsed(dump: str) -> dict:
    try:
        root = json.loads(dump)
    except (json.JSONDecodeError, RecursionError) as error:
        raise EnumOperandError(f"clang's syntax tree cannot be read: {error}") from error
    if not isinstance(root, dict) or root.get("kind") != "TranslationUnitDecl":
        raise EnumOperandError("clang's syntax tree holds no translation unit")
    return root


def enum_rewrite(dump: str, text: str) -> EnumRewrite:
    root = _parsed(dump)
    enums = _Enums.declared(root, text)
    operands = _Operands(enums)
    operands.read(root)
    return EnumRewrite(tuple(operands.wraps.values()), (*enums.signed_types, *operands.bit_fields.values()))
