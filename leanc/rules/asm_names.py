from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Collection
from typing import NamedTuple

__all__ = ["OtherName", "names_bound_differently"]

OPENING, CLOSING = "(", ")"
ATTRIBUTE_WORDS = frozenset({"__attribute__", "__attribute"})
_LABEL_RE = re.compile(r'\b(?:__asm__|__asm|asm)\s*\(\s*((?:"[^"\n]*"\s*)+)\)')
_PIECE_RE = re.compile(r'"([^"\n]*)"')
_WORD_RE = re.compile(r"[\w$]*")


class OtherName(NamedTuple):
    name: str
    by_clang: str
    by_cbmc: str


def _start_of_the_list(text: str, end: int) -> int:
    depth = 0
    for at in range(end, -1, -1):
        depth += (text[at] == CLOSING) - (text[at] == OPENING)
        if depth == 0:
            return at
    return 0


def _declared_name(text: str, label_start: int) -> str:
    last = label_start - 1
    while last > 0 and (text[last].isspace() or text[last] == CLOSING):
        last = _start_of_the_list(text, last) - 1
    first = last
    while first >= 0 and _WORD_RE.fullmatch(text[first]):
        first -= 1
    word = text[first + 1 : last + 1]
    return _declared_name(text, first + 1) if word in ATTRIBUTE_WORDS else word


def _labels(text: str) -> dict[str, frozenset[str]]:
    labels: dict[str, set[str]] = defaultdict(set)
    for found in _LABEL_RE.finditer(text):
        labels[_declared_name(text, found.start())].add("".join(_PIECE_RE.findall(found[1])))
    return {name: frozenset(given) for name, given in labels.items()}


def names_bound_differently(by_clang: str, by_cbmc: str, used: Collection[str]) -> OtherName | None:
    clang, cbmc = _labels(by_clang), _labels(by_cbmc)
    for name in sorted((clang.keys() | cbmc.keys()).intersection(used)):
        if clang.get(name) != cbmc.get(name):
            return OtherName(name, *(", ".join(sorted(labels.get(name, {name}))) for labels in (clang, cbmc)))
    return None
