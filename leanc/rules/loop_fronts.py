from __future__ import annotations

import re
from collections.abc import Collection, Sequence

from leanc.lang.c_expr import AssignsTarget, Member, Name, ObjectUpto, ObjectWhole
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.loop_sites import Insertion, MatchedLoop
from leanc.rules.preprocessor import Origin
from leanc.rules.unit_view import UnitView

__all__ = [
    "BEHIND_A_LOOP", "IN_FRONT_OF_A_LOOP", "clause_end", "in_front_of_a_contracted_loop", "is_run_by_another_loop", "places_of_do_loops",
    "statement_end", "tests_for_bit_fields", "while_of_a_do_loop", "written_conditions",
]

FRONT, ANY, ALL = (f"{INSERTED_PREFIX}{name}" for name in ("front", "any", "all"))
IN_FRONT_OF_A_LOOP, BEHIND_A_LOOP = "{ __CPROVER_assume(1); ", " __CPROVER_assume(1); }"
ON_A_PATH_OF_ITS_OWN, END_OF_THE_PATH = f"{{ int {FRONT}; if ({FRONT}) {{ ", "__CPROVER_assume(0); } "
ALL_OF_IT = f"*(struct {{{{ __typeof__({{place}}) {ALL}; }}}} *)&({{place}})"
PLACE = f"if (&({{place}})) {ALL_OF_IT} = {ALL_OF_IT}; "
RANGE = f"{{{{ char {ANY}[{{size}}]; if (({{pointer}}) && ({{size}})) __CPROVER_array_replace((char *)({{pointer}}), {ANY}); }}}} "
OBJECT = "if ({pointer}) __CPROVER_havoc_object((void *)({pointer})); "
HAS_AN_ADDRESS = "(void)sizeof(&({place})); "
FOR, IF, DO, CLAUSE_END, BLOCK_OPEN = "for", "if", "do", ";", "{"
WITH_A_HEADER = frozenset({FOR, IF, "while", "switch"})
DIRECTIVE, ALWAYS = "#", " 1"
_TOKEN_RE = re.compile(r"[\w$]+|\S")
_LABEL_RE = re.compile(r"(?:case\b[^:;{}]*|[\w$]+)\s*:")
_ELSE_RE = re.compile(r"\s*else(?![\w$])")
_DO_RE = re.compile(r"(?<![\w$])do(?![\w$])")
_DECLARED_BY_THE_START_RE = re.compile(r"\s*(?:[\w$]+[\s*]+)+([\w$]+)\s*=(?!=)")
_LOOP_WHILE_RE = re.compile(r"\s*(while)(?![\w$])")


def clause_end(view: UnitView, position: int, closing: int) -> int | None:
    while position < closing:
        if view.code[position] == CLAUSE_END:
            return position
        position = view.pairs.get(position, position) + 1
    return None


def _behind_the_clause(view: UnitView, position: int) -> int | None:
    end = clause_end(view, position, len(view.code))
    return None if end is None else end + 1


def _behind_the_header(view: UnitView, word: re.Match[str]) -> int | None:
    closing = view.call_close(word.end())
    end = None if closing is None else statement_end(view, closing + 1)
    otherwise = _ELSE_RE.match(view.code, end) if end is not None and word.group() == IF else None
    return end if otherwise is None else statement_end(view, otherwise.end())


def while_of_a_do_loop(view: UnitView, behind_the_do: int) -> int | None:
    body = statement_end(view, behind_the_do)
    keyword = None if body is None else _LOOP_WHILE_RE.match(view.code, body)
    return None if keyword is None else keyword.start(1)


def statement_end(view: UnitView, position: int) -> int | None:
    word = _TOKEN_RE.search(view.code, position)
    if word is None:
        return None
    if word.group() == BLOCK_OPEN:
        closing = view.pairs.get(word.start())
        return None if closing is None else closing + 1
    if word.group() in WITH_A_HEADER:
        return _behind_the_header(view, word)
    if word.group() == DO:
        condition = while_of_a_do_loop(view, word.end())
        return None if condition is None else _behind_the_clause(view, condition)
    label = _LABEL_RE.match(view.code, word.start())
    return _behind_the_clause(view, word.start()) if label is None else statement_end(view, label.end())


def places_of_do_loops(view: UnitView) -> set[Origin]:
    loops = (word for word in _DO_RE.finditer(view.code) if view.in_body(word.start()))
    ends = ((word.start(), while_of_a_do_loop(view, word.end())) for word in loops)
    return {place for loop in ends for offset in loop if offset is not None and (place := view.origin(offset)) is not None}


def _compared(entry: AssignsTarget) -> str:
    if isinstance(entry, ObjectWhole):
        return OBJECT.format(pointer=entry.pointer.render())
    if isinstance(entry, ObjectUpto):
        return RANGE.format(pointer=entry.pointer.render(), size=entry.size.render())
    return PLACE.format(place=entry.render())


def _start_of_a_for_loop(view: UnitView, item: MatchedLoop) -> tuple[int, int] | None:
    site = item.site
    opening = view.call_open(site.start + len(site.keyword)) if site.keyword == FOR else None
    end = None if opening is None else clause_end(view, opening + 1, site.header_close)
    return None if opening is None or end is None else (opening + 1, end + 1)


def _text_of_the_start(view: UnitView, item: MatchedLoop) -> str:
    start = _start_of_a_for_loop(view, item)
    lines = [] if start is None else view.source.text[slice(*start)].splitlines()
    return " ".join([*(line for line in lines if not line.lstrip().startswith(DIRECTIVE)), ""])


def written_conditions(view: UnitView, loops: Sequence[MatchedLoop]) -> list[Insertion]:
    ends = [start[1] for item in loops if (start := _start_of_a_for_loop(view, item)) is not None]
    return [Insertion(end, ALWAYS) for end in ends if _TOKEN_RE.search(view.code, end).group() == CLAUSE_END]


def in_front_of_a_contracted_loop(view: UnitView, item: MatchedLoop) -> str:
    start = _text_of_the_start(view, item)
    declared = _DECLARED_BY_THE_START_RE.match(start)
    entries = "".join(_compared(entry) for entry in item.contract.assigns if declared is None or entry != Name(declared[1]))
    return f"{ON_A_PATH_OF_ITS_OWN}{start}{entries}{END_OF_THE_PATH}"


def tests_for_bit_fields(item: MatchedLoop) -> str:
    return "".join(HAS_AN_ADDRESS.format(place=entry.render()) for entry in item.contract.assigns if isinstance(entry, Member))


def is_run_by_another_loop(view: UnitView, item: MatchedLoop, loops: Sequence[MatchedLoop], run_by_loops: Collection[str]) -> bool:
    body = view.body_of(item.site.start)
    functions = [site.name for site in view.sites if body is not None and site.body_open == body.open]
    return any(other.site.is_around(item.site) for other in loops) or not functions or functions[0] in run_by_loops
