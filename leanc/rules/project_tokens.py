from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from leanc.rules.extended_floats import GCC_DOUBLE_LIMITS
from leanc.rules.number_literals import canonical_number
from leanc.rules.preprocessor import Origin, flagged_linemarker, linemarker

__all__ = [
    "ATTRIBUTE_WORDS",
    "Token",
    "TokenDifference",
    "canonical_tokens",
    "first_difference",
    "inline_bodies_clang_may_omit",
    "project_tokens",
    "tag_defined_twice",
    "with_iso_asserts",
    "with_one_assert_spelling",
]

ProjectFile = Callable[[str], str | None]

END_OF_DIRECTIVE = "<end of directive>"
END_OF_TEXT = "<end of the project text>"
NO_FILE = "<no file>"
SHOWN_TOKENS = 8
UNMATCHED = -1
ASSERT_FAIL = "__assert_fail"
ISO_ASSERT_START = "("
ISO_ASSERT_END = f'? (void) (0) : {ASSERT_FAIL} ("", "", 0, __extension__ __PRETTY_FUNCTION__))'
ASSERT_ARGUMENT_COUNT = 8
ASSERT_FUNCTION_ARGUMENT = [",", "__extension__", "__PRETTY_FUNCTION__"]
DOUBLE_CAST = ["(", "(", "double", ")"]
NARROWED_LIMIT_TOKENS = len(DOUBLE_CAST) + 2
STATIC = "static"
LINKAGE_WORDS = frozenset({STATIC, "extern"})
GROUPED_SPECIFIERS = frozenset({"__attribute__", "__attribute", "_Alignas", "__typeof__", "__typeof", "typeof"})
TAG_KEYWORDS = frozenset({"struct", "union", "enum"})
ATTRIBUTE_WORDS = frozenset({"__attribute__", "__attribute"})
OPENING_BRACES = frozenset({"{", "<%"})
NO_NAME = ""
INLINE_WORDS = frozenset({"inline", "__inline", "__inline__"})
DECLARATION_ENDS = frozenset({";", "{", "}", "#", END_OF_DIRECTIVE})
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


def project_tokens(preprocessed: str, project_file: ProjectFile, *, code_only: bool = False) -> list[Token]:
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
        skipped = (directive and code_only) or _DIAGNOSTIC_PRAGMA_RE.match(line) is not None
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


def tag_defined_twice(tokens: list[Token]) -> Token | None:
    texts = [*(token.text for token in tokens), END_OF_TEXT, END_OF_TEXT, END_OF_TEXT]
    matching = _matching_parentheses(texts)
    defined: set[str] = set()
    for at in (at for at, text in enumerate(texts) if text in TAG_KEYWORDS):
        at += 1
        while texts[at] in ATTRIBUTE_WORDS and matching[at + 1] > at:
            at = matching[at + 1] + 1
        if texts[at + 1] in OPENING_BRACES:
            if texts[at] in defined:
                return tokens[at]
            defined.add(texts[at])
    return None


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


class _AssertCall(NamedTuple):
    start: int
    condition_start: int
    condition_end: int
    end: int


class _Respelled(NamedTuple):
    start: int
    end: int
    spelling: str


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


def _assert_call(texts: list[str], matching: list[int], at: int) -> _AssertCall | None:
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
            return _AssertCall(start, condition_start, condition_end, end)
    return None


def _respelled_asserts(tokens: list[Token]) -> list[_Respelled]:
    texts = [token.text for token in tokens]
    failures = [index for index, text in enumerate(texts) if text == ASSERT_FAIL]
    matching = _matching_parentheses(texts) if failures else []
    calls = [_assert_call(texts, matching, at) for at in failures]
    if None in calls:
        return []
    starts = [_Respelled(call.start, call.condition_start, ISO_ASSERT_START) for call in calls]
    ends = [_Respelled(call.condition_end, call.end, ISO_ASSERT_END) for call in calls]
    outermost: list[_Respelled] = []
    for part in sorted(starts + ends):
        if not outermost or part.start >= outermost[-1].end:
            outermost.append(part)
    return outermost


def with_one_assert_spelling(tokens: list[Token]) -> list[Token]:
    kept: list[Token] = []
    position = 0
    for start, end, spelling in _respelled_asserts(tokens):
        kept += [*tokens[position:start], Token.spelled(spelling, tokens[start].origin)]
        position = end
    return kept + tokens[position:]


def with_iso_asserts(preprocessed: str, project_file: ProjectFile) -> str:
    tokens = project_tokens(preprocessed, project_file)
    pieces: list[str] = []
    position = 0
    for start, end, spelling in _respelled_asserts(tokens):
        pieces += [preprocessed[position : tokens[start].start], spelling]
        position = tokens[end - 1].start + len(tokens[end - 1].text)
    return "".join([*pieces, preprocessed[position:]])


def _narrowed_limit(tokens: list[Token], position: int) -> Token | None:
    window = tokens[position : position + NARROWED_LIMIT_TOKENS]
    if "".join(token.text for token in window) not in GCC_DOUBLE_LIMITS:
        return None
    literal = window[len(DOUBLE_CAST)]
    return Token(literal.text, literal.origin, canonical_number(literal.text.removesuffix("L")))


def canonical_tokens(tokens: list[Token]) -> list[Token]:
    asserted = with_one_assert_spelling(tokens)
    canonical: list[Token] = []
    position = 0
    while position < len(asserted):
        token = asserted[position]
        narrowed = _narrowed_limit(asserted, position)
        if narrowed is not None:
            canonical.append(narrowed)
            position += NARROWED_LIMIT_TOKENS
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


class _InlineFunction(NamedTuple):
    name: str
    linkage: frozenset[str]


class _Functions(NamedTuple):
    inline: list[_InlineFunction]
    used: set[str]


def _inline_function(declaration: list[str]) -> _InlineFunction:
    name = None
    linkage = set()
    depth = 0
    for before, text, after in zip([NO_NAME, *declaration], declaration, [*declaration[1:], NO_NAME]):
        if text == "(" and depth == 0 and name is None and before not in GROUPED_SPECIFIERS:
            name = before
        depth += (text == "(") - (text == ")")
        if (text, after, depth) == (")", "(", 0) and name is not None:
            name = NO_NAME
        if depth == 0 and text in LINKAGE_WORDS:
            linkage.add(text)
    return _InlineFunction(name or NO_NAME, frozenset(linkage))


def _read_functions(tokens: list[Token]) -> _Functions:
    inline: list[_InlineFunction] = []
    used: set[str] = set()
    declaration: list[str] = []
    depth = 0
    in_external_body = False
    for text in [*(token.text for token in tokens), ";"]:
        if text not in DECLARATION_ENDS:
            declaration.append(text)
            if depth > 0 and not in_external_body:
                used.add(text)
            continue
        found = None if INLINE_WORDS.isdisjoint(declaration) else _inline_function(declaration)
        if found is not None:
            inline.append(found)
        if depth == 0:
            in_external_body = found is not None and STATIC not in found.linkage
        depth += (text == "{") - (text == "}")
        declaration = []
    return _Functions(inline, used)


def inline_bodies_clang_may_omit(project: list[Token], unit: list[Token]) -> bool:
    inline, used = _read_functions(unit)
    used |= {NO_NAME, *(token.text for token in project)}
    return any(not function.linkage or (STATIC not in function.linkage and function.name in used) for function in inline)
