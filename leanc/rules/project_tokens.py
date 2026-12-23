from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from leanc.rules.include_trace import DIRECTIVE_TRACE_SUFFIX
from leanc.rules.number_literals import canonical_number, double_of_long_double
from leanc.rules.preprocessor import Origin, flagged_linemarker, linemarker

__all__ = [
    "Token",
    "TokenDifference",
    "canonical_tokens",
    "first_difference",
    "names_external_inline",
    "names_sanitizer_exemption",
    "project_tokens",
    "with_one_assert_spelling",
]

ProjectFile = Callable[[str], str | None]

END_OF_DIRECTIVE = "<end of directive>"
END_OF_TEXT = "<end of the project text>"
NO_FILE = "<no file>"
SHOWN_TOKENS = 8
UNMATCHED = -1
ASSERT_FAIL = "__assert_fail"
CANONICAL_ASSERT = "<assert>"
ASSERT_ARGUMENT_COUNT = 8
ASSERT_FUNCTION_ARGUMENT = [",", "__extension__", "__PRETTY_FUNCTION__"]
DOUBLE_CAST = ["(", "(", "double", ")"]
STATIC = "static"
INLINE_WORDS = frozenset({"inline", "__inline", "__inline__"})
SANITIZER_EXEMPTION = "no_sanitize"
_WORD = r"A-Za-z0-9_$\x80-\U0010ffff"
_LITERAL_PREFIX = r"(?:u8|[LuU])?R?"
_TOKEN_RE = re.compile(
    rf'{_LITERAL_PREFIX}"(?:[^"\\]|\\.)*"'
    rf"|{_LITERAL_PREFIX}'(?:[^'\\]|\\.)*'"
    rf"|{_LITERAL_PREFIX}[\"'].*"
    rf"|\.?[0-9](?:[eEpP][+-]|[.{_WORD}])*"
    rf"|[{_WORD}]+"
    r"|\.\.\.|<<=|>>=|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=|\#\#|//|/\*|<:|:>|<%|%>|%:|::"
    r"|\S",
    re.ASCII,
)
_DIRECTIVE_RE = re.compile(r"\s*#", re.ASCII)
_DIAGNOSTIC_PRAGMA_RE = re.compile(r"#pragma (?:clang|GCC) diagnostic\b", re.ASCII)
_RAW_STRING_START_RE = re.compile(r"(?:u8|[LuU])?R\"")
_NUMBER_START_RE = re.compile(r"\.?[0-9]")
_LINE_NUMBER_RE = re.compile(r"[0-9]+")


class Token(NamedTuple):
    text: str
    origin: Origin
    meaning: str
    start: int = 0

    @classmethod
    def spelled(cls, text: str, origin: Origin, start: int = 0) -> Token:
        return cls(text, origin, text, start)


@dataclass(frozen=True)
class TokenDifference:
    origin: Origin
    by_clang: str
    by_verifier: str


def project_tokens(
    preprocessed: str, project_file: ProjectFile, *, directive_lines: bool, code_only: bool = False
) -> list[Token]:
    tokens: list[Token] = []
    current: str | None = NO_FILE
    number = 0
    start = 0
    for line in preprocessed.split("\n"):
        at, start = start, start + len(line) + 1
        marker = linemarker(line) if flagged_linemarker(line) is not None else None
        if marker is not None:
            current, number = project_file(marker.file), marker.line
            continue
        directive = _DIRECTIVE_RE.match(line) is not None
        traced = directive_lines and directive and line.endswith(DIRECTIVE_TRACE_SUFFIX)
        skipped = traced or (directive and code_only) or _DIAGNOSTIC_PRAGMA_RE.match(line) is not None
        if current is not None and not skipped:
            origin = Origin(current, number)
            tokens += [Token.spelled(found.group(), origin, at + found.start()) for found in _TOKEN_RE.finditer(line)]
            if directive:
                tokens.append(Token.spelled(END_OF_DIRECTIVE, origin))
        number += 1
    return tokens


def _matching_parentheses(texts: Sequence[str]) -> list[int]:
    matching = [UNMATCHED] * len(texts)
    opened: list[int] = []
    for index, text in enumerate(texts):
        if text == "(":
            opened.append(index)
        elif text == ")" and opened:
            matching[index] = opened.pop()
            matching[matching[index]] = index
    return matching


class _AssertForm(NamedTuple):
    head: Callable[[list[str]], list[str]]
    joint: list[str]
    tail: list[str]


def _strict_head(condition: list[str]) -> list[str]:
    return ["("]


def _gnu_head(condition: list[str]) -> list[str]:
    unevaluated = ["(", "(", "void", ")", "sizeof", "(", *condition, "?", "1", ":", "0", ")", ","]
    return [*unevaluated, "__extension__", "(", "{", "if"]


GLIBC_ASSERT_FORMS = (
    _AssertForm(_strict_head, ["?", "(", "void", ")", "(", "0", ")", ":"], [")"]),
    _AssertForm(_gnu_head, [";", "else"], [";", "}", ")", ")"]),
)


@dataclass(frozen=True)
class _AssertCall:
    start: int
    condition_start: int
    condition_end: int
    condition_text: Token
    end: int


def _is_failure_call(failure: list[str]) -> bool:
    arguments = failure[2:-1]
    return (
        len(arguments) == ASSERT_ARGUMENT_COUNT
        and arguments[0].startswith('"')
        and arguments[1:4:2] == [",", ","]
        and arguments[2].startswith('"')
        and _LINE_NUMBER_RE.fullmatch(arguments[4]) is not None
        and arguments[5:] == ASSERT_FUNCTION_ARGUMENT
    )


def _assert_call(tokens: list[Token], texts: list[str], matching: list[int], at: int) -> _AssertCall | None:
    failure_end = matching[at + 1] + 1 if at + 1 < len(texts) else 0
    failure = texts[at:failure_end]
    if not _is_failure_call(failure):
        return None
    for head, joint, tail in GLIBC_ASSERT_FORMS:
        condition_end = at - len(joint)
        condition_start = matching[condition_end - 1] if condition_end > 0 else UNMATCHED
        if not UNMATCHED < condition_start < condition_end:
            continue
        condition = texts[condition_start:condition_end]
        spelled = [*head(condition), *condition, *joint, *failure, *tail]
        end = failure_end + len(tail)
        start = end - len(spelled)
        if start >= 0 and texts[start:end] == spelled:
            return _AssertCall(start, condition_start, condition_end, tokens[at + 2], end)
    return None


def with_one_assert_spelling(tokens: list[Token]) -> list[Token]:
    texts = [token.text for token in tokens]
    failures = [index for index, text in enumerate(texts) if text == ASSERT_FAIL]
    if not failures:
        return tokens
    matching = _matching_parentheses(texts)
    calls = [_assert_call(tokens, texts, matching, at) for at in failures]
    if None in calls:
        return tokens
    starts = {call.start: call for call in calls if call is not None}
    condition_ends = {call.condition_end: call for call in calls if call is not None}
    kept: list[Token] = []
    position = 0
    while position < len(tokens):
        if position in starts:
            kept.append(Token.spelled(CANONICAL_ASSERT, tokens[position].origin))
            position = starts[position].condition_start
        elif position in condition_ends:
            kept.append(condition_ends[position].condition_text)
            position = condition_ends[position].end
        else:
            kept.append(tokens[position])
            position += 1
    return kept


def _narrowed_long_double(tokens: list[Token], position: int) -> Token | None:
    window = tokens[position : position + len(DOUBLE_CAST) + 2]
    texts = [token.text for token in window]
    if texts[: len(DOUBLE_CAST)] != DOUBLE_CAST or texts[-1] != ")" or len(texts) != len(DOUBLE_CAST) + 2:
        return None
    literal = window[len(DOUBLE_CAST)]
    double = double_of_long_double(literal.text)
    return None if double is None else Token(literal.text, literal.origin, double)


def canonical_tokens(tokens: list[Token]) -> list[Token]:
    asserted = with_one_assert_spelling(tokens)
    canonical: list[Token] = []
    position = 0
    while position < len(asserted):
        token = asserted[position]
        narrowed = _narrowed_long_double(asserted, position)
        if narrowed is not None:
            canonical.append(narrowed)
            position += len(DOUBLE_CAST) + 2
            continue
        number = _NUMBER_START_RE.match(token.text) is not None
        canonical.append(Token(token.text, token.origin, canonical_number(token.text)) if number else token)
        position += 1
    return canonical


def _shown(tokens: list[Token], index: int) -> str:
    return " ".join(token.text for token in tokens[index : index + SHOWN_TOKENS]) or END_OF_TEXT


def _difference(clang: list[Token], verifier: list[Token]) -> TokenDifference | None:
    shared = min(len(clang), len(verifier))
    index = next(
        (at for at in range(shared) if clang[at].meaning != verifier[at].meaning or _RAW_STRING_START_RE.match(clang[at].text)),
        shared,
    )
    if index == len(clang) == len(verifier):
        return None
    origin = (clang if index < len(clang) else verifier)[index].origin
    return TokenDifference(origin, _shown(clang, index), _shown(verifier, index))


def first_difference(clang: list[Token], verifier: list[Token]) -> TokenDifference | None:
    if _difference(clang, verifier) is None:
        return None
    return _difference(canonical_tokens(clang), canonical_tokens(verifier))


def names_external_inline(tokens: list[Token]) -> bool:
    texts = ["", *(token.text for token in tokens), ""]
    return any(
        text in INLINE_WORDS and STATIC not in (texts[at - 1], texts[at + 1]) for at, text in enumerate(texts)
    )


def names_sanitizer_exemption(tokens: list[Token]) -> bool:
    return any(SANITIZER_EXEMPTION in token.text for token in tokens)
