from __future__ import annotations

import re
from itertools import chain
from typing import NamedTuple

from leanc.rules.loop_exits import JUMP_TO_THE_EXIT
from leanc.rules.loop_fronts import clause_end, statement_end, while_of_a_do_loop
from leanc.rules.loop_sites import Insertion, annotate, merged
from leanc.rules.unit_view import UnitView

__all__ = ["HarnessLoops", "loops_of_the_harness", "with_loops_that_run_once_as_blocks"]

FIRST_WRITE = "({ int lean_c_first = 0; }), "
BEFORE_A_BODY = f" if ({FIRST_WRITE}0) ; else "
ALWAYS = "1"
CLAUSE_END, DO, NOT_THERE = ";", "do", (-1, -1)
_LOOP_RE = re.compile(r"(?<![\w$])(for|while|do)(?![\w$])")
_NON_SPACE_RE = re.compile(r"\S")
_BLOCK_RE = re.compile(rf"\s*\{{({re.escape(JUMP_TO_THE_EXIT.removeprefix('{'))})?")
_NEVER_AGAIN_RE = re.compile(r"\s*(while)\s*(\([ \t]*0[ \t]*\))\s*;")
_LEAVES_THE_LOOP_RE = re.compile(r"(?<![\w$])(?:break|continue)(?![\w$])")

Insertions = tuple[tuple[int, str], ...]


def _as_a_block(view: UnitView, keyword: re.Match[str]) -> Insertions:
    block = _BLOCK_RE.match(view.code, keyword.end()) if keyword.group() == DO else None
    closing = None if block is None else view.pairs.get(view.code.index("{", block.start()))
    condition = None if closing is None else _NEVER_AGAIN_RE.match(view.code, closing + 1)
    if block is None or closing is None or condition is None:
        return ()
    if _LEAVES_THE_LOOP_RE.search(view.code[block.end() : closing].replace(JUMP_TO_THE_EXIT, "")):
        return ()
    left_out = [span for span in (keyword.span(), block.span(1), condition.span(1), condition.span(2)) if span != NOT_THERE]
    comments = chain.from_iterable(((start, "/*"), (end, "*/")) for start, end in left_out)
    return ((keyword.start(), "{ "), *comments, (condition.end(), " }"))


def with_loops_that_run_once_as_blocks(text: str) -> str:
    view = UnitView(text)
    keywords = (keyword for keyword in _LOOP_RE.finditer(view.code) if view.in_body(keyword.start()))
    return annotate(text, merged(Insertion(offset, insertion) for keyword in keywords for offset, insertion in _as_a_block(view, keyword)))


def _start(view: UnitView, keyword: re.Match[str]) -> tuple[int, str] | None:
    if keyword.group() == DO:
        return keyword.end(), BEFORE_A_BODY
    opening = view.call_open(keyword.end())
    closing = None if opening is None else view.pairs.get(opening)
    if opening is None or closing is None:
        return None
    if keyword.group() == "while":
        return opening + 1, FIRST_WRITE
    end_of_the_start = clause_end(view, opening + 1, closing)
    if end_of_the_start is None:
        return None
    condition = _NON_SPACE_RE.search(view.code, end_of_the_start + 1)
    is_empty = condition is not None and view.code[condition.start()] == CLAUSE_END
    return end_of_the_start + 1, f" {FIRST_WRITE}{ALWAYS if is_empty else ''}"


class HarnessLoops(NamedTuple):
    starts: Insertions = ()
    spans: tuple[tuple[int, int], ...] = ()


def loops_of_the_harness(view: UnitView, harness: str) -> HarnessLoops:
    keywords = (keyword for keyword in _LOOP_RE.finditer(view.code) if view.in_body(keyword.start()))
    in_the_harness = [keyword for keyword in keywords if (origin := view.origin(keyword.start())) is not None and origin.file == harness]
    blocks = {keyword: _as_a_block(view, keyword) for keyword in in_the_harness}
    loops = [keyword for keyword, block in blocks.items() if not block]
    starts = (*blocks.values(), [start for keyword in loops if (start := _start(view, keyword)) is not None])
    ends_of_do_loops = {while_of_a_do_loop(view, keyword.end()) for keyword in in_the_harness if keyword.group() == DO}
    ends = ((keyword.start(), statement_end(view, keyword.start())) for keyword in loops if keyword.start() not in ends_of_do_loops)
    return HarnessLoops(tuple(chain.from_iterable(starts)), tuple((start, end) for start, end in ends if end is not None))
