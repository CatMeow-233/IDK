from __future__ import annotations

from collections.abc import Iterator

from leanc.rules.clang_tree import RefusedCode, children, source_offset

__all__ = ["CONTINUE", "JUMP_OF_ANOTHER_LOOP", "jumps_in_loop_headers", "refuse_jumps_in_loop_headers"]

DO, FOR, WHILE, SWITCH = "DoStmt", "ForStmt", "WhileStmt", "SwitchStmt"
BREAK, CONTINUE = "BreakStmt", "ContinueStmt"
EVERY_JUMP, NO_JUMP = frozenset({BREAK, CONTINUE}), frozenset()
JUMP_OF_ANOTHER_LOOP = (
    "this `break` or `continue` stands in the condition or step of a loop: clang ends or continues that loop, the verifier the loop around "
    "it; write the jump in the body of the loop"
)


def _misread_in_the_parts(node: dict, misread: frozenset[str]) -> list[tuple[dict, frozenset[str]]]:
    kind, parts = node["kind"], children(node)
    if kind == DO:
        body, condition = parts
        return [(body, NO_JUMP), (condition, EVERY_JUMP)]
    if kind == SWITCH:
        return [*((part, misread) for part in parts[:-1]), (parts[-1], misread - {BREAK})]
    if kind in (FOR, WHILE):
        start = node["inner"][0] if kind == FOR else None
        return [*((part, misread if part is start else EVERY_JUMP) for part in parts[:-1]), (parts[-1], NO_JUMP)]
    return [(part, misread) for part in parts]


def jumps_in_loop_headers(root: dict) -> Iterator[dict]:
    pending = [(root, NO_JUMP)]
    while pending:
        node, misread = pending.pop()
        if node["kind"] in misread:
            yield node
        pending.extend(reversed(_misread_in_the_parts(node, misread)))


def refuse_jumps_in_loop_headers(root: dict) -> None:
    for jump in jumps_in_loop_headers(root):
        raise RefusedCode(JUMP_OF_ANOTHER_LOOP, source_offset(jump))
