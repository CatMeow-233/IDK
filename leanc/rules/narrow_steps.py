from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_nodes import BINARY_OPERATOR, CASTS, PARENTHESES, STEPS, UNARY_OPERATOR, evaluated_nodes
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INT_BITS, IntegerType, Wrap, children, constant_of, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.enum_operands import enum_kinds
from leanc.rules.inserted_checks import taken_out

__all__ = ["narrow_steps"]

BLOCK, FOR, IF, DO, STATEMENT_EXPRESSION = "CompoundStmt", "ForStmt", "IfStmt", "DoStmt", "StmtExpr"
ENDS_WITH_ITS_BODY = frozenset({"WhileStmt", "SwitchStmt"})
HANDS_ON = CASTS | {PARENTHESES, "LabelStmt", "CaseStmt", "DefaultStmt", "AttributedStmt"}
CONDITIONAL, LOGICAL_OPERATORS = "ConditionalOperator", frozenset({"&&", "||"})
START_STEP_AND_BODY_OF_A_FOR = (0, 3, 4)
COMMA, WITHOUT_A_VALUE = ",", "ToVoid"
POINTER = "*"
STEP_BACK = {"++": "-", "--": "+"}


def _parts_nobody_reads(node: dict, *, is_read: bool) -> list[dict]:
    kind, parts = node["kind"], children(node)
    if kind == BLOCK or node.get("castKind") == WITHOUT_A_VALUE:
        return parts
    if kind == FOR:
        return [node["inner"][place] for place in START_STEP_AND_BODY_OF_A_FOR]
    if kind == IF:
        return parts[-2:] if node.get("hasElse") else parts[-1:]
    if kind == DO:
        return parts[:1]
    if kind in ENDS_WITH_ITS_BODY:
        return parts[-1:]
    is_a_list = kind == BINARY_OPERATOR and node["opcode"] == COMMA
    if is_read:
        return parts[:1] if is_a_list else []
    if is_a_list or kind == CONDITIONAL:
        return parts[-2:]
    return parts[-1:] if kind in HANDS_ON or node.get("opcode") in LOGICAL_OPERATORS else []


def _steps(code: EvaluatedCode) -> Iterator[tuple[dict, bool]]:
    alone: set[int] = set()
    values: set[int] = set()
    for node, _ in evaluated_nodes(code.root):
        is_read = id(node) not in alone - values
        alone |= {id(part) for part in _parts_nobody_reads(node, is_read=is_read)}
        if node["kind"] == STATEMENT_EXPRESSION:
            values |= {id(statement) for block in children(node) for statement in children(block)[-1:]}
        elif node["kind"] == UNARY_OPERATOR and node["opcode"] in STEPS:
            yield node, not is_read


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


def _type_of(code: EvaluatedCode, spelled: str) -> IntegerType | None:
    return code.integers.get(spelled) or (None if spelled.endswith(POINTER) else enum_kinds(code.root, code.text)(spelled))


def _width(code: EvaluatedCode, place: dict) -> int | None:
    member = without_parentheses(place).get("referencedMemberDecl")
    declared = (node for node in nodes(code.root) if node["kind"] == FIELD_DECL and node["id"] == member and node.get(BIT_FIELD_MARK))
    return next(map(constant_of, declared), None) if member is not None else None


def narrow_steps(code: EvaluatedCode) -> tuple[Wrap, ...]:
    text = code.text.encode("utf-8")
    kinds: dict[str, IntegerType | None] = {}
    wraps: list[Wrap] = []
    for node, is_alone in _steps(code):
        spelled = spelled_type(node.get("type"))
        kind = kinds[spelled] if spelled in kinds else kinds.setdefault(spelled, _type_of(code, spelled))
        if kind is None or not (kind.enum or (kind.signed and kind.bits < INT_BITS)):
            continue
        width, is_used = _width(code, *children(node)), bool(node.get("isPostfix")) and not is_alone
        is_narrow = kind.signed and kind.bits < INT_BITS and width in (None, kind.bits)
        aborts = kind.enum and width is not None and (not is_used or width == kind.bits)
        if is_narrow or aborts:
            wraps += _written_as_an_assignment(text, node, kind if is_used else None)
    return tuple(wraps)
