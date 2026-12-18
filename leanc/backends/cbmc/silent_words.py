from __future__ import annotations

import re
import string
from dataclasses import dataclass

from leanc.backends.cbmc.execution import TOOL, ToolProblem
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.status import Outcome
from leanc.rules.preprocessor import Origin, origin_lines

__all__ = [
    "ATTRIBUTE_HEAD_WINDOW",
    "ATTRIBUTE_LINE_WINDOW",
    "ATTRIBUTE_LIST_CHARACTERS",
    "ATTRIBUTE_LIST_WINDOW",
    "ATTRIBUTE_NAME_WORD",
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
ATTRIBUTE_NAME_WORD = "__aligned__"
ATTRIBUTE_NAME_PREDECESSORS = ("(", ",")
ATTRIBUTE_LIST_WINDOW = 256
ATTRIBUTE_HEAD_WINDOW = 64
ATTRIBUTE_LINE_WINDOW = 4096
DIRECTIVE_MARK = "#"
LINE_BREAK = "\n"
ATTRIBUTE_BLANKS = " \t\n"
ATTRIBUTE_LIST_CHARACTERS = frozenset(string.ascii_letters + string.digits + "_$,*+-" + ATTRIBUTE_BLANKS)
LIST_OPEN = "("
LIST_CLOSE = ")"
SILENT_WORD_RULE_ID = "cbmc-silent-word"
MAX_LISTED_WORDS = 5
SILENT_WORD_IN_TEXT = (
    "CBMC reads such a word as one of its own keywords without a message where clang compiles a plain name (a struct "
    "field named by an ignored word is missing from the struct CBMC analyses, and a typedef named "
    "__CPROVER_thread_local turns each declaration that uses it into an int), so CBMC would analyse another program "
    "than the compiled one; the "
    "search does not tell a name from the text of a string literal or a directive line; rename or respell it; no "
    "verdict is possible"
)
IDENTIFIER_CHARACTER = "[A-Za-z0-9_$]"


def _whole_word(words: frozenset[str]) -> re.Pattern[str]:
    longest_first = sorted(words, key=lambda word: (-len(word), word))
    return re.compile(rf"(?<!{IDENTIFIER_CHARACTER})(?:{'|'.join(longest_first)})(?!{IDENTIFIER_CHARACTER})")


_SILENT_WORD_RE = _whole_word(CBMC_SILENT_WORDS)
_ATTRIBUTE_HEAD_RE = re.compile(
    rf"(?<!{IDENTIFIER_CHARACTER})__attribute(?:__)?[{ATTRIBUTE_BLANKS}]*\([{ATTRIBUTE_BLANKS}]*$"
)


@dataclass(frozen=True)
class WordSite:
    word: str
    origin: Origin | None


def _stands_on_a_code_line(text: str, head_start: int) -> bool:
    floor = max(0, head_start - ATTRIBUTE_LINE_WINDOW)
    line_break = text.rfind(LINE_BREAK, floor, head_start)
    if line_break < 0 < floor:
        return False
    return DIRECTIVE_MARK not in text[line_break + 1 : head_start]


def _follows_an_attribute_head(text: str, list_open: int) -> bool:
    head = _ATTRIBUTE_HEAD_RE.search(text, max(0, list_open - ATTRIBUTE_HEAD_WINDOW), list_open)
    return head is not None and _stands_on_a_code_line(text, head.start())


def _names_an_attribute(text: str, offset: int) -> bool:
    floor = max(0, offset - ATTRIBUTE_LIST_WINDOW)
    position = offset - 1
    while position >= floor and text[position] in ATTRIBUTE_BLANKS:
        position -= 1
    if position < floor or text[position] not in ATTRIBUTE_NAME_PREDECESSORS:
        return False
    nested = 0
    while position >= floor:
        char = text[position]
        if char == LIST_CLOSE:
            nested += 1
        elif char == LIST_OPEN and nested == 0:
            return _follows_an_attribute_head(text, position)
        elif char == LIST_OPEN:
            nested -= 1
        elif char not in ATTRIBUTE_LIST_CHARACTERS:
            return False
        position -= 1
    return False


def _is_reported(text: str, match: re.Match[str]) -> bool:
    return match.group() != ATTRIBUTE_NAME_WORD or not _names_an_attribute(text, match.start())


def silent_word_sites(text: str) -> list[WordSite]:
    reported = [match for match in _SILENT_WORD_RE.finditer(text) if _is_reported(text, match)]
    if not reported:
        return []
    origins = origin_lines(text)
    sites = []
    line, counted_to = 1, 0
    for match in reported:
        line += text.count("\n", counted_to, match.start())
        counted_to = match.start()
        sites.append(WordSite(match.group(), origins[line - 1]))
    return sites


def _location(source: str, site: WordSite) -> Location:
    return Location(file=source) if site.origin is None else Location(file=site.origin.file, line=site.origin.line)


def silent_word_problem(what: str, source: str, text: str) -> ToolProblem | None:
    sites = list(dict.fromkeys(silent_word_sites(text)))
    if not sites:
        return None
    located = [(_location(source, site), site.word) for site in sites]
    shown = ", ".join(f"{word} ({location.short()})" for location, word in located[:MAX_LISTED_WORDS])
    more = f" (+{len(located) - MAX_LISTED_WORDS} more)" if len(located) > MAX_LISTED_WORDS else ""
    summary = f"{what} holds {shown}{more}: {SILENT_WORD_IN_TEXT}"
    return ToolProblem(
        Outcome.ERROR,
        summary,
        [
            Diagnostic(tool=TOOL, rule_id=SILENT_WORD_RULE_ID, severity="error", message=summary, location=location)
            for location, _word in located
        ],
    )
