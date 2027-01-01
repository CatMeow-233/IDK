from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from leanc.lang.clang_ast import FUNCTION_DECL, LISTS_OF_NODES, ClangAstError, check_lists_of_nodes
from leanc.rules.c_text import without_certain_literals, without_directives

__all__ = [
    "BIT_FIELD_MARK",
    "BOOL",
    "CASTS",
    "CODE_IN_A_TYPE",
    "COMPOUND_ASSIGNMENT",
    "ENUM_CONSTANT_DECL",
    "ENUM_DECL",
    "ENUM_WORD",
    "EXTENSION",
    "FIELD_DECL",
    "INT",
    "INTEGERS",
    "IMPLICIT_CAST",
    "INITIALISER_LIST",
    "INT_BITS",
    "MEMBER",
    "MisreadCode",
    "PARENTHESES",
    "POINTER_CAST",
    "RECORD_DECL",
    "SELECTIONS",
    "TRANSLATION_UNIT",
    "TYPEDEF_DECL",
    "UNSIGNED_INT",
    "IntegerType",
    "RefusedCode",
    "Wrap",
    "as_written",
    "children",
    "constant_of",
    "end_of_the_name",
    "end_offset",
    "enumerators_of",
    "has_source",
    "hidden_definitions",
    "hides_a_named_type",
    "holds",
    "integer_types",
    "nodes",
    "parsed_tree",
    "shortened",
    "shown_code",
    "source_offset",
    "spelled_type",
    "type_or_enum",
    "typedefs_of",
    "types_defined_inside",
    "with_shown_code",
    "without_casts",
    "without_parentheses",
    "wrapped",
]

ENUM_DECL = "EnumDecl"
ENUM_CONSTANT_DECL = "EnumConstantDecl"
RECORD_DECL = "RecordDecl"
FIELD_DECL = "FieldDecl"
TYPEDEF_DECL = "TypedefDecl"
BIT_FIELD_MARK = "isBitfield"
CONSTANT_EXPR = "ConstantExpr"
IMPLICIT_CAST = "ImplicitCastExpr"
CASTS = frozenset({IMPLICIT_CAST, "CStyleCastExpr"})
POINTER_CAST = "BitCast"
COMPOUND_ASSIGNMENT = "CompoundAssignOperator"
PARENTHESES = "ParenExpr"
EXTENSION = "__extension__"
MEMBER = "MemberExpr"
SELECTIONS = frozenset({"ChooseExpr", "GenericSelectionExpr"})
INITIALISER_LIST = "InitListExpr"
ARM_OF_A_TYPE_SELECTION = "associationKind"
ENUM_WORD = "enum"
OPENING_BRACES = ("{", "<%")
TRANSLATION_UNIT = "TranslationUnitDecl"
KEPT_CHILDREN = "leanc children"
ATTRIBUTE_SUFFIX = "Attr"
TYPE_OF, CODE_IN_A_TYPE, TYPE_KEYS = "typeof", "lean_c_code_", ("desugaredQualType", "qualType")
INT_BITS = 32
KEPT_TYPES = 4096
MAX_SHOWN_CODE = 60
TRUTH_VALUES = {"false": 0, "true": 1}
LONG_TYPES = ("long", "long long")
_TAG = r"[^\s{}()\[\];:,=*<]+"
_DEFINITION_RE = re.compile(rf"(?<![\w$])(?:{ENUM_WORD}|struct|union)(?![\w$])\s*(?:__(?:attribute|declspec)|\[|(?:{_TAG}\s*)?(?::[^;{{}}]*)?(?:\{{|<%))")
_UNNAMED_RECORD_RE = re.compile(r"(?:struct|union)\s*(?:\{|<%)")
_UNNAMED_TYPE_RE = re.compile(rf"(?:{ENUM_WORD}|struct|union)\s*(?:\{{|<%)")
_BRACE_RE = re.compile(r"[{}]|<%|%>")
_INTEGER_RE = re.compile(r"-?[0-9]+")
_QUALIFIER_RE = re.compile(r"\b(?:const|volatile|restrict)\b\s*")
_BEGIN_OF_A_TYPEOF_RE, _NAMED_CODE_RE = re.compile(rf"\b{TYPE_OF} ?\("), re.compile(rf"{CODE_IN_A_TYPE}((?:[0-9a-f]{{2}})+)")
_WHOLE_ARRAY_RE = re.compile(r"\(\(__typeof__\((&\w+)\)\)\w+\)")
_PARENTHESIS_OR_TEXT_RE = re.compile(r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|[()]""")


def with_shown_code(text: str) -> str:
    return _NAMED_CODE_RE.sub(lambda named: bytes.fromhex(named[1]).decode("utf-8", "replace"), text)


class RefusedCode(ValueError):
    def __init__(self, why: str, offset: int | None = None) -> None:
        super().__init__(with_shown_code(why))
        self.offset = offset


class MisreadCode(RefusedCode):
    pass


@dataclass(frozen=True)
class IntegerType:
    name: str
    bits: int
    signed: bool = True
    enum: bool = False

    @property
    def values(self) -> range:
        return range(-(1 << self.bits - 1), 1 << self.bits - 1) if self.signed else range(1 << self.bits)


INTEGERS = {
    kind.name: kind
    for kind in (
        IntegerType("_Bool", 1, False), IntegerType("char", 8), IntegerType("short", 16), IntegerType("int", 32),
        IntegerType("signed char", 8), IntegerType("unsigned char", 8, False), IntegerType("unsigned short", 16, False),
        IntegerType("unsigned int", 32, False), *(IntegerType(f"{sign}{name}", 64, not sign) for sign in ("", "unsigned ") for name in LONG_TYPES),
    )
}
WIDE_INTEGERS = {
    kind.name: kind for kind in (IntegerType("__int128", 128), IntegerType("unsigned __int128", 128, signed=False))
}
INT, UNSIGNED_INT, BOOL = INTEGERS["int"], INTEGERS["unsigned int"], INTEGERS["_Bool"]


def holds(values: range, others: range) -> bool:
    return values.start <= others.start and others.stop <= values.stop


def integer_types(*, char_is_unsigned: bool) -> dict[str, IntegerType]:
    return {**INTEGERS, **WIDE_INTEGERS, "char": replace(INTEGERS["char"], signed=not char_is_unsigned)}


@dataclass(frozen=True)
class Wrap:
    begin: int
    end: int
    opening: str
    closing: str

    @classmethod
    def cast(cls, node: dict, kind: IntegerType) -> Wrap:
        return cls(source_offset(node), end_offset(node), f"(({kind.name})(", "))")


def wrapped(text: str, wraps: Iterable[Wrap]) -> str:
    data = text.encode("utf-8")
    edits = [edit for order, wrap in enumerate(dict.fromkeys(wraps)) for edit in (
        (wrap.begin, 1, -wrap.end, order, wrap.opening), (wrap.end, 0, -wrap.begin, -order, wrap.closing)
    )]
    pieces: list[bytes] = []
    position = 0
    for offset, *_, inserted in sorted(edits):
        pieces += [data[position:offset], inserted.encode("utf-8")]
        position = offset
    return b"".join([*pieces, data[position:]]).decode("utf-8")


def children(node: dict) -> list[dict]:
    return node[KEPT_CHILDREN] if KEPT_CHILDREN in node else _listed_children(node)


def _listed_children(node: dict) -> list[dict]:
    listed = [child for key in LISTS_OF_NODES for child in node.get(key) or [] if isinstance(child, dict)]
    arms_opened = (children(child) if ARM_OF_A_TYPE_SELECTION in child else [child] for child in listed)
    return [child for group in arms_opened for child in group if child.get("kind")]


def as_written(node: dict) -> dict:
    while node["kind"] in (IMPLICIT_CAST, PARENTHESES):
        [node] = children(node)
    return node


def nodes(root: dict, below: Callable[[dict], list[dict]] = children) -> Iterator[dict]:
    pending = [root]
    while pending:
        node = pending.pop()
        yield node
        pending.extend(reversed(below(node)))


def without_casts(node: dict) -> dict:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node


def without_parentheses(node: dict) -> dict:
    while node["kind"] == PARENTHESES or node.get("opcode") == EXTENSION:
        [node] = children(node)
    return node


def spelled_type(described: Any) -> str:
    if not isinstance(described, dict):
        return ""
    return _QUALIFIER_RE.sub("", described.get("desugaredQualType") or described.get("qualType") or "").strip()


def type_or_enum(described: dict) -> str:
    spelled = spelled_type(described)
    named = f"{ENUM_WORD} {spelled}"
    return named if described.get("qualType") == named else spelled


def typedefs_of(root: dict, meaning: Callable[[dict], str] = spelled_type) -> dict[str, set[str]]:
    named: dict[str, set[str]] = {}
    for node in nodes(root):
        if node["kind"] == TYPEDEF_DECL:
            named.setdefault(node["name"], set()).add(meaning(node["type"]))
    return named


def source_offset(node: dict, key: str = "begin") -> int:
    offset = ((node.get("range") or {}).get(key) or {}).get("offset")
    if not isinstance(offset, int):
        raise RefusedCode(f"clang gave a {node.get('kind')} no plain source position")
    return offset


def end_offset(node: dict) -> int:
    length = node["range"]["end"].get("tokLen")
    if not isinstance(length, int):
        raise RefusedCode(f"clang gave a {node.get('kind')} no token length")
    return source_offset(node, "end") + length


def end_of_the_name(declaration: dict) -> int:
    name = declaration.get("loc") or {}
    if not isinstance(name.get("offset"), int) or not isinstance(name.get("tokLen"), int):
        raise RefusedCode(f"clang gave the name of a {declaration.get('kind')} no plain source position")
    return name["offset"] + name["tokLen"]


def has_source(node: dict) -> bool:
    return bool((node.get("range") or {}).get("begin"))


def shortened(code: str) -> str:
    code = " ".join(code.split())
    return code if len(code) <= MAX_SHOWN_CODE else f"{code[:MAX_SHOWN_CODE]}..."


def shown_code(text: str, node: dict) -> str:
    code = text.encode("utf-8")[source_offset(node) : end_offset(node)].decode("utf-8", "replace")
    return shortened(_WHOLE_ARRAY_RE.sub(r"\1", code))


def _definition_at(code: str, start: int) -> str:
    depth = 0
    for brace in _BRACE_RE.finditer(code, start):
        depth += 1 if brace.group() in OPENING_BRACES else -1
        if depth == 0 and code.count("(", start, brace.end()) == code.count(")", start, brace.end()):
            return code[start : brace.end()]
    return code[start:]


def hidden_definitions(root: dict, code: str) -> Iterator[tuple[int, str]]:
    shown = {source_offset(node) for node in nodes(root) if node.get("kind") in (ENUM_DECL, RECORD_DECL) and has_source(node)}
    code = without_directives(code)
    for definition in _DEFINITION_RE.finditer(code):
        if definition.start() not in shown:
            yield definition.start(), _definition_at(code, definition.start())


def hides_a_named_type(root: dict, code: str) -> bool:
    return any(_UNNAMED_TYPE_RE.match(definition) is None for _, definition in hidden_definitions(root, without_certain_literals(code)))


def types_defined_inside(root: dict, code: str) -> list[int]:
    code = without_directives(code)
    placed = [node for node in nodes(root) if has_source(node)]
    functions = [(source_offset(node), end_offset(node)) for node in placed if node["kind"] == FUNCTION_DECL]
    enums = [node for node in placed if node["kind"] == ENUM_DECL]
    records = [node for node in placed if node["kind"] == RECORD_DECL and node.get("name") and node.get("completeDefinition")]
    spelled = [definition.start() for definition in _DEFINITION_RE.finditer(code)]
    named = {offset for offset in spelled if _UNNAMED_RECORD_RE.match(code, offset) is None}

    def is_inside(offset: int) -> bool:
        in_parentheses = code.count("(", 0, offset) > code.count(")", 0, offset)
        return in_parentheses or any(begin <= offset < end for begin, end in functions)

    return sorted(filter(is_inside, named | {source_offset(node) for node in (*enums, *records)}))


def constant_of(node: dict) -> int | None:
    expression = next((child for child in children(node) if not child["kind"].endswith(ATTRIBUTE_SUFFIX)), None)
    while expression is not None and expression["kind"] in CASTS:
        expression = children(expression)[0]
    if expression is None:
        return None
    value = str(expression.get("value")) if expression["kind"] == CONSTANT_EXPR else ""
    if value in TRUTH_VALUES:
        return TRUTH_VALUES[value]
    if _INTEGER_RE.fullmatch(value) is None:
        raise RefusedCode(f"clang gave no value for {node.get('name')}")
    return int(value)


def enumerators_of(enum: dict) -> list[tuple[dict, int]]:
    found: list[tuple[dict, int]] = []
    for constant in children(enum):
        if constant["kind"] == ENUM_CONSTANT_DECL:
            stated = constant_of(constant)
            found.append((constant, stated if stated is not None else found[-1][1] + 1 if found else 0))
    return found


def _end_of_the_code(spelled: str, begin: int) -> int:
    depth = 1
    for token in _PARENTHESIS_OR_TEXT_RE.finditer(spelled, begin):
        depth += (token[0] == "(") - (token[0] == ")")
        if depth == 0:
            return token.start()
    return len(spelled)


@lru_cache(maxsize=KEPT_TYPES)
def _with_named_code(spelled: str) -> str:
    kept, at = "", 0
    while (typeof := _BEGIN_OF_A_TYPEOF_RE.search(spelled, at)) is not None:
        end = _end_of_the_code(spelled, typeof.end())
        code = spelled[typeof.end() : end].encode("utf-8").hex()
        kept, at = f"{kept}{spelled[at : typeof.end()]}{CODE_IN_A_TYPE}{code}", end
    return kept + spelled[at:]


def _with_named_code_in_types(node: dict) -> dict:
    for key in TYPE_KEYS:
        if isinstance(node.get(key), str):
            node[key] = _with_named_code(node[key])
    return node


def parsed_tree(dump: str) -> dict:
    try:
        root = json.loads(dump, object_hook=_with_named_code_in_types if TYPE_OF in dump else None)
    except (json.JSONDecodeError, RecursionError) as error:
        raise RefusedCode(f"clang's syntax tree cannot be read: {error}") from error
    if not isinstance(root, dict) or root.get("kind") != TRANSLATION_UNIT:
        raise RefusedCode("clang's syntax tree holds no translation unit")
    try:
        for node in nodes(root):
            check_lists_of_nodes(node)
            node[KEPT_CHILDREN] = _listed_children(node)
    except ClangAstError as error:
        raise RefusedCode(f"clang's syntax tree cannot be read: {error}") from error
    return root
