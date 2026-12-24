from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import NamedTuple

from leanc.lang.c_lexer import CSource
from leanc.rules.c_text import has_uncertain_literal_ends
from leanc.rules.preprocessor import (
    MACRO_DEFINITION_DIRECTIVES, Directive, Origin, defined_macro, flagged_linemarker, identifiers, linemarker, parse_directives,
)

__all__ = ["FEATURE_TEST_MACROS", "MacroRead", "UnitFiles", "defined_macro_read", "project_macro_read"]

FEATURE_TEST_MACROS = frozenset(
    {
        "NDEBUG", "_ATFILE_SOURCE", "_BSD_SOURCE", "_DEFAULT_SOURCE", "_FILE_OFFSET_BITS", "_GNU_SOURCE", "_ISOC11_SOURCE",
        "_ISOC2X_SOURCE", "_ISOC95_SOURCE", "_ISOC99_SOURCE", "_LARGEFILE64_SOURCE", "_LARGEFILE_SOURCE", "_POSIX_C_SOURCE",
        "_POSIX_SOURCE", "_SVID_SOURCE", "_XOPEN_SOURCE", "_XOPEN_SOURCE_EXTENDED",
    }
)
EVERY_LINE = float("inf")
TRIGRAPH_BACKSLASH = "??/"
BACKSLASH = "\\"
_MACRO_CHANGE_RE = re.compile(r"(?:#|%:)(?:\s|/\*.*?\*/)*+(?:define|undef)(?:\s|/\*.*?\*/)++([A-Za-z_]\w*)", re.ASCII | re.DOTALL)
_RAW_STRING_RE = re.compile(r"\b(?:u8|[LuU])?R\"")
_COMMENT_START_RE = re.compile(r"/[/*]")
_QUOTE_OR_COMMENT_START_RE = re.compile(r"[\"']|/[/*]")
_PARAMETERS_RE = re.compile(r"\s*\w+\(([^()]*)\)")
ESCAPED_QUOTE = '\\"'
HEADER_NAME_END = ">"


class MacroRead(NamedTuple):
    macro: str
    changed: Origin
    reader: str


@dataclass(frozen=True)
class UnitFiles:
    project_file: Callable[[str], str | None]
    read: Callable[[str], str | None]


class _OutsideText(NamedTuple):
    read: set[str]
    named_by_macros: set[str]


def _reads_otherwise_as_a_header_name(line: str, without_comments: str) -> bool:
    if _COMMENT_START_RE.search(line) is None:
        return False
    if ESCAPED_QUOTE in without_comments:
        return True
    start = 0
    while (end := line.find(HEADER_NAME_END, start)) >= 0:
        opened = without_comments.find("<", start, end)
        if opened >= 0 and _QUOTE_OR_COMMENT_START_RE.search(line, opened, end):
            return True
        start = end + 1
    return False


def _without_certain_comments(view: CSource) -> str:
    uncertain = any(
        _RAW_STRING_RE.search(kept) or has_uncertain_literal_ends(kept) or _reads_otherwise_as_a_header_name(line, kept)
        for line, kept in zip(view.text.split("\n"), view.nocomment_in_every_branch.split("\n"), strict=True)
    )
    return view.text if uncertain else view.nocomment


def _changes(file: str, raw: str) -> list[tuple[str, Origin]]:
    views = [CSource(text) for text in dict.fromkeys((raw, raw.replace(TRIGRAPH_BACKSLASH, BACKSLASH)))]
    return [
        (change[1], Origin(file, view.line_of(change.start())))
        for view in views
        for change in _MACRO_CHANGE_RE.finditer(_without_certain_comments(view))
        if change[1] not in FEATURE_TEST_MACROS
    ]


def _named(directive: Directive) -> set[str]:
    if directive.name not in MACRO_DEFINITION_DIRECTIVES:
        return identifiers(directive.rest)
    parameters = _PARAMETERS_RE.match(directive.rest)
    return identifiers(directive.rest) - identifiers(parameters[1] if parameters else "") - {defined_macro(directive)}


def _outside_text(raw: str) -> _OutsideText:
    src = CSource(raw)
    directives = parse_directives(src.code)
    by_macros = [_named(directive) for directive in directives if directive.name in MACRO_DEFINITION_DIRECTIVES]
    read = identifiers(src.code_nodirectives).union(*map(_named, directives))
    return _OutsideText(read, set().union(*by_macros))


@dataclass
class _Walk:
    changes: dict[str, list[tuple[str, Origin]]]
    texts: dict[str, str | None]
    named_by_macros: set[str]
    passed: dict[str, float] = field(default_factory=dict)
    outside: dict[str, _OutsideText] = field(default_factory=dict)

    def leave(self, file: str, line: float) -> None:
        self.passed[file] = max(self.passed.get(file, 0), line)

    def enter_outside_file(self, name: str) -> MacroRead | None:
        raw = self.texts[name]
        if name not in self.outside:
            self.outside[name] = _outside_text(raw or "")
        text = self.outside[name]
        for file, line in self.passed.items():
            for macro, origin in self.changes[file]:
                if origin.line < line and (raw is None or macro in text.read or macro in self.named_by_macros):
                    return MacroRead(macro, origin, name)
        self.named_by_macros |= text.named_by_macros
        return None


def defined_macro_read(preprocessed: str, files: UnitFiles, defined: dict[str, Origin]) -> MacroRead | None:
    markers = map(flagged_linemarker, preprocessed.split("\n"))
    for name in dict.fromkeys(marker.file for marker in markers if marker is not None):
        raw = files.read(name) if files.project_file(name) is None else ""
        suspects = defined.keys() if raw is None else defined.keys() & identifiers(raw)
        read = suspects if raw is None else suspects and suspects & _outside_text(raw).read
        if read:
            return MacroRead(min(read), defined[min(read)], name)
    return None


def project_macro_read(preprocessed: str, files: UnitFiles, command_line: str) -> MacroRead | None:
    lines = [(flagged_linemarker(line), line) for line in preprocessed.split("\n")]
    texts = {marker.file: files.read(marker.file) for marker, _ in lines if marker is not None}
    owned = {name: file for name in texts if (file := files.project_file(name)) is not None}
    changes = {file: _changes(file, texts[name] or "") for name, file in owned.items()}
    changed = {macro for listed in changes.values() for macro, _ in listed}
    outside = [raw for name, raw in texts.items() if name not in owned]
    if None not in outside and changed.isdisjoint(identifiers(command_line).union(*map(identifiers, outside))):
        return None
    walk = _Walk(changes, texts, identifiers(command_line))
    current: str | None = None
    number = 0
    for marker, line in lines:
        if marker is None:
            number += 1
            continue
        if current is not None:
            walk.leave(current, EVERY_LINE if marker.returns else number)
        current, number = owned.get(marker.file), linemarker(line).line
        if current is None and marker.enters and (found := walk.enter_outside_file(marker.file)) is not None:
            return found
    return None
