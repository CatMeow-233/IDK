from __future__ import annotations

import re

__all__ = ["without_comments"]

_COMMENT_OR_LITERAL_START_RE = re.compile(r"/\*|//|[\"']")
_BLOCK_COMMENT_OPEN = "/*"
_BLOCK_COMMENT_CLOSE = "*/"
_LINE_COMMENT_OPEN = "//"
_ESCAPE = "\\"
_NEWLINE = "\n"
_NOT_NEWLINE_RE = re.compile(r"[^\n]")


def _blanked(text: str) -> str:
    return _NOT_NEWLINE_RE.sub(" ", text)


def _literal_end(text: str, start: int) -> int:
    quote = text[start]
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == _ESCAPE and index + 1 < len(text) and text[index + 1] != _NEWLINE:
            index += 2
            continue
        if char == quote:
            return index + 1
        if char == _NEWLINE:
            return index
        index += 1
    return len(text)


def _comment_end(text: str, start: int, opener: str) -> int:
    if opener == _BLOCK_COMMENT_OPEN:
        close = text.find(_BLOCK_COMMENT_CLOSE, start + len(opener))
        return len(text) if close < 0 else close + len(_BLOCK_COMMENT_CLOSE)
    newline = text.find(_NEWLINE, start)
    return len(text) if newline < 0 else newline


def without_comments(text: str) -> str:
    pieces: list[str] = []
    position = 0
    while (found := _COMMENT_OR_LITERAL_START_RE.search(text, position)) is not None:
        start, opener = found.start(), found.group()
        pieces.append(text[position:start])
        if opener in (_BLOCK_COMMENT_OPEN, _LINE_COMMENT_OPEN):
            end = _comment_end(text, start, opener)
            pieces.append(_blanked(text[start:end]))
        else:
            end = _literal_end(text, start)
            pieces.append(text[start:end])
        position = end
    pieces.append(text[position:])
    return "".join(pieces)
