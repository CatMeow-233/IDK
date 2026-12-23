from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import NamedTuple

from leanc.rules.c_text import LITERAL, UNREADABLE_LIST, LineSpan, WordUse, group_spans

__all__ = ["typeof_uses"]

MAX_SHOWN_OPERAND = 60
RESERVED_PREFIX = "__"
WORDS_BEFORE_AN_EXPRESSION = frozenset({"__extension__", "__real__", "__imag__", "__real", "__imag"})
TYPE_KEEPING_OPERATORS = frozenset({"+", "-", "*", "/", "%", "&", "|", "^", "~", "<<", ">>", ".", "->"})
OPENING = frozenset({"(", "["})
CLOSING = frozenset({")", "]"})
TYPEOF, NAME = "typeof", "name"
OTHER_TYPE = (
    "a type that CBMC can read otherwise than clang: `{token}` in its operand is not one of the names, members, elements, casts, calls, "
    "constants and arithmetic operators whose types agree (CBMC gives a comparison the type _Bool and skips a promotion of ?:); "
    "name the type or an object of it"
)
_TYPEOF = r"(?<![\w$])(?:typeof|__typeof(?:__)?)(?=\s*\()"
_TYPEOF_RE = re.compile(_TYPEOF)
_TOKEN_RE = re.compile(
    rf"(?P<{TYPEOF}>{_TYPEOF})|(?P<{NAME}>(?:[^\W\d]|\$)[\w$]*)|(?P<constant>{LITERAL}|\.?\d(?:[eEpP][+-]|[\w.])*+)"
    r"|->|<<|>>|&&|\|\||\+\+|--|[-+*/%&|^<>=!]=|\S"
)


@dataclass
class _Site:
    start: int
    end: int = 0
    refused: str | None = None

    def refuse(self, token: str) -> None:
        self.refused = self.refused or token


class _Bracket(NamedTuple):
    typed_by: _Site | None
    operand_of: _Site | None = None


def _sites(code: str, start: int, end: int) -> list[_Site]:
    sites: list[_Site] = []
    brackets = [_Bracket(typed_by=None)]
    previous = kind = ""
    for token in _TOKEN_RE.finditer(code, start, end):
        text, site = token.group(), brackets[-1].typed_by
        if token.lastgroup == TYPEOF:
            sites.append(_Site(token.start()))
        elif text in OPENING and kind == TYPEOF:
            brackets.append(_Bracket(sites[-1], operand_of=sites[-1]))
        elif text in OPENING:
            holds_arguments = text == "[" or previous in CLOSING or (kind == NAME and previous not in WORDS_BEFORE_AN_EXPRESSION)
            brackets.append(_Bracket(None if holds_arguments else site))
            if site is not None and holds_arguments and previous.startswith(RESERVED_PREFIX):
                site.refuse(previous)
        elif text in CLOSING and len(brackets) > 1:
            operand_of = brackets.pop().operand_of
            if operand_of is not None:
                operand_of.end = token.end()
        elif site is not None and token.lastgroup is None and text not in TYPE_KEEPING_OPERATORS:
            site.refuse(text)
        previous, kind = text, token.lastgroup or ""
    return sites


def typeof_uses(code: str, unreadable: list[LineSpan]) -> Iterator[WordUse]:
    for head, end in group_spans(code, _TYPEOF_RE, unreadable):
        if end is None:
            yield WordUse(head.group(), UNREADABLE_LIST, head.start())
            continue
        for site in _sites(code, head.start(), end):
            if site.refused is not None:
                shown = " ".join(code[site.start : min(site.end, site.start + MAX_SHOWN_OPERAND)].split())
                yield WordUse(shown, OTHER_TYPE.format(token=site.refused), site.start)
