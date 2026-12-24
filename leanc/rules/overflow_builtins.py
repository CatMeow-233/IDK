from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.c_text import without_certain_literals
from leanc.rules.clang_nodes import ADDRESS_OF, CALL, REFERENCE
from leanc.rules.clang_tree import (
    CASTS,
    PARENTHESES,
    IntegerType,
    RefusedCode,
    as_written,
    children,
    nodes,
    shown_code,
    source_offset,
    spelled_type,
    typedefs_of,
)

__all__ = ["refuse_inexact_overflow_checks"]

LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral"})
POINTER_MARK = "*"
INEXACT = (
    "CBMC converts both operands of `{call}` to {result} before it computes, the build computes with their exact values, and {result} "
    "does not hold every value of `{operand}`, which has the type {type}; check its range and cast it to {result}, or use a wider result"
)
UNKNOWN_TYPES = "Lean C cannot tell the integer types of `{call}`, whose operands CBMC converts to the type of the result before it computes"
NOT_SHOWN = "clang's syntax tree does not show every use of {name}, whose operands CBMC converts to the type of the result"
_NAME_RE = re.compile(r"(?<![\w$])__builtin_(?:add|sub|mul)_overflow(?![\w$])")


def _holds(values: range, others: range) -> bool:
    return values.start <= others.start and others.stop <= values.stop


def _inner(node: dict) -> dict:
    while node["kind"] in CASTS or node["kind"] == PARENTHESES:
        [node] = children(node)
    return node


def _values(node: dict, integers: dict[str, IntegerType]) -> range | None:
    if node["kind"] in LITERALS:
        return range(int(node["value"]), int(node["value"]) + 1)
    if node["kind"] == PARENTHESES:
        return _values(*children(node), integers)
    kind = integers.get(spelled_type(node.get("type")))
    if kind is None:
        return None
    operand = _values(*children(node), integers) if node["kind"] in CASTS else None
    return operand if operand is not None and _holds(kind.values, operand) else kind.values


def _result_type(pointer: dict, typedefs: dict[str, set[str]], integers: dict[str, IntegerType]) -> IntegerType | None:
    target = as_written(pointer)
    if target.get("opcode") == ADDRESS_OF:
        return integers.get(spelled_type(children(target)[0].get("type")))
    pointee = spelled_type(pointer.get("type")).removesuffix(POINTER_MARK).strip()
    [name, *others] = typedefs.get(pointee, {pointee})
    return None if others else integers.get(name)


def _calls(root: dict) -> Iterator[tuple[dict, list[dict], dict]]:
    for node in nodes(root):
        if node["kind"] == CALL:
            called, *arguments = children(node)
            callee = _inner(called)
            if callee["kind"] == REFERENCE and _NAME_RE.fullmatch(callee["referencedDecl"].get("name") or ""):
                yield node, arguments, callee


def refuse_inexact_overflow_checks(root: dict, text: str, integers: dict[str, IntegerType]) -> None:
    code = without_certain_literals(text.encode("utf-8").decode("latin-1"))
    spelled = {use.start(): use.group() for use in _NAME_RE.finditer(code)}
    if not spelled:
        return
    typedefs = typedefs_of(root)
    for call, (*operands, pointer), callee in _calls(root):
        spelled.pop(source_offset(callee), None)
        result = _result_type(pointer, typedefs, integers)
        for operand in operands:
            values = _values(operand, integers)
            if result is None or values is None:
                raise RefusedCode(UNKNOWN_TYPES.format(call=shown_code(text, call)), source_offset(call))
            if not _holds(result.values, values):
                shown = {"call": shown_code(text, call), "operand": shown_code(text, operand), "type": spelled_type(operand["type"])}
                raise RefusedCode(INEXACT.format(result=result.name, **shown), source_offset(call))
    for offset, name in spelled.items():
        raise RefusedCode(NOT_SHOWN.format(name=name), offset)
