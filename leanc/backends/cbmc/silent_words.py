from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from leanc.backends.cbmc.execution import TOOL, ToolProblem
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.status import Outcome
from leanc.lang.c_lexer import CSource
from leanc.rules.preprocessor import Origin, origin_lines

__all__ = [
    "ATTRIBUTE_NAME_WORDS",
    "CBMC_DROPPED_WORDS",
    "CBMC_SILENT_WORDS",
    "CBMC_STORAGE_WORDS",
    "MAX_LISTED_WORDS",
    "SILENT_WORD_IN_TEXT",
    "SILENT_WORD_RULE_ID",
    "WordSite",
    "silent_word_problem",
    "silent_word_sites",
]

CBMC_DROPPED_WORDS = frozenset(
    {
        "__aligned",
        "__aligned__",
        "__cdecl__",
        "__clrcall",
        "__w64",
        "_cdecl",
        "_fastcall",
        "_stdcall",
    }
)
CBMC_STORAGE_WORDS = frozenset({"__CPROVER_thread_local"})
CBMC_SILENT_WORDS = CBMC_DROPPED_WORDS | CBMC_STORAGE_WORDS
ATTRIBUTE_NAME_WORDS = frozenset({"__aligned", "__aligned__"})
ATTRIBUTE_NAME_PREDECESSORS = ("(", ",")
ATTRIBUTE_HEAD_WINDOW = 64
CALL_OPEN = "("
SILENT_WORD_RULE_ID = "cbmc-silent-word"
MAX_LISTED_WORDS = 5
SILENT_WORD_IN_TEXT = (
    "which clang compiles as a plain name and CBMC reads as one of its own keywords without a message: CBMC leaves "
    "a field, variable or parameter of such a name out of the program it analyses, and a typedef named "
    "__CPROVER_thread_local turns each declaration that uses it into an int, so CBMC would analyse another program "
    "than the compiled one; rename it; no verdict is possible"
)
IDENTIFIER_CHARACTER = "[A-Za-z0-9_$]"
_CLOSING_BRACKETS = ")]}"
_OPENING_BRACKETS = "([{"


def _whole_word(words: frozenset[str]) -> re.Pattern[str]:
    longest_first = sorted(words, key=lambda word: (-len(word), word))
    return re.compile(rf"(?<!{IDENTIFIER_CHARACTER})(?:{'|'.join(longest_first)})(?!{IDENTIFIER_CHARACTER})")


_SILENT_WORD_RE = _whole_word(CBMC_SILENT_WORDS)
_ATTRIBUTE_NAME_WORD_RE = _whole_word(ATTRIBUTE_NAME_WORDS)
_ATTRIBUTE_HEAD_RE = re.compile(rf"(?<!{IDENTIFIER_CHARACTER})__attribute(?:__)?\s*\(\s*$")


@dataclass(frozen=True)
class WordSite:
    word: str
    origin: Origin | None


def _enclosing_open(code: str, opening_of: Mapping[int, int], offset: int) -> int | None:
    position = offset - 1
    while position >= 0:
        char = code[position]
        if char in _CLOSING_BRACKETS and position in opening_of:
            position = opening_of[position] - 1
            continue
        if char in _OPENING_BRACKETS:
            return position
        position -= 1
    return None


def _previous_code_char(code: str, offset: int) -> str | None:
    position = offset - 1
    while position >= 0 and code[position].isspace():
        position -= 1
    return code[position] if position >= 0 else None


def _names_an_attribute(code: str, opening_of: Mapping[int, int], offset: int) -> bool:
    if _previous_code_char(code, offset) not in ATTRIBUTE_NAME_PREDECESSORS:
        return False
    inner = _enclosing_open(code, opening_of, offset)
    if inner is None or code[inner] != CALL_OPEN:
        return False
    return _ATTRIBUTE_HEAD_RE.search(code, max(0, inner - ATTRIBUTE_HEAD_WINDOW), inner) is not None


def _attribute_names_by_line(text: str) -> Counter[tuple[int, str]]:
    source = CSource(text)
    code = source.code_nodirectives
    opening_of = {closing: opening for opening, closing in source.pairs_nodirectives.items()}
    named: Counter[tuple[int, str]] = Counter()
    for match in _ATTRIBUTE_NAME_WORD_RE.finditer(code):
        if _names_an_attribute(code, opening_of, match.start()):
            named[(source.line_of(match.start()), match.group())] += 1
    return named


def silent_word_sites(text: str) -> list[WordSite]:
    found = list(_SILENT_WORD_RE.finditer(text))
    if not found:
        return []
    names_an_attribute = any(match.group() in ATTRIBUTE_NAME_WORDS for match in found)
    attribute_names = _attribute_names_by_line(text) if names_an_attribute else Counter()
    origins = origin_lines(text)
    sites = []
    for match in found:
        line = text.count("\n", 0, match.start()) + 1
        if attribute_names[(line, match.group())] > 0:
            attribute_names[(line, match.group())] -= 1
            continue
        sites.append(WordSite(match.group(), origins[line - 1]))
    return sites


def _location(source: str, site: WordSite) -> Location:
    return Location(file=source) if site.origin is None else Location(file=site.origin.file, line=site.origin.line)


def silent_word_problem(what: str, source: str, text: str) -> ToolProblem | None:
    sites = silent_word_sites(text)
    if not sites:
        return None
    located = [(_location(source, site), site.word) for site in sites]
    shown = ", ".join(f"{word} ({location.short()})" for location, word in located[:MAX_LISTED_WORDS])
    more = f" (+{len(located) - MAX_LISTED_WORDS} more)" if len(located) > MAX_LISTED_WORDS else ""
    summary = f"{what} holds {shown}{more}, {SILENT_WORD_IN_TEXT}"
    return ToolProblem(
        Outcome.ERROR,
        summary,
        [
            Diagnostic(tool=TOOL, rule_id=SILENT_WORD_RULE_ID, severity="error", message=summary, location=location)
            for location, _word in located
        ],
    )
