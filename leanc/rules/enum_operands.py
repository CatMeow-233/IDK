from __future__ import annotations

import json
import re
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from itertools import accumulate, zip_longest
from typing import Any

from leanc.rules.c_text import LITERAL_RE, has_uncertain_literal_ends, without_directives

__all__ = [
    "FILE_SCOPE", "EnumOperandError", "EnumRewrite", "clang_view", "differing_function", "enum_rewrite", "needs_conversion",
]

ENUM_DECL = "EnumDecl"
ENUM_CONSTANT_DECL = "EnumConstantDecl"
CONSTANT_EXPR = "ConstantExpr"
TYPEDEF_DECL = "TypedefDecl"
FIELD_DECL = "FieldDecl"
REFERENCE = "DeclRefExpr"
STRING = "StringLiteral"
ATTRIBUTE_SUFFIX = "Attr"
INITIALISER_LIST = "InitListExpr"
IMPLICIT_CAST = "ImplicitCastExpr"
INTEGER_LITERAL = "IntegerLiteral"
TO_BOOLEAN = "ToBoolean"
CASTS = frozenset({IMPLICIT_CAST, "CStyleCastExpr"})
COMPOUND_ASSIGNMENT = "CompoundAssignOperator"
SUBSCRIPT = "ArraySubscriptExpr"
PARENTHESES = "ParenExpr"
MEMBER = "MemberExpr"
DEREFERENCE = "*"
SAME_OBJECT_KINDS = CASTS | {PARENTHESES, COMPOUND_ASSIGNMENT}
ASSIGN = "="
COMMA = ","
SHIFT_ASSIGNMENTS = frozenset({"<<=", ">>="})
TRUTH_OPERATORS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
KEEPS_ZERO_OR_ONE = frozenset({"&=", "/=", "%=", ">>="})
KEEPS_ZERO_OR_ONE_WITH_A_TRUTH_VALUE = KEEPS_ZERO_OR_ONE | {"|=", "^=", "*=", "-="}
VOLATILE = "volatile"
INT_BITS = 32
NOT_A_BIT_FIELD = 1 << INT_BITS
SIGNED_NAMES = {8: "signed char", 16: "short", INT_BITS: "int"}
UNSIGNED_NAMES = {8: "unsigned char", 16: "unsigned short", INT_BITS: "unsigned int"}
SIGNED_ENUMERATOR = "leanc_signed_enum"
PLAIN_TYPE_SPECIFIER = "typeof "
RAW_STRING_START = 'R"'
SIGN_ONLY_WORDS_RE = re.compile(r" (?:nsw|nuw|signext|zeroext)\b")
FILE_SCOPE = ""

_WORD_RE = re.compile(r"\benum\b")
_FUNCTION_START_RE = re.compile(r"define [^@]*@\"?([\w$.]+)")
_ANY_WORD_RE = re.compile(r"[\w$]+")
_CONSTANTS_ONLY_RE = re.compile(r"\benum\b(?:\s+[A-Za-z_]\w*)?\s*\{(?P<body>(?:(?!\benum\b)[^{};\"'])*)\}\s*;")
_SMALL_ENUMERATOR_RE = re.compile(
    r"\s*(?P<name>\w+)\s*(?P<start>=\s*(?:-?\s*(?:0[xX][0-9a-fA-F]{1,7}|\d{1,9})(?![\w.])|(?P<near>[A-Za-z_]\w*)(?:\s*[-+]\s*\d{1,3}\b)?)\s*)?"
)
_INT_ENUMERATOR_RE = re.compile(r"\s*\w+\s*=(?>(?:0[xX][0-7]?[0-9a-fA-F]{1,7}|1?\d{1,9})(?![\w.])|[-+*/%<>&|^~!?:=()\s])+")
_LINE_MARKER_RE = re.compile(r"^[ \t]*#[ \t]*\d+[ \t]+\"[^\n]*$", re.MULTILINE)
_ATOMIC_RE = re.compile(r"\b_Atomic\b(?P<specifier>(?=\s*\())?")
_QUALIFIER_RE = re.compile(r"\b(?:const|volatile|restrict)\b\s*")
_TAGGED_RE = re.compile(r"enum (?:\w+::)*(\w+)")
_MAY_NAME_BOOL_RE = re.compile(r"\b(?:_Bool|typeof|__typeof|__typeof__)\b")
_COLON_OF_ANOTHER_KIND_RE = re.compile(
    r"\?|(?<![\w$])(?:case|default)(?![\w$\\])"
    r"|[;{}]\s*+(?:(?:const|volatile|signed|unsigned|char|short|int|long)\s++)*+(?:[A-Za-z_]\w*+\s*+)?+:"
)
_CODE_IN_AN_ARRAY_SIZE_RE = re.compile(r"\[[^\[\]]*[()]\{")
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
INT, UNSIGNED_INT, BOOL = INTEGERS["int"], INTEGERS["unsigned int"], INTEGERS["_Bool"]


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


def _every_constant_is_int(body: str) -> bool:
    small: set[str] = set()
    counted_from_small = True
    for enumerator in body.rstrip().removesuffix(",").split(","):
        found = _SMALL_ENUMERATOR_RE.fullmatch(enumerator)
        if found is not None and (found["near"] is None or found["near"] in small):
            if found["start"] is None and not counted_from_small:
                return False
            counted_from_small = True
            small.add(found["name"])
        elif _INT_ENUMERATOR_RE.fullmatch(enumerator) is not None:
            counted_from_small = False
        else:
            return False
    return True


def _blanked_if_every_constant_is_int(definition: re.Match[str]) -> str:
    return _blanked(definition) if _every_constant_is_int(definition["body"]) else definition.group()


def _type_uses(text: str) -> str:
    return _CONSTANTS_ONLY_RE.sub(_blanked, _LINE_MARKER_RE.sub(_blanked, text))


def _may_hold_a_bool_bit_field(text: str) -> bool:
    if _MAY_NAME_BOOL_RE.search(text) is None:
        return False
    code = without_directives(text)
    if RAW_STRING_START in code or has_uncertain_literal_ends(code):
        return True
    code = LITERAL_RE.sub(" ", code)
    return code.count(":") > len(_COLON_OF_ANOTHER_KIND_RE.findall(code))


def needs_conversion(text: str) -> bool:
    if _may_hold_a_bool_bit_field(text):
        return True
    unmarked = _LINE_MARKER_RE.sub(_blanked, text)
    return _WORD_RE.search(_CONSTANTS_ONLY_RE.sub(_blanked_if_every_constant_is_int, unmarked)) is not None


def differing_function(left: str, right: str, *, whatever_the_sign: bool = False) -> str | None:
    if whatever_the_sign:
        left, right = (SIGN_ONLY_WORDS_RE.sub("", module) for module in (left, right))
    function = FILE_SCOPE
    for mine, other in zip_longest(left.split("\n"), right.split("\n")):
        started = _FUNCTION_START_RE.match(mine or "")
        function = started[1] if started else function
        if mine != other:
            return function
        if mine == "}":
            function = FILE_SCOPE
    return None


def _children(node: dict) -> list[dict]:
    listed = (value for value in node.values() if isinstance(value, list))
    return [child for children in listed for child in children if isinstance(child, dict) and child.get("kind")]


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


def _constant_of(node: dict) -> int | None:
    expression = next((child for child in _children(node) if not child["kind"].endswith(ATTRIBUTE_SUFFIX)), None)
    while expression is not None and expression["kind"] in CASTS:
        expression = _children(expression)[0]
    if expression is None:
        return None
    if expression["kind"] != CONSTANT_EXPR or "value" not in expression:
        raise EnumOperandError(f"clang gave no value for {node.get('name')}")
    return int(expression["value"])


def _is_truth_value(node: dict) -> bool:
    while node["kind"] in (IMPLICIT_CAST, PARENTHESES) and _spelled(node.get("type")) != BOOL.name:
        node = _children(node)[0]
    is_literal = node["kind"] == INTEGER_LITERAL and node.get("value") in ("0", "1")
    return is_literal or _spelled(node.get("type")) == BOOL.name or node.get("opcode") in TRUTH_OPERATORS


def _fits_int(value: int) -> bool:
    return -(1 << INT_BITS - 1) <= value < 1 << INT_BITS - 1


def _require_ascii(name: str) -> None:
    if not name.isascii():
        raise EnumOperandError(f"the name {name} of an enum or enumerator that CBMC types differently is not ASCII")


def _is_used(tag: str, text: str) -> bool:
    _require_ascii(tag)
    return re.search(rf"(?<![\w$]){re.escape(tag)}(?![\w$])", text) is not None


def _inside_none(spans: list[tuple[int, int]]) -> Callable[[int], bool]:
    ordered = sorted(spans)
    starts = [start for start, _ in ordered]
    ends = [0, *accumulate((end for _, end in ordered), max)]
    return lambda offset: ends[bisect_right(starts, offset)] <= offset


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
    bit_widths: dict[str, int] = field(default_factory=dict)
    retyped: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def declared(cls, root: dict, text: str) -> _Enums:
        enums = cls(text.encode("utf-8").decode("latin-1"))
        uses = _type_uses(enums.text)
        by_id: dict[str, _Integer] = {}
        for node in _nodes(root):
            if node.get("fixedUnderlyingType"):
                raise EnumOperandError("an enum type names its underlying type, which CBMC ignores")
            if node.get("kind") == ENUM_DECL and any(child["kind"] == ENUM_CONSTANT_DECL for child in _children(node)):
                kind = enums.define(node, uses)
                if kind is not None:
                    by_id[node["id"]] = kind
            elif node.get("kind") == FIELD_DECL:
                enums.bit_widths[node["id"]] = (_constant_of(node) or 0) if node.get("isBitfield") else NOT_A_BIT_FIELD
            elif node.get("kind") == TYPEDEF_DECL:
                owned = {(part.get("ownedTagDecl") or {}).get("id") for part in _nodes(node)}
                for identity in owned & by_id.keys():
                    enums.names.setdefault(node["name"], set()).add(by_id[identity])
        return enums

    def define(self, node: dict, uses: str) -> _Integer | None:
        constants = [child for child in _children(node) if child["kind"] == ENUM_CONSTANT_DECL]
        values: list[int] = []
        for constant in constants:
            stated = _constant_of(constant)
            values.append(stated if stated is not None else values[-1] + 1 if values else 0)
        first_wide = next((index for index, value in enumerate(values) if not _fits_int(value)), len(values))
        if first_wide < len(values) - 1:
            self.retyped.update((constant["id"], constant) for constant in constants[first_wide:])
        kind = _underlying(values, any(child["kind"] == "PackedAttr" for child in _children(node)))
        begin, tag = _offset(node, "begin"), node.get("name")
        if kind is None:
            if uses.startswith("enum", begin) or (tag and _is_used(tag, uses)):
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
        return next(iter(kinds), None) or INTEGERS.get(spelled)

    def of(self, node: dict) -> _Integer | None:
        return self.integer(_spelled(node.get("type")))


@dataclass
class _Operands:
    enums: _Enums
    wraps: dict[tuple[int, int, str], _Wrap] = field(default_factory=dict)
    bit_fields: dict[int, _Wrap] = field(default_factory=dict)
    shown: list[tuple[int, int]] = field(default_factory=list)

    def wrap(self, node: dict, opening: str, closing: str) -> None:
        begin, end = _offset(node, "begin"), _end(node)
        self.wraps.setdefault((begin, end, opening), _Wrap(begin, end, opening, closing))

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
        for node in _nodes(root):
            kind, children = node["kind"], _children(node)
            if _CODE_IN_AN_ARRAY_SIZE_RE.search(_spelled(node.get("type"))):
                raise EnumOperandError("an array size holds a compound literal or a statement expression, which clang's syntax tree does not show")
            if kind == FIELD_DECL and node.get("isBitfield"):
                self.bit_field(node)
            elif kind in (REFERENCE, STRING) and self.enums.retyped:
                self.constant_or_text(node)
            elif kind in CASTS and len(children) == 1:
                self.converted(node, children[0])
            elif kind == COMPOUND_ASSIGNMENT:
                self.assigned(node, *children)
            elif kind == SUBSCRIPT:
                self.indexed(children)
            elif kind == INITIALISER_LIST:
                self.initialised(children)

    def constant_or_text(self, node: dict) -> None:
        if node["kind"] == REFERENCE:
            if node["referencedDecl"]["id"] not in self.enums.retyped:
                return
            self.cast(node, INTEGERS[_spelled(node.get("type"))])
        self.shown.append((_offset(node, "begin"), _end(node)))

    def constant_not_shown(self) -> str | None:
        constants = self.enums.retyped.values()
        declared = {constant["loc"].get("offset") for constant in constants}
        names = {constant["name"] for constant in constants}
        for name in names:
            _require_ascii(name)
        not_shown = _inside_none(self.shown)
        words = _ANY_WORD_RE.finditer(self.enums.text) if names else ()
        hidden = {word.group() for word in words if word.group() in names and word.start() not in declared and not_shown(word.start())}
        return min(hidden, default=None)

    def converted(self, node: dict, operand: dict) -> None:
        target, source = self.enums.of(node), self.enums.of(operand)
        if source is None or not source.enum:
            return
        still_an_enum = target is not None and target.enum and target.bits <= source.bits
        narrow_bit_field = target == INT and source.bits == INT_BITS and self.bit_width(operand) < INT_BITS
        if not still_an_enum and not narrow_bit_field:
            self.cast(operand, source)

    def indexed(self, operands: list[dict]) -> None:
        for operand in operands:
            kind = self.enums.of(operand)
            if kind is not None and kind.enum:
                self.cast(operand, kind)

    def initialised(self, elements: list[dict]) -> None:
        for element in elements:
            if element["kind"] == IMPLICIT_CAST and element.get("castKind", "").endswith(TO_BOOLEAN):
                self.cast(_children(element)[0], BOOL)

    def assigned(self, node: dict, target: dict, amount: dict) -> None:
        kind, computed = self.enums.of(target), self.enums.integer(_spelled(node.get("computeLHSType")))
        if kind == BOOL and not self.is_no_bit_field(target):
            harmless = KEEPS_ZERO_OR_ONE_WITH_A_TRUTH_VALUE if _is_truth_value(amount) else KEEPS_ZERO_OR_ONE
            if computed is None or node.get("opcode") not in harmless:
                raise EnumOperandError(
                    f"CBMC keeps only the lowest bit of the value that `{node.get('opcode')}` stores in a _Bool bit-field, which "
                    f"{target.get('name') or 'its left operand'} is or may be; write `x = x | y` instead of `x |= y`"
                )
        if kind is None or not kind.enum or (kind.bits == INT_BITS and computed == INT):
            return
        if kind.bits == INT_BITS and computed == UNSIGNED_INT and node.get("opcode") not in SHIFT_ASSIGNMENTS:
            self.cast(amount, computed)
        elif computed is None or self.bit_width(target) >= INT_BITS:
            volatile = f"{VOLATILE} " if VOLATILE in target["type"]["qualType"].split() else ""
            self.wrap(target, f"(*({volatile}{kind.name} *)&(", "))")

    def is_no_bit_field(self, target: dict) -> bool:
        while target["kind"] == PARENTHESES:
            target = _children(target)[0]
        if target["kind"] == MEMBER:
            return self.enums.bit_widths.get(target.get("referencedMemberDecl")) == NOT_A_BIT_FIELD
        return target["kind"] in (REFERENCE, SUBSCRIPT) or target.get("opcode") == DEREFERENCE

    def bit_width(self, operand: dict) -> int:
        while operand["kind"] in SAME_OBJECT_KINDS or operand.get("opcode") in (ASSIGN, COMMA):
            operand = _children(operand)[-1 if operand.get("opcode") == COMMA else 0]
        return self.enums.bit_widths.get(operand.get("referencedMemberDecl"), NOT_A_BIT_FIELD)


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
    hidden = operands.constant_not_shown()
    if hidden is not None:
        raise EnumOperandError(
            f"the enum of {hidden} goes on after an enumerator that does not fit int, so CBMC can give {hidden} another type than "
            "clang, and clang's syntax tree does not show every use of that name; declare the enumerators that fit int first"
        )
    signed_types = (*enums.signed_types, *operands.bit_fields.values()) if _WORD_RE.search(_type_uses(text)) else ()
    return EnumRewrite(tuple(operands.wraps.values()), signed_types)
