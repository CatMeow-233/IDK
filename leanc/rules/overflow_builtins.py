from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from leanc.rules.c_text import without_certain_literals
from leanc.rules.clang_tree import (
    CASTS,
    INTEGERS,
    PARENTHESES,
    TYPEDEF_DECL,
    IntegerType,
    RefusedCode,
    children,
    nodes,
    shown_code,
    source_offset,
    spelled_type,
)

__all__ = ["may_check_an_overflow", "refuse_inexact_overflow_checks"]

CALL = "CallExpr"
REFERENCE = "DeclRefExpr"
LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral"})
ADDRESS_OF = "&"
POINTER_MARK = "*"
EXACT_INTEGERS = {
    **INTEGERS, "__int128": IntegerType("__int128", 128), "unsigned __int128": IntegerType("unsigned __int128", 128, False),
}
INEXACT = (
    "CBMC converts both operands of `{call}` to {result} before it computes, the build computes with their exact values, and {result} "
    "does not hold every value of `{operand}`, which has the type {type}; check its range and cast it to {result}, or use a wider result"
)
UNKNOWN_TYPES = "Lean C cannot tell the integer types of `{call}`, whose operands CBMC converts to the type of the result before it computes"
NOT_SHOWN = "clang's syntax tree does not show every use of {name}, whose operands CBMC converts to the type of the result"
_NAME_RE = re.compile(r"(?<![\w$])__builtin_(?:add|sub|mul)_overflow(?![\w$])")


class _Range(NamedTuple):
    low: int
    high: int

    @classmethod
    def of(cls, kind: IntegerType) -> _Range:
        return cls(-(1 << kind.bits - 1), (1 << kind.bits - 1) - 1) if kind.signed else cls(0, (1 << kind.bits) - 1)

    def holds(self, other: _Range) -> bool:
        return self.low <= other.low and other.high <= self.high


def may_check_an_overflow(text: str) -> bool:
    return _NAME_RE.search(text) is not None


def _inner(node: dict) -> dict:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node


def _values(node: dict) -> _Range | None:
    if node["kind"] in LITERALS:
        return _Range(int(node["value"]), int(node["value"]))
    if node["kind"] == PARENTHESES:
        return _values(*children(node))
    kind = EXACT_INTEGERS.get(spelled_type(node.get("type")))
    if kind is None:
        return None
    own = _Range.of(kind)
    operand = _values(*children(node)) if node["kind"] in CASTS else None
    return operand if operand is not None and own.holds(operand) else own


def _typedefs(root: dict) -> dict[str, set[str]]:
    named: dict[str, set[str]] = {}
    for node in nodes(root):
        if node["kind"] == TYPEDEF_DECL:
            named.setdefault(node["name"], set()).add(spelled_type(node["type"]))
    return named


def _result_type(pointer: dict, typedefs: dict[str, set[str]]) -> IntegerType | None:
    target = _inner(pointer)
    if target.get("opcode") == ADDRESS_OF:
        return EXACT_INTEGERS.get(spelled_type(children(target)[0].get("type")))
    pointee = spelled_type(pointer.get("type")).removesuffix(POINTER_MARK).strip()
    [name, *others] = typedefs.get(pointee, {pointee})
    return None if others else EXACT_INTEGERS.get(name)


def _calls(root: dict) -> Iterator[tuple[dict, list[dict], dict]]:
    for node in nodes(root):
        if node["kind"] == CALL:
            called, *arguments = children(node)
            callee = _inner(called)
            if callee["kind"] == REFERENCE and _NAME_RE.fullmatch(callee["referencedDecl"].get("name") or ""):
                yield node, arguments, callee


def refuse_inexact_overflow_checks(root: dict, text: str) -> None:
    code = without_certain_literals(text.encode("utf-8").decode("latin-1"))
    spelled = {use.start(): use.group() for use in _NAME_RE.finditer(code)}
    if not spelled:
        return
    typedefs = _typedefs(root)
    for call, (*operands, pointer), callee in _calls(root):
        spelled.pop(source_offset(callee), None)
        result = _result_type(pointer, typedefs)
        for operand in operands:
            values = _values(operand)
            if result is None or values is None:
                raise RefusedCode(UNKNOWN_TYPES.format(call=shown_code(text, call)), source_offset(call))
            if not _Range.of(result).holds(values):
                shown = {"call": shown_code(text, call), "operand": shown_code(text, operand), "type": spelled_type(operand["type"])}
                raise RefusedCode(INEXACT.format(result=result.name, **shown), source_offset(call))
    for offset, name in spelled.items():
        raise RefusedCode(NOT_SHOWN.format(name=name), offset)
