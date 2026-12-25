from __future__ import annotations

import re

from leanc.rules.clang_nodes import (
    ADDRESS_OF, DEREFERENCE, LOAD, MEMBER, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED, follows_a_pointer, nodes, parts_of_the_object,
)
from leanc.rules.clang_tree import CASTS, PARENTHESES, Wrap, children, end_offset, source_offset
from leanc.rules.memory_places import INLINE_ASSEMBLY
from leanc.rules.object_lifetimes import statement_end

__all__ = ["LEFT_OUT_BY_CBMC", "assembly_checks"]

LEFT_OUT_BY_CBMC = "the program runs an assembly statement, and CBMC leaves out what it does"
TEXTS_THAT_CHANGE_NOTHING = frozenset({"", "nop", "pause", "rep nop", "mfence", "lfence", "sfence"})
ONLY_NAMES_A_PLACE = CASTS | {REFERENCE, PARENTHESES, MEMBER, SUBSCRIPT, UNEVALUATED, "IntegerLiteral"}
_PIECE = r'"(?:[^"\\\n]|\\[nt])*"'
_KEPT_VALUE = r'(?:\[\w+\]\s*)?"\+[gmoqrvx,]+"\s*\(\s*\w+\s*\)'
_STATEMENT_RE = re.compile(
    rf"(?:asm|__asm|__asm__)\s*(?:(?:volatile|__volatile|__volatile__|inline|__inline|__inline__)\s*)*\(\s*((?:{_PIECE}\s*)+)"
    rf"(?:\)|:\s*(?:[:)]|{_KEPT_VALUE}\s*(?:,\s*{_KEPT_VALUE}\s*)*(?:\)|:\s*[:)])))"
)
_PIECE_RE = re.compile(_PIECE)
_BETWEEN_INSTRUCTIONS_RE = re.compile(r"(?:[\s;]|\\[nt])+")


def _does_more_than_name_a_place(part: dict) -> bool:
    if part["kind"] == UNARY_OPERATOR:
        return part["opcode"] not in (ADDRESS_OF, DEREFERENCE)
    if part.get("castKind") == LOAD:
        return any(place["kind"] == SUBSCRIPT or follows_a_pointer(place) for place in parts_of_the_object(children(part)[0]))
    return part["kind"] not in ONLY_NAMES_A_PLACE


def _changes_nothing(statement: dict, written: str) -> bool:
    found = _STATEMENT_RE.match(written)
    if found is None:
        return False
    text = "".join(piece[1:-1] for piece in _PIECE_RE.findall(found[1]))
    instructions = _BETWEEN_INSTRUCTIONS_RE.sub(" ", text).strip()
    parts = (part for operand in children(statement) for part in nodes(operand))
    return instructions in TEXTS_THAT_CHANGE_NOTHING and not any(map(_does_more_than_name_a_place, parts))


def assembly_checks(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    statements = (node for node in nodes(root) if node["kind"].endswith(INLINE_ASSEMBLY))
    left_out = [node for node in statements if not _changes_nothing(node, data[source_offset(node) : end_offset(node)].decode("utf-8"))]
    opening = f'{{ __CPROVER_assert(0, "{LEFT_OUT_BY_CBMC}"); '
    return tuple(Wrap(source_offset(node), statement_end(node, data), opening, " }") for node in left_out)
