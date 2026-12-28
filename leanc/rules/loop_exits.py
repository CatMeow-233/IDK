from __future__ import annotations

from leanc.rules.clang_tree import Wrap, children, nodes, source_offset

__all__ = ["JUMP_TO_THE_EXIT", "loop_exits"]

DO = "DoStmt"
BEHIND_THE_BODY = b"while"
JUMP_TO_THE_EXIT = "{ if (0) break; "


def loop_exits(root: dict, text: str) -> tuple[Wrap, ...]:
    data = text.encode("utf-8")
    loops = (children(node) for node in nodes(root) if node["kind"] == DO)
    return tuple(
        Wrap(source_offset(body), data.rfind(BEHIND_THE_BODY, 0, source_offset(condition)), JUMP_TO_THE_EXIT, "} ") for body, condition in loops
    )
