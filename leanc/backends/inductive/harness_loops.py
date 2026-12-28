from __future__ import annotations

import re
from itertools import chain

from leanc.rules.loop_exits import JUMP_TO_THE_EXIT
from leanc.rules.unit_view import UnitView

__all__ = ["starts_of_the_loops"]

FIRST_WRITE = "({ int lean_c_first = 0; }), "
BEFORE_A_BODY = f" if ({FIRST_WRITE}0) ; else "
ALWAYS = "1"
CLAUSE_END, NOT_THERE = ";", (-1, -1)
_LOOP_RE = re.compile(r"(?<![\w$])(for|while|do)(?![\w$])")
_NON_SPACE_RE = re.compile(r"\S")
_BLOCK_RE = re.compile(rf"\s*\{{({re.escape(JUMP_TO_THE_EXIT.removeprefix('{'))})?")
_NEVER_AGAIN_RE = re.compile(r"\s*(while)\s*(\([ \t]*0[ \t]*\))\s*;")
_LEAVES_THE_LOOP_RE = re.compile(r"(?<![\w$])(?:break|continue)(?![\w$])")


def _clause_end(view: UnitView, position: int, closing: int) -> int | None:
    while position < closing:
        if view.code[position] == CLAUSE_END:
            return position
        position = view.pairs.get(position, position) + 1
    return None


def _as_a_block(view: UnitView, keyword: re.Match[str]) -> tuple[tuple[int, str], ...]:
    block = _BLOCK_RE.match(view.code, keyword.end()) if keyword.group() == "do" else None
    closing = None if block is None else view.pairs.get(view.code.index("{", block.start()))
    condition = None if closing is None else _NEVER_AGAIN_RE.match(view.code, closing + 1)
    if block is None or closing is None or condition is None:
        return ()
    if _LEAVES_THE_LOOP_RE.search(view.code[block.end() : closing].replace(JUMP_TO_THE_EXIT, "")):
        return ()
    left_out = [span for span in (keyword.span(), block.span(1), condition.span(1), condition.span(2)) if span != NOT_THERE]
    comments = chain.from_iterable(((start, "/*"), (end, "*/")) for start, end in left_out)
    return ((keyword.start(), "{ "), *comments, (condition.end(), " }"))


def _start(view: UnitView, keyword: re.Match[str]) -> tuple[int, str] | None:
    if keyword.group() == "do":
        return keyword.end(), BEFORE_A_BODY
    opening = view.call_open(keyword.end())
    closing = None if opening is None else view.pairs.get(opening)
    if opening is None or closing is None:
        return None
    if keyword.group() == "while":
        return opening + 1, FIRST_WRITE
    end_of_the_start = _clause_end(view, opening + 1, closing)
    if end_of_the_start is None:
        return None
    condition = _NON_SPACE_RE.search(view.code, end_of_the_start + 1)
    is_empty = condition is not None and view.code[condition.start()] == CLAUSE_END
    return end_of_the_start + 1, f" {FIRST_WRITE}{ALWAYS if is_empty else ''}"


def starts_of_the_loops(view: UnitView, harness: str) -> tuple[tuple[int, str], ...]:
    keywords = (keyword for keyword in _LOOP_RE.finditer(view.code) if view.in_body(keyword.start()))
    in_the_harness = (keyword for keyword in keywords if (origin := view.origin(keyword.start())) is not None and origin.file == harness)
    starts = (_as_a_block(view, keyword) or (_start(view, keyword),) for keyword in in_the_harness)
    return tuple(chain.from_iterable(filter(None, start) for start in starts))
