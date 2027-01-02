from __future__ import annotations

import re

from leanc.lang.clang_ast import ASM_LABEL_KIND, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, DEREFERENCE, LOAD, MEMBER, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, follows_a_pointer, nodes, parts_of_the_object,
)
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, children, end_offset, source_offset
from leanc.rules.constant_values import FLOAT_TO_INTEGER
from leanc.rules.memory_places import INLINE_ASSEMBLY
from leanc.rules.object_lifetimes import statement_end

__all__ = ["LEFT_OUT_BY_CBMC", "assembly_checks"]

LEFT_OUT_BY_CBMC = "the program runs an assembly statement, and CBMC leaves out what it does"
ONLY_NAMES_A_PLACE = CASTS | {PARENTHESES, MEMBER, SUBSCRIPT, UNEVALUATED, "IntegerLiteral"}
_PIECE = r'"(?:[^"\\\n]|\\[nt])*"'
_KEPT_VALUE = r'(?:\[\w+\]\s*)?"\+[gmoqrvx,]+"\s*\(\s*\w+\s*\)'
_STATEMENT_RE = re.compile(
    rf"(?:asm|__asm|__asm__)\s*(?:(?:volatile|__volatile|__volatile__|inline|__inline|__inline__)\s*)*\(\s*((?:{_PIECE}\s*)+)"
    rf"(?:\)|:\s*(?:[:)]|{_KEPT_VALUE}\s*(?:,\s*{_KEPT_VALUE}\s*)*(?:\)|:\s*[:)])))"
)
_PIECE_RE = re.compile(_PIECE)
_BETWEEN = r"(?:[ ;]|\\[nt])+"
_CHANGES_NOTHING_RE = re.compile(rf"(?:{_BETWEEN})?(?:(?:(?:rep{_BETWEEN})?nop|pause|[lms]fence)(?:{_BETWEEN}|$))*")


def _registers(root: dict) -> frozenset[str]:
    variables = (node for node in nodes(root) if node["kind"] == VAR_DECL)
    return frozenset(node["id"] for node in variables if any(part["kind"] == ASM_LABEL_KIND for part in children(node)))


def _does_more_than_name_a_place(part: dict, registers: frozenset[str]) -> bool:
    if part["kind"] == REFERENCE:
        return part["referencedDecl"]["id"] in registers
    if part["kind"] == UNARY_OPERATOR:
        return part["opcode"] not in (ADDRESS_OF, DEREFERENCE)
    if part.get("castKind") == LOAD:
        return any(place["kind"] == SUBSCRIPT or follows_a_pointer(place) for place in parts_of_the_object(children(part)[0]))
    return part["kind"] not in ONLY_NAMES_A_PLACE or part.get("castKind") == FLOAT_TO_INTEGER


def _changes_nothing(statement: dict, written: str, registers: frozenset[str]) -> bool:
    found = _STATEMENT_RE.match(written)
    if found is None:
        return False
    text = "".join(piece[1:-1] for piece in _PIECE_RE.findall(found[1]))
    parts = (part for operand in children(statement) for part in nodes(operand))
    return _CHANGES_NOTHING_RE.fullmatch(text) is not None and not any(_does_more_than_name_a_place(part, registers) for part in parts)


def assembly_checks(root: dict, text: str) -> tuple[Wrap, ...]:
    data, registers = text.encode("utf-8"), _registers(root)

    def changes_nothing(node: dict) -> bool:
        return _changes_nothing(node, data[source_offset(node) : end_offset(node)].decode("utf-8"), registers)

    left_out = [node for node in nodes(root) if node["kind"].endswith(INLINE_ASSEMBLY) and not changes_nothing(node)]
    opening = f'{{ __CPROVER_assert(0, "{LEFT_OUT_BY_CBMC}"); '
    return tuple(Wrap(source_offset(node), statement_end(node, data), opening, " }") for node in left_out)
