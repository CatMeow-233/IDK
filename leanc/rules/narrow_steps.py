from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_nodes import STEPS, UNARY_OPERATOR, evaluated_nodes
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INT_BITS, IntegerType, Wrap, children, constant_of, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.enum_operands import enum_kinds
from leanc.rules.inserted_checks import taken_out

__all__ = ["narrow_steps"]

BLOCK, FOR, STATEMENT_EXPRESSION = "CompoundStmt", "ForStmt", "StmtExpr"
STEP_OF_A_FOR = 3
STEP_BACK = {"++": "-", "--": "+"}


def _steps(code: EvaluatedCode) -> Iterator[tuple[dict, bool]]:
    alone: set[int] = set()
    values: set[int] = set()
    for node, _ in evaluated_nodes(code.root):
        if node["kind"] == BLOCK:
            alone |= {id(statement) for statement in children(node)}
        elif node["kind"] == FOR:
            alone.add(id(node["inner"][STEP_OF_A_FOR]))
        elif node["kind"] == STATEMENT_EXPRESSION:
            values |= {id(statement) for block in children(node) for statement in children(block)[-1:]}
        elif node["kind"] == UNARY_OPERATOR and node["opcode"] in STEPS:
            yield node, id(node) in alone - values


def _written_as_an_assignment(code: bytes, node: dict, value: IntegerType | None) -> tuple[Wrap, ...]:
    [place] = children(node)
    begin, end, step = source_offset(node), end_offset(node), node["opcode"]
    assigned = f" {step[0]}= 1"
    gap = (end_offset(place), end) if node.get("isPostfix") else (begin, source_offset(place))
    removed = taken_out(code, *gap, step)
    if removed is None:
        return ()
    if value is not None:
        return removed, Wrap(begin, end, f"(({value.name})((", f"{assigned}) {STEP_BACK[step]} 1))")
    return removed, Wrap(begin, end, "(", f"{assigned})")


def narrow_steps(code: EvaluatedCode) -> tuple[Wrap, ...]:
    text, enums = code.text.encode("utf-8"), enum_kinds(code.root, code.text)
    widths = {node["id"]: constant_of(node) for node in nodes(code.root) if node["kind"] == FIELD_DECL and node.get(BIT_FIELD_MARK)}
    wraps: list[Wrap] = []
    for node, is_alone in _steps(code):
        spelled = spelled_type(node.get("type"))
        kind = code.integers.get(spelled) or enums(spelled)
        width = widths.get(without_parentheses(*children(node)).get("referencedMemberDecl"))
        if kind is None:
            continue
        is_used = bool(node.get("isPostfix")) and not is_alone
        is_narrow = kind.signed and kind.bits < INT_BITS and width in (None, kind.bits)
        aborts = kind.enum and width is not None and (not is_used or width == kind.bits)
        if is_narrow or aborts:
            wraps += _written_as_an_assignment(text, node, kind if is_used else None)
    return tuple(wraps)
