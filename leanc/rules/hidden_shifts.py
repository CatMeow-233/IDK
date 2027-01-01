from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from leanc.rules.c_text import LITERAL

__all__ = ["shifts_in_operand_enums"]

ENUM = "enum"
OPENING, CLOSING, SHIFT = "opening", "closing", "shift"
STATEMENT_EXPRESSION = "statements"
_TOKEN_RE = re.compile(
    rf"{LITERAL}|(?<![\w$])(?P<{ENUM}>enum)(?![\w$])|(?P<{SHIFT}><<|>>)|(?P<{STATEMENT_EXPRESSION}>\((?=\s*(?:\{{|<%)))"
    rf"|(?P<{OPENING}>[(\[{{]|<[:%])|(?P<{CLOSING}>[)\]}}]|[:%]>)|;"
)
BODY_START = frozenset({"{", "<%"})


class _Bracket(NamedTuple):
    in_operand: bool = False
    in_operand_enum: bool = False


def shifts_in_operand_enums(code: str) -> Iterator[int]:
    if ENUM not in code or ("<<" not in code and ">>" not in code):
        return
    brackets = [_Bracket()]
    enum_heads: list[bool] = [False]
    for token in _TOKEN_RE.finditer(code):
        kind, text, around = token.lastgroup, token.group(), brackets[-1]
        if kind == ENUM:
            enum_heads[-1] = True
        elif kind == SHIFT and around.in_operand_enum:
            yield token.start()
        elif kind == STATEMENT_EXPRESSION:
            brackets.append(_Bracket())
            enum_heads.append(False)
        elif kind == OPENING:
            is_enum_body = around.in_operand and enum_heads[-1] and text in BODY_START
            brackets.append(_Bracket(around.in_operand or text == "(", around.in_operand_enum or is_enum_body))
            enum_heads.append(False)
        elif kind == CLOSING and len(brackets) > 1:
            brackets.pop()
            enum_heads.pop()
        elif text == ";":
            enum_heads[-1] = False
