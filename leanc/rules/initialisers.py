from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum

from leanc.rules.c_text import LITERAL
from leanc.rules.clang_tree import RefusedCode, children, end_offset, has_source, nodes, shown_code, source_offset

__all__ = ["MISREAD", "may_initialise_differently", "refuse_misread_initialisers"]

INITIALISER_LIST = "InitListExpr"
INITIALISED_MEMBER_OF_A_UNION = "field"
OPEN, SEPARATOR, QUOTE = "{", ",", '"'
ZERO = "0"
DIGRAPHS = {"<%": "{ ", "%>": " }", "<:": "[ ", ":>": " ]"}
MISREAD = (
    "CBMC does not set the values of `{code}` as clang does, because a union in it shares its braces with other values or a later "
    "value replaces a part of a string; name each element once and give each union, and the array or structure in it, braces of its "
    "own with one member, for example `.u = {{.a = {{1, 2}}}}`"
)
_UNION_OR_DESIGNATOR_RE = re.compile(r"(?<![\w$])union(?![\w$])|[{,]\s*[.\[]")
_INITIALISED_RE = re.compile(r"=\s*\{")
_OPENED_RE, _CLOSED_RE = re.compile(r"\)\s*\{"), re.compile(r"\}|\(\s*\{")
_LIST_TOKEN_RE = re.compile(rf"{LITERAL}|(?P<open>[({{[])|(?P<close>[)}}\]])|,")


class _Place(Enum):
    OUTSIDE = "outside a union"
    UNION = "member of a union"
    WITHIN = "part of a member of a union"


@dataclass(frozen=True)
class _Value:
    offset: int
    place: _Place


def _without_digraphs(text: str) -> str:
    for digraph, meaning in DIGRAPHS.items():
        text = text.replace(digraph, meaning)
    return text


def _holds_a_compound_literal(statement: str) -> bool:
    opened = _OPENED_RE.search(statement)
    return opened is not None and _CLOSED_RE.search(statement, opened.end()) is not None


def may_initialise_differently(code: str) -> bool:
    plain = _without_digraphs(code)
    if _UNION_OR_DESIGNATOR_RE.search(plain) is None:
        return False
    return _INITIALISED_RE.search(plain) is not None or any(map(_holds_a_compound_literal, plain.split(";")))


def _place_in(node: dict, around: _Place = _Place.OUTSIDE) -> _Place:
    if around is not _Place.OUTSIDE:
        return _Place.WITHIN
    return _Place.UNION if INITIALISED_MEMBER_OF_A_UNION in node else _Place.OUTSIDE


@dataclass(frozen=True)
class _Text:
    code: str

    def is_braced(self, node: dict) -> bool:
        return self.code.startswith(OPEN, source_offset(node))

    def has_no_designator(self, value: _Value) -> bool:
        before = value.offset - 1
        while self.code[before].isspace():
            before -= 1
        return self.code[before] in (OPEN, SEPARATOR)

    def values(self, node: dict, place: _Place) -> Iterator[_Value]:
        for child in filter(has_source, children(node)):
            if child["kind"] == INITIALISER_LIST and not self.is_braced(child):
                yield from self.values(child, _place_in(child, place))
            else:
                yield _Value(source_offset(child), place)

    def written_values(self, node: dict) -> list[str]:
        inside = self.code[source_offset(node) + len(OPEN) : end_offset(node)]
        depth, start = 1, 0
        written: list[str] = []
        for token in _LIST_TOKEN_RE.finditer(inside):
            depth += (token["open"] is not None) - (token["close"] is not None)
            if depth == 0 or (depth == 1 and token.group() == SEPARATOR):
                written.append(inside[start : token.start()].strip())
                start = token.end()
        return [value for value in written if value]

    def is_misread(self, node: dict) -> bool:
        place = _place_in(node)
        values = sorted(set(self.values(node, place)), key=lambda value: value.offset)
        written = self.written_values(node)
        without_a_union = place is _Place.OUTSIDE and all(value.place is place for value in values)
        if without_a_union and not any(QUOTE in value for value in written):
            return False
        if len(written) != len({value.offset for value in values}):
            return True
        loose = [self.has_no_designator(value) for value in values]
        spread = any(value.place is _Place.WITHIN and alone for value, alone in zip(values, loose)) and written != [ZERO]
        continued = any(value.place is not _Place.OUTSIDE and following and not alone for value, alone, following in zip(values, loose, loose[1:]))
        return spread or continued


def refuse_misread_initialisers(root: dict, text: str) -> None:
    source = _Text(_without_digraphs(text.encode("utf-8").decode("latin-1")))
    for node in nodes(root):
        if node.get("kind") == INITIALISER_LIST and has_source(node) and source.is_braced(node) and source.is_misread(node):
            raise RefusedCode(MISREAD.format(code=shown_code(text, node)))
