from __future__ import annotations

import bisect
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from leanc.lang.c_lexer import CSource
from leanc.rules.definitions import function_definition_sites
from leanc.rules.preprocessor import Origin, origin_lines

__all__ = ["Body", "Reference", "Scope", "UnitView", "unclassified_reference"]

CALL_OPEN = "("
ARGUMENT_SEPARATOR = ","
BLOCK_OPEN = "{"
MEMBER_DOT = "."
MEMBER_ARROW = "->"
_NON_SPACE_RE = re.compile(r"\S")
_RECORD_HEAD_RE = re.compile(r"\b(?:struct|union)\b[\s\w]*$")


class Scope(str, Enum):
    BODY = "body"
    FILE = "file"
    RECORD = "record"
    UNKNOWN_BLOCK = "unknown_block"


@dataclass(frozen=True)
class Body:
    open: int
    close: int


@dataclass(frozen=True)
class Reference:
    name: str
    start: int
    end: int


class UnitView:
    def __init__(self, pp: str) -> None:
        self.source = CSource(pp)
        self.code = self.source.code_nodirectives
        self.pairs = self.source.pairs_nodirectives
        self.origins = origin_lines(pp)
        self.sites = function_definition_sites(self.source)
        self.bodies = sorted(
            (Body(site.body_open, self.pairs[site.body_open]) for site in self.sites if site.body_open in self.pairs),
            key=lambda body: body.open,
        )
        self._opens = [body.open for body in self.bodies]

    def origin(self, offset: int) -> Origin | None:
        index = self.source.line_of(offset) - 1
        return self.origins[index] if 0 <= index < len(self.origins) else None

    def where(self, offset: int) -> str:
        origin = self.origin(offset)
        return f"{origin.file}:{origin.line}" if origin else "?"

    def body_of(self, offset: int) -> Body | None:
        index = bisect.bisect_right(self._opens, offset) - 1
        if index >= 0 and self.bodies[index].open < offset < self.bodies[index].close:
            return self.bodies[index]
        return None

    def in_body(self, offset: int) -> bool:
        return self.body_of(offset) is not None

    def context_of(self, offset: int) -> Scope:
        if self.in_body(offset):
            return Scope.BODY
        enclosing = [
            opening
            for opening, closing in self.pairs.items()
            if self.code[opening] == BLOCK_OPEN and opening < offset < closing
        ]
        if not enclosing:
            return Scope.FILE
        if _RECORD_HEAD_RE.search(self.code, 0, max(enclosing)) is not None:
            return Scope.RECORD
        return Scope.UNKNOWN_BLOCK

    def is_member(self, offset: int) -> bool:
        position = offset
        while position > 0 and self.code[position - 1].isspace():
            position -= 1
        before = self.code[max(0, position - len(MEMBER_ARROW)) : position]
        return before.endswith(MEMBER_DOT) or before.endswith(MEMBER_ARROW)

    def call_open(self, end: int) -> int | None:
        token = _NON_SPACE_RE.search(self.code, end)
        if token is None or self.code[token.start()] != CALL_OPEN:
            return None
        return token.start()

    def call_close(self, end: int) -> int | None:
        opening = self.call_open(end)
        return None if opening is None else self.pairs.get(opening)

    def has_top_level_comma(self, opening: int, closing: int) -> bool:
        position = opening + 1
        while position < closing:
            if self.code[position] == ARGUMENT_SEPARATOR:
                return True
            position = self.pairs.get(position, position) + 1
        return False

    def references(self, names: Sequence[str]) -> list[Reference]:
        if not names:
            return []
        pattern = re.compile(r"(?<![\w$])(" + "|".join(re.escape(name) for name in names) + r")(?![\w$])")
        return [
            Reference(match.group(1), match.start(), match.end())
            for match in pattern.finditer(self.code)
            if not self.is_member(match.start())
        ]


def unclassified_reference(view: UnitView, reference: Reference) -> str:
    return (
        f"{view.where(reference.start)}: {reference.name} appears inside a block that is neither a recognised function "
        "body nor a struct or union member list (K&R definition, function returning a function pointer, initializer)"
    )
