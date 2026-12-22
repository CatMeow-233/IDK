from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import NamedTuple

from leanc.lang.c_identifiers import C_KEYWORDS

__all__ = [
    "DIRECTIVE_LINE_RE",
    "FLOAT_CONSTANT",
    "LITERAL",
    "LITERAL_RE",
    "WORD_RE",
    "AttributeSpan",
    "attribute_spans",
    "blanked",
    "group_end",
    "names_declared_with",
    "without_certain_literals",
]

LITERAL = r'"(?:[^"\\\n]|\\.)*"' r"|'(?:[^'\\\n]|\\.)*'"
LITERAL_RE = re.compile(LITERAL)
FLOAT_CONSTANT = (
    r"(?<![\w.])(?:(?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+"
    r"|0[xX](?:[0-9a-fA-F]+\.?[0-9a-fA-F]*|\.[0-9a-fA-F]+)[pP][+-]?\d+)"
)
WORD_RE = re.compile(r"(?<![\w$])[A-Za-z_]\w*(?![\w$])")
DIRECTIVE_LINE_RE = re.compile(r"(^[^\S\n]*#[^\n]*)\n", re.MULTILINE)
TRIGRAPH_START = "??"
LINE_BREAK = "\n"
UNREADABLE = "unreadable"
_QUOTE_RE = re.compile(r"[\"']")
_ATTRIBUTE_HEAD_RE = re.compile(r"(?<![\w$])__attribute(?:__)?(?![\w$])")
_GROUP_OPEN_RE = re.compile(r"\s*\(")
_GROUP_TOKEN_RE = re.compile(rf"{LITERAL}|[()]|(?P<{UNREADABLE}>[\"'])")
_DECLARATION_END_RE = re.compile(r"[;{}]")
_DECLARATION_TOKEN_RE = re.compile(r"[A-Za-z_]\w*|\S")
_DECLARATOR_FOLLOWERS = frozenset({"(", "[", ",", "=", ":", "", "__attribute__", "__asm__"})
_NOT_DECLARED = C_KEYWORDS | {"__attribute__", "__asm__", "__extension__", "__typeof", "__typeof__"}


class AttributeSpan(NamedTuple):
    head: re.Match[str]
    end: int | None


def blanked(found: re.Match[str]) -> str:
    return " " * len(found.group())


def _masked(literal: re.Match[str]) -> str:
    spelling = literal.group()
    return spelling[0] + " " * (len(spelling) - 2) + spelling[-1]


def _has_certain_literal_ends(line: str) -> bool:
    return TRIGRAPH_START not in line and _QUOTE_RE.search(LITERAL_RE.sub("", line)) is None


def without_certain_literals(text: str) -> str:
    return LINE_BREAK.join(
        LITERAL_RE.sub(_masked, line) if _has_certain_literal_ends(line) else line for line in text.split(LINE_BREAK)
    )


def group_end(code: str, start: int) -> int | None:
    if _GROUP_OPEN_RE.match(code, start) is None:
        return None
    depth = 0
    for token in _GROUP_TOKEN_RE.finditer(code, start):
        if token.lastgroup == UNREADABLE:
            return None
        depth += (token.group() == "(") - (token.group() == ")")
        if depth == 0:
            return token.end()
    return None


def _on_certain_lines(code: str, start: int, end: int) -> bool:
    line_end = code.find(LINE_BREAK, end)
    lines = code[code.rfind(LINE_BREAK, 0, start) + 1 : len(code) if line_end < 0 else line_end]
    return all(map(_has_certain_literal_ends, lines.split(LINE_BREAK)))


def attribute_spans(code: str) -> Iterator[AttributeSpan]:
    covered = 0
    for head in _ATTRIBUTE_HEAD_RE.finditer(code):
        if head.start() < covered:
            continue
        end = group_end(code, head.end())
        if end is None or not _on_certain_lines(code, head.start(), end):
            yield AttributeSpan(head, None)
            return
        yield AttributeSpan(head, end)
        covered = end


def _declared_names(declaration: str) -> Iterator[str]:
    tokens = [*_DECLARATION_TOKEN_RE.findall(declaration), ""]
    depth = 0
    for index, token in enumerate(tokens[:-1]):
        depth += (token == "(") - (token == ")")
        points_to_a_function = tokens[max(0, index - 2) : index] == ["(", "*"]
        if points_to_a_function or (depth == 0 and tokens[index + 1] in _DECLARATOR_FOLLOWERS):
            yield token


def names_declared_with(system_text: str, uses_the_type: Callable[[str], bool]) -> frozenset[str]:
    return frozenset(
        name
        for declaration in _DECLARATION_END_RE.split(DIRECTIVE_LINE_RE.sub(r"\1;", system_text))
        if uses_the_type(declaration)
        for name in _declared_names(declaration)
        if name.isidentifier() and name not in _NOT_DECLARED
    )
