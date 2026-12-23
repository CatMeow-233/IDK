from __future__ import annotations

import re
from bisect import bisect_left
from collections.abc import Callable, Iterable, Iterator
from typing import NamedTuple

from leanc.lang.c_identifiers import C_KEYWORDS

__all__ = [
    "FLOAT_CONSTANT",
    "LITERAL",
    "LITERAL_RE",
    "WORD_RE",
    "ATTRIBUTE_HEAD_RE",
    "UNREADABLE_LIST",
    "GroupSpan",
    "LineSpan",
    "WordUse",
    "blanked",
    "group_spans",
    "has_uncertain_literal_ends",
    "is_directive",
    "lines_where",
    "names_declared_with",
    "without_certain_literals",
    "without_directives",
    "without_groups",
]

LITERAL = r'"(?:[^"\\\n]|\\.)*"' r"|'(?:[^'\\\n]|\\.)*'"
LITERAL_RE = re.compile(LITERAL)
FLOAT_CONSTANT = (
    r"(?<![\w.])(?:(?:\d++\.\d*+|\.\d++)(?:[eE][+-]?\d++)?|\d++[eE][+-]?\d++"
    r"|0[xX](?:[0-9a-fA-F]++\.?[0-9a-fA-F]*+|\.[0-9a-fA-F]++)[pP][+-]?\d++)"
)
WORD_RE = re.compile(r"(?<![\w$])[A-Za-z_]\w*(?![\w$])")
TRIGRAPH_START = "??"
LINE_BREAK = "\n"
DIRECTIVE_MARK = "#"
UNREADABLE = "unreadable"
UNREADABLE_LIST = (
    "followed by a list whose end is not certain (it has none, or it reaches a line with a directive, '??' or an "
    "unpaired quote), so the list cannot be checked"
)
_LITERAL_OR_OPEN_QUOTE_RE = re.compile(rf"{LITERAL}|(?P<{UNREADABLE}>[\"'])")
ATTRIBUTE_HEAD_RE = re.compile(r"(?<![\w$])__attribute(?:__)?(?![\w$])")
_GROUP_OPEN_RE = re.compile(r"\s*\(")
_GROUP_TOKEN_RE = re.compile(rf"{LITERAL}|[()]|(?P<{UNREADABLE}>[\"'])")
_DECLARATION_END_RE = re.compile(r"[;{}]")
_TYPEDEF_RE = re.compile(r"\btypedef\b")
_RECORD_HEAD_RE = re.compile(r"\b(?:struct|union)(?:\s+([A-Za-z_]\w*))?\s*$")
_DECLARATION_TOKEN_RE = re.compile(r"[A-Za-z_]\w*|\S")
_DECLARATOR_FOLLOWERS = frozenset({"(", "[", ",", "=", ":", "", "__attribute__", "__asm__"})
_NOT_DECLARED = C_KEYWORDS | {"__attribute__", "__asm__", "__extension__", "__typeof", "__typeof__"}


class GroupSpan(NamedTuple):
    head: re.Match[str]
    end: int | None


class LineSpan(NamedTuple):
    start: int
    end: int


class WordUse(NamedTuple):
    word: str
    what: str
    offset: int


class _Scope(NamedTuple):
    tag: str | None
    is_body: bool


class _Declaration(NamedTuple):
    text: str
    scope: _Scope

    def names_a_type(self) -> bool:
        return self.scope.tag is not None or _TYPEDEF_RE.search(self.text) is not None


def blanked(found: re.Match[str]) -> str:
    return " " * len(found.group())


def _masked(literal: re.Match[str]) -> str:
    spelling = literal.group()
    return spelling[0] + " " * (len(spelling) - 2) + spelling[-1]


def has_uncertain_literal_ends(line: str) -> bool:
    return TRIGRAPH_START in line or any(found.lastgroup for found in _LITERAL_OR_OPEN_QUOTE_RE.finditer(line))


def is_directive(line: str) -> bool:
    return line.lstrip().startswith(DIRECTIVE_MARK)


def without_certain_literals(text: str) -> str:
    return LINE_BREAK.join(
        line if has_uncertain_literal_ends(line) else LITERAL_RE.sub(_masked, line) for line in text.split(LINE_BREAK)
    )


def without_directives(text: str) -> str:
    return LINE_BREAK.join(" " * len(line) if is_directive(line) else line for line in text.split(LINE_BREAK))


def lines_where(text: str, holds: Callable[[str], bool]) -> list[LineSpan]:
    found: list[LineSpan] = []
    start = 0
    for line in text.split(LINE_BREAK):
        end = start + len(line)
        if holds(line):
            found.append(LineSpan(start, end))
        start = end + len(LINE_BREAK)
    return found


def _touches(lines: list[LineSpan], start: int, end: int) -> bool:
    index = bisect_left(lines, start, key=lambda line: line.end)
    return index < len(lines) and lines[index].start < end


def _group_end(code: str, start: int) -> int | None:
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


def group_spans(code: str, heads: re.Pattern[str], unreadable: list[LineSpan]) -> Iterator[GroupSpan]:
    covered = 0
    for head in heads.finditer(code):
        if head.start() < covered:
            continue
        end = _group_end(code, head.end())
        if end is None or _touches(unreadable, head.start(), end):
            yield GroupSpan(head, None)
            return
        yield GroupSpan(head, end)
        covered = end


def without_groups(code: str, groups: Iterable[GroupSpan]) -> str:
    kept: list[str] = []
    covered = 0
    for head, end in groups:
        if end is None:
            break
        kept += [code[covered : head.start()], " " * (end - head.start())]
        covered = end
    return "".join([*kept, code[covered:]])


def _declared_names(declaration: str) -> Iterator[str]:
    plain = without_groups(declaration, group_spans(declaration, ATTRIBUTE_HEAD_RE, []))
    tokens = [*_DECLARATION_TOKEN_RE.findall(plain), ""]
    depth = 0
    for index, token in enumerate(tokens[:-1]):
        depth += (token == "(") - (token == ")")
        points_to_a_function = tokens[max(0, index - 2) : index] == ["(", "*"]
        if points_to_a_function or (depth == 0 and tokens[index + 1] in _DECLARATOR_FOLLOWERS):
            if token.isidentifier() and token not in _NOT_DECLARED:
                yield token


def _declarations(system_text: str) -> Iterator[_Declaration]:
    scopes = [_Scope(tag=None, is_body=False)]
    start = 0
    for end in _DECLARATION_END_RE.finditer(system_text):
        text = system_text[start : end.start()]
        start = end.end()
        yield _Declaration(text, scopes[-1])
        if end.group() == "{":
            record = _RECORD_HEAD_RE.search(text)
            scopes.append(_Scope(record and record.group(1), is_body=record is None))
        elif end.group() == "}" and len(scopes) > 1:
            scopes.pop()


def _listed_names(declarations: Iterable[_Declaration]) -> set[str]:
    return {
        name
        for text, scope in declarations
        for name in (_declared_names(text) if scope.tag is None else [scope.tag])
    }


def names_declared_with(system_text: str, uses_the_type: Callable[[str], bool]) -> frozenset[str]:
    declarations = list(_declarations(system_text))
    words = [frozenset(WORD_RE.findall(declaration.text)) for declaration in declarations]
    names: set[str] = set()
    types: set[str] = set()
    found = [declaration for declaration in declarations if uses_the_type(declaration.text)]
    while found:
        names |= _listed_names(found)
        new_types = _listed_names(filter(_Declaration.names_a_type, found)) - types
        types |= new_types
        found = [item for item, used in zip(declarations, words) if not (item.scope.is_body or used.isdisjoint(new_types))]
    return frozenset(names)
