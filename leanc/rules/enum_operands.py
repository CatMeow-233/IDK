from __future__ import annotations

import re
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from itertools import accumulate, zip_longest
from typing import NamedTuple

from leanc.rules.c_text import without_certain_literals
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK,
    CASTS,
    COMPOUND_ASSIGNMENT,
    ENUM_DECL,
    ENUM_WORD,
    FIELD_DECL,
    INT,
    INTEGERS,
    INT_BITS,
    PARENTHESES,
    TYPEDEF_DECL,
    UNSIGNED_INT,
    IntegerType,
    RefusedCode,
    Wrap,
    children,
    constant_of,
    end_offset,
    hidden_definitions,
    nodes,
    shortened,
    source_offset,
    spelled_type,
    wrapped,
)

__all__ = [
    "FILE_SCOPE",
    "EnumConstants",
    "EnumReading",
    "EnumRewrite",
    "clang_view",
    "constant_readings",
    "differing_function",
    "enum_rewrite",
    "enum_type_names",
    "enums_with_unsure_types",
    "every_constant_is_int",
    "may_read_enums_differently",
    "mentions_an_enum",
    "names_an_enum_type",
    "type_readings",
    "types_by_constants",
    "with_constants_of_the_enum_type",
]

ENUM_CONSTANT_DECL = "EnumConstantDecl"
FUNCTION_DECL = "FunctionDecl"
REFERENCE = "DeclRefExpr"
STRING = "StringLiteral"
SUBSCRIPT = "ArraySubscriptExpr"
SAME_OBJECT_KINDS = CASTS | {PARENTHESES, COMPOUND_ASSIGNMENT}
ASSIGN = "="
COMMA = ","
SHIFT_ASSIGNMENTS = frozenset({"<<=", ">>="})
VOLATILE = "volatile"
NOT_A_BIT_FIELD = 1 << INT_BITS
LONG_BITS = 64
SIGNED_NAMES = {8: "signed char", 16: "short", INT_BITS: "int", LONG_BITS: "long"}
UNSIGNED_NAMES = {8: "unsigned char", 16: "unsigned short", INT_BITS: "unsigned int", LONG_BITS: "unsigned long"}
COPY_NUMBER = "_0123456789"
SIGNED_ENUMERATOR = "leanc_signed_enum"
PLAIN_TYPE_SPECIFIER = "typeof "
SIGN_ONLY_WORDS_RE = re.compile(r" (?:nsw|nuw|signext|zeroext)\b")
FILE_SCOPE = ""
CODE_IN_AN_ARRAY_SIZE = "an array size holds a compound literal or a statement expression, which clang's syntax tree does not show"
DEFINED_IN_AN_EXPRESSION = (
    "CBMC computes with enum operands as int, and clang's syntax tree does not show the enum type `{code}`, which is defined inside an "
    "expression or a parameter list; define the type on its own first"
)
NOT_SHOWN = "clang's syntax tree does not show the type of the enum `{code}`; define it on its own, with constants that fit long"

_WORD_RE = re.compile(r"\benum\b")
_PACKED_RE = re.compile(r"\b(?:__)?packed(?:__)?\b")
_ASSEMBLY_POSITION_RE = re.compile(r", !srcloc !(\d+)$", re.MULTILINE)
_NODE_OF_NUMBERS_RE = re.compile(r"^!(\d+) = !\{i64 \d+(?:, i64 \d+)*\}$", re.MULTILINE)
_FUNCTION_START_RE = re.compile(r"define [^@]*@\"?([\w$.]+)")
_ANY_WORD_RE = re.compile(r"[\w$]+")
_CONSTANTS_ONLY_RE = re.compile(r"\benum\b(?:\s+[A-Za-z_]\w*)?\s*\{(?P<body>(?:(?!\benum\b)[^{};\"'])*)\}\s*;")
_SMALL_ENUMERATOR_RE = re.compile(
    r"\s*(?P<name>\w+)\s*(?P<start>=\s*(?:-?\s*(?:0[xX][0-9a-fA-F]{1,7}|\d{1,9})(?![\w.])|(?P<near>[A-Za-z_]\w*)(?:\s*[-+]\s*\d{1,3}\b)?)\s*)?"
)
_INT_ENUMERATOR_RE = re.compile(r"\s*\w+\s*=(?>(?:0[xX][0-7]?[0-9a-fA-F]{1,7}|1?\d{1,9})(?![\w.])|[-+*/%<>&|^~!?:=()\s])+")
_LINE_MARKER_RE = re.compile(r"^[ \t]*#[ \t]*\d+[ \t]+\"[^\n]*$", re.MULTILINE)
_ATOMIC_RE = re.compile(r"\b_Atomic\b(?P<specifier>(?=\s*\())?")
_TAGGED_RE = re.compile(r"enum (?:\w+::)*(\w+)")
_CODE_IN_AN_ARRAY_SIZE_RE = re.compile(r"\[[^\[\]]*[()]\{")
_UNNAMED_RE = re.compile(r"enum .*\(unnamed .*?(:\d+:\d+)\)")
_ENUM_TYPE_RE = re.compile(r"(?:(?:const|volatile) )*enum (?:\w+|\(unnamed [^()]*\))")
_NAMED_BY_AN_ENUM_RE = re.compile(r"\benum\b[^{};]*(?:\{[^{}]*\})?\s*(\w+)\s*;")
_BLANK_LITERAL_RE = re.compile(r"([\"']) *\1")


EnumConstants = tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class EnumRewrite:
    operands: tuple[Wrap, ...]
    signed_types: tuple[Wrap, ...]

    def with_casts(self, casts: tuple[Wrap, ...]) -> EnumRewrite:
        return replace(self, operands=(*self.operands, *casts))

    def converted(self, text: str) -> str:
        return wrapped(text, self.operands)

    def with_signed_enums(self, text: str) -> str:
        return wrapped(text, (*self.operands, *self.signed_types))


class EnumReading(NamedTuple):
    word: str
    assertion: str

    @classmethod
    def of_a_value(cls, name: str, value: int) -> EnumReading:
        same = f"(long){name} == (long){value % (1 << LONG_BITS)}UL && {name} {'<' if value < 0 else '>='} 0"
        return cls(name, f'_Static_assert({same}, "{name} = {value}");')

    @classmethod
    def of_a_type(cls, word: str, code: str, kind: IntegerType) -> EnumReading:
        size, sign = f"sizeof({code}) == {kind.bits // 8}", f"((__typeof__({code}))-1 < 0) == {int(kind.signed)}"
        return cls(word, f'_Static_assert({size} && {sign}, "the enum type of {word} is {kind.name}");')


class _Definition(NamedTuple):
    node: dict
    values: dict[str, int]
    type: IntegerType | None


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


def may_read_enums_differently(text: str) -> bool:
    unmarked = _LINE_MARKER_RE.sub(_blanked, text)
    return mentions_an_enum(_CONSTANTS_ONLY_RE.sub(_blanked_if_every_constant_is_int, unmarked))


def mentions_an_enum(text: str) -> bool:
    return _WORD_RE.search(text) is not None


def names_an_enum_type(text: str) -> bool:
    return mentions_an_enum(_type_uses(_BLANK_LITERAL_RE.sub(_blanked, without_certain_literals(text))))


def enum_type_names(code: str) -> set[str]:
    return {ENUM_WORD, *_NAMED_BY_AN_ENUM_RE.findall(code)}


def _without_assembly_positions(module: str) -> str:
    positions = set(_ASSEMBLY_POSITION_RE.findall(module))
    code = _ASSEMBLY_POSITION_RE.sub("", module)
    return _NODE_OF_NUMBERS_RE.sub(lambda node: "" if node[1] in positions else node.group(), code) if positions else code


def differing_function(left: str, right: str, *, whatever_the_sign: bool = False) -> str | None:
    left, right = map(_without_assembly_positions, (left, right))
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


def _fits_int(value: int) -> bool:
    return -(1 << INT_BITS - 1) <= value < 1 << INT_BITS - 1


def _require_ascii(name: str) -> None:
    if not name.isascii():
        raise RefusedCode(f"the name {name} of an enum or enumerator that CBMC types differently is not ASCII")


def _is_used(tag: str, text: str) -> bool:
    _require_ascii(tag)
    return re.search(rf"(?<![\w$]){re.escape(tag)}(?![\w$])", text) is not None


def _inside_none(spans: list[tuple[int, int]]) -> Callable[[int], bool]:
    ordered = sorted(spans)
    starts = [start for start, _ in ordered]
    ends = [0, *accumulate((end for _, end in ordered), max)]
    return lambda offset: ends[bisect_right(starts, offset)] <= offset


def _constants(enum: dict) -> list[dict]:
    return [child for child in children(enum) if child["kind"] == ENUM_CONSTANT_DECL]


def _values(constants: list[dict]) -> list[int]:
    values: list[int] = []
    for constant in constants:
        stated = constant_of(constant)
        values.append(stated if stated is not None else values[-1] + 1 if values else 0)
    return values


def _underlying(enum: dict, values: list[int], widest: int = INT_BITS) -> IntegerType | None:
    low, high = min(values), max(values)
    narrowest = min(SIGNED_NAMES) if any(child["kind"] == "PackedAttr" for child in children(enum)) else INT_BITS
    for bits in (bits for bits in SIGNED_NAMES if narrowest <= bits <= widest):
        if low >= 0 and high < 1 << bits:
            return IntegerType(UNSIGNED_NAMES[bits], bits, False, True)
        if low < 0 and low >= -(1 << bits - 1) and high < 1 << bits - 1:
            return IntegerType(SIGNED_NAMES[bits], bits, True, True)
    return None


@dataclass
class _Enums:
    text: str
    names: dict[str, set[IntegerType]] = field(default_factory=dict)
    signed_types: list[Wrap] = field(default_factory=list)
    bit_widths: dict[str, int] = field(default_factory=dict)
    retyped: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def declared(cls, root: dict, text: str) -> _Enums:
        enums = cls(text.encode("utf-8").decode("latin-1"))
        uses = _type_uses(enums.text)
        by_id: dict[str, IntegerType] = {}
        for node in nodes(root):
            if node.get("fixedUnderlyingType"):
                raise RefusedCode("an enum type names its underlying type, which CBMC ignores")
            if node.get("kind") == ENUM_DECL and _constants(node):
                kind = enums.define(node, uses)
                if kind is not None:
                    by_id[node["id"]] = kind
            elif node.get("kind") == FIELD_DECL and node.get(BIT_FIELD_MARK):
                enums.bit_widths[node["id"]] = constant_of(node) or 0
            elif node.get("kind") == TYPEDEF_DECL:
                owned = {(part.get("ownedTagDecl") or {}).get("id") for part in nodes(node)}
                for identity in owned & by_id.keys():
                    enums.names.setdefault(node["name"], set()).add(by_id[identity])
        for offset, definition in hidden_definitions(root, without_certain_literals(enums.text)):
            if definition.startswith(ENUM_WORD):
                raise RefusedCode(DEFINED_IN_AN_EXPRESSION.format(code=shortened(definition)), offset)
        return enums

    def define(self, node: dict, uses: str) -> IntegerType | None:
        constants = _constants(node)
        values = _values(constants)
        first_wide = next((index for index, value in enumerate(values) if not _fits_int(value)), len(values))
        if first_wide < len(values) - 1:
            self.retyped.update((constant["id"], constant) for constant in constants[first_wide:])
        kind = _underlying(node, values)
        begin, tag = source_offset(node), node.get("name")
        if kind is None:
            if uses.startswith("enum", begin) or (tag and _is_used(tag, uses)):
                raise RefusedCode(
                    f"the {f'enum {tag}' if tag else 'unnamed enum'} has an enumerator that fits neither int nor unsigned int "
                    "and is used as a type; CBMC computes with its objects as int",
                    begin,
                )
            return None
        line, column = self.text.count("\n", 0, begin) + 1, begin - self.text.rfind("\n", 0, begin)
        self.names.setdefault(f"enum {tag}" if tag else f":{line}:{column}", set()).add(kind)
        if not kind.signed:
            lowest = f"{SIGNED_ENUMERATOR}_{len(self.signed_types)} = -{(1 << kind.bits - 1) - 1} - (int)!!sizeof(enum {{"
            self.signed_types.append(Wrap(source_offset(constants[0]), source_offset(node, "end"), lowest, "})"))
        return kind

    def integer(self, spelled: str) -> IntegerType | None:
        tagged, unnamed = _TAGGED_RE.fullmatch(spelled), _UNNAMED_RE.fullmatch(spelled)
        name = f"enum {tagged.group(1)}" if tagged else unnamed.group(1) if unnamed else spelled
        kinds = self.names.get(name, set())
        if len(kinds) > 1:
            raise RefusedCode(f"{name} names enum types of different sizes or signs")
        return next(iter(kinds), None) or INTEGERS.get(spelled)

    def of(self, node: dict) -> IntegerType | None:
        return self.integer(spelled_type(node.get("type")))


@dataclass
class _Operands:
    enums: _Enums
    wraps: dict[Wrap, None] = field(default_factory=dict)
    bit_fields: dict[int, Wrap] = field(default_factory=dict)
    shown: list[tuple[int, int]] = field(default_factory=list)

    def cast(self, node: dict, kind: IntegerType) -> None:
        self.wraps.setdefault(Wrap.cast(node, kind))

    def bit_field(self, node: dict) -> None:
        kind = self.enums.of(node)
        if kind is not None and kind.enum and not kind.signed and node.get("name"):
            begin, name = source_offset(node), node["loc"].get("offset")
            if not isinstance(name, int):
                raise RefusedCode("clang gave a bit-field no plain source position")
            self.bit_fields.setdefault(begin, Wrap(begin, name, f"__typeof__(({kind.name})sizeof(", ")) "))

    def read(self, root: dict) -> None:
        for node in nodes(root):
            kind, parts = node["kind"], children(node)
            if _CODE_IN_AN_ARRAY_SIZE_RE.search(spelled_type(node.get("type"))):
                raise RefusedCode(CODE_IN_AN_ARRAY_SIZE)
            if kind == FIELD_DECL and node.get(BIT_FIELD_MARK):
                self.bit_field(node)
            elif kind in (REFERENCE, STRING) and self.enums.retyped:
                self.constant_or_text(node)
            elif kind in CASTS and len(parts) == 1:
                self.converted(node, parts[0])
            elif kind == COMPOUND_ASSIGNMENT:
                self.assigned(node, *parts)
            elif kind == SUBSCRIPT:
                self.indexed(parts)

    def constant_or_text(self, node: dict) -> None:
        if node["kind"] == REFERENCE:
            if node["referencedDecl"]["id"] not in self.enums.retyped:
                return
            self.cast(node, INTEGERS[spelled_type(node.get("type"))])
        self.shown.append((source_offset(node), end_offset(node)))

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

    def assigned(self, node: dict, target: dict, amount: dict) -> None:
        kind, computed = self.enums.of(target), self.enums.integer(spelled_type(node.get("computeLHSType")))
        if kind is None or not kind.enum or (kind.bits == INT_BITS and computed == INT):
            return
        if kind.bits == INT_BITS and computed == UNSIGNED_INT and node.get("opcode") not in SHIFT_ASSIGNMENTS:
            self.cast(amount, computed)
        elif computed is None or self.bit_width(target) >= INT_BITS:
            volatile = f"{VOLATILE} " if VOLATILE in target["type"]["qualType"].split() else ""
            self.wraps.setdefault(Wrap(source_offset(target), end_offset(target), f"(*({volatile}{kind.name} *)&(", "))"))

    def bit_width(self, operand: dict) -> int:
        while operand["kind"] in SAME_OBJECT_KINDS or operand.get("opcode") in (ASSIGN, COMMA):
            operand = children(operand)[-1 if operand.get("opcode") == COMMA else 0]
        return self.enums.bit_widths.get(operand.get("referencedMemberDecl"), NOT_A_BIT_FIELD)


def enum_rewrite(root: dict, text: str) -> EnumRewrite:
    enums = _Enums.declared(root, text)
    operands = _Operands(enums)
    operands.read(root)
    hidden = operands.constant_not_shown()
    if hidden is not None:
        raise RefusedCode(
            f"the enum of {hidden} goes on after an enumerator that does not fit int, so CBMC can give {hidden} another type than "
            "clang, and clang's syntax tree does not show every use of that name; declare the enumerators that fit int first"
        )
    signed_types = (*enums.signed_types, *operands.bit_fields.values()) if mentions_an_enum(_type_uses(text)) else ()
    return EnumRewrite(tuple(operands.wraps), signed_types)


def _outside_functions(node: dict) -> list[dict]:
    return [child for child in children(node) if child["kind"] != FUNCTION_DECL]


def _definitions(root: dict, below: Callable[[dict], list[dict]] = children) -> Iterator[_Definition]:
    for node in nodes(root, below):
        if node.get("kind") == ENUM_DECL and (constants := _constants(node)):
            values = _values(constants)
            names = (constant["name"] for constant in constants)
            yield _Definition(node, dict(zip(names, values)), _underlying(node, values, LONG_BITS))


def every_constant_is_int(root: dict) -> bool:
    return all(_fits_int(value) for enum in _definitions(root) for value in enum.values.values())


def constant_readings(root: dict) -> list[EnumReading]:
    enums = _definitions(root, _outside_functions)
    return [EnumReading.of_a_value(name, value) for enum in enums for name, value in enum.values.items()]


def type_readings(root: dict) -> list[EnumReading]:
    types = {enum.node["id"]: enum for enum in _definitions(root, _outside_functions) if enum.type is not None}
    read = [EnumReading.of_a_type(name, name, enum.type) for enum in types.values() for name in enum.values]
    tags = [(enum.node["name"], enum.type) for enum in types.values() if enum.node.get("name")]
    read += [EnumReading.of_a_type(tag, f"(enum {tag})0", kind) for tag, kind in tags]
    for alias in nodes(root, _outside_functions):
        if alias.get("kind") == TYPEDEF_DECL and _ENUM_TYPE_RE.fullmatch(alias["type"]["qualType"]):
            owned = {(part.get("ownedTagDecl") or {}).get("id") for part in nodes(alias)} & types.keys()
            read += [EnumReading.of_a_type(alias["name"], f"({alias['name']})0", types[enum].type) for enum in owned]
    return read


def enums_with_unsure_types(root: dict, text: str) -> list[int]:
    data = text.encode("utf-8")
    names = {name for enum in _definitions(root) for name in enum.values}

    def code(node: dict) -> str:
        return data[source_offset(node) : end_offset(node)].decode("utf-8")

    def is_unsure(enum: _Definition) -> bool:
        only_defines = sum(word in names for word in _ANY_WORD_RE.findall(code(enum.node))) == len(enum.values)
        return not only_defines or not all(map(_fits_int, enum.values.values()))

    functions = ((node, list(_definitions(node))) for node in nodes(root) if node.get("kind") == FUNCTION_DECL)
    return [
        source_offset(enum.node)
        for function, enums in functions
        for enum in enums
        if is_unsure(enum) or _PACKED_RE.search(code(function)) is not None
    ]


def types_by_constants(root: dict) -> set[tuple[EnumConstants, IntegerType | None]]:
    return {(tuple((name.rstrip(COPY_NUMBER), value) for name, value in enum.values.items()), enum.type) for enum in _definitions(root)}


def with_constants_of_the_enum_type(root: dict, text: str) -> str:
    code = _LINE_MARKER_RE.sub(_blanked, text.encode("utf-8").decode("latin-1"))
    types: list[Wrap] = []
    for node, _, kind in _definitions(root):
        begin = source_offset(node)
        brace = code.rfind("{", begin, source_offset(_constants(node)[0]))
        if kind is None or brace < 0:
            raise RefusedCode(NOT_SHOWN.format(code=shortened(code[begin : end_offset(node)])))
        types.append(Wrap(brace, brace, f": {kind.name} ", ""))
    for _, definition in hidden_definitions(root, without_certain_literals(code)):
        if definition.startswith(ENUM_WORD):
            raise RefusedCode(NOT_SHOWN.format(code=shortened(definition)))
    return wrapped(text, types)
