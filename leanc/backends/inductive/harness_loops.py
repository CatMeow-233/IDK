from __future__ import annotations

import re

from leanc.rules.unit_view import UnitView

__all__ = ["starts_of_the_loops"]

FIRST_WRITE = "({ int lean_c_first = 0; }), "
BEFORE_A_BODY = f" if ({FIRST_WRITE}0) ; else "
ALWAYS = "1"
CLAUSE_END = ";"
_LOOP_RE = re.compile(r"(?<![\w$])(for|while|do)(?![\w$])")
_NON_SPACE_RE = re.compile(r"\S")


def _clause_end(view: UnitView, position: int, closing: int) -> int | None:
    while position < closing:
        if view.code[position] == CLAUSE_END:
            return position
        position = view.pairs.get(position, position) + 1
    return None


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
    return tuple(start for keyword in in_the_harness if (start := _start(view, keyword)) is not None)
