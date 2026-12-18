from __future__ import annotations

import re
from collections.abc import Iterator

__all__ = ["TAG_KEYWORDS", "spelled_tags"]

TAG_KEYWORDS = frozenset({"struct", "union", "enum"})
ARGUMENT_OPENER = "("
ATTRIBUTE_OPENER = "["
GROUP_OPENERS = frozenset({ARGUMENT_OPENER, ATTRIBUTE_OPENER})
GROUP_CLOSERS = frozenset({")", "]"})
SKIPPED_TOKENS = frozenset({"directive", "literal"})
_TOKEN_RE = re.compile(
    r"(?P<directive>^[ \t\f\v]*#[^\n]*$)"
    r"""|(?P<literal>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
    r"|(?P<word>[A-Za-z_]\w*)|(?P<other>\S)",
    re.MULTILINE,
)
_WORD_RE = re.compile(r"[A-Za-z_]\w*")


def _tokens(preprocessed: str) -> list[str]:
    return [found.group() for found in _TOKEN_RE.finditer(preprocessed) if found.lastgroup not in SKIPPED_TOKENS]


def _after_group(tokens: list[str], position: int) -> int:
    depth = 0
    while position < len(tokens):
        if tokens[position] in GROUP_OPENERS:
            depth += 1
        elif tokens[position] in GROUP_CLOSERS:
            depth -= 1
        position += 1
        if depth <= 0:
            break
    return position


def _words_after_keyword(tokens: list[str], position: int) -> Iterator[str]:
    while position < len(tokens):
        token = tokens[position]
        if token == ATTRIBUTE_OPENER:
            position = _after_group(tokens, position)
        elif _WORD_RE.fullmatch(token) is None:
            return
        else:
            yield token
            position += 1
            if position == len(tokens) or tokens[position] != ARGUMENT_OPENER:
                return
            position = _after_group(tokens, position)


def spelled_tags(preprocessed: str) -> frozenset[tuple[str, str]]:
    tokens = _tokens(preprocessed)
    return frozenset(
        (token, word)
        for position, token in enumerate(tokens)
        if token in TAG_KEYWORDS
        for word in _words_after_keyword(tokens, position + 1)
    )
