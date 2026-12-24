from __future__ import annotations

import os
from dataclasses import dataclass, field

from leanc.rules.preprocessor import flagged_linemarker

__all__ = [
    "ALIAS_ROOTS",
    "DIRECTIVE_TRACE_SUFFIX",
    "MAIN_FILE",
    "PSEUDO_FILES",
    "IncludeTrace",
    "TracedDirective",
    "TracedSpan",
    "enters_alias",
    "include_trace",
    "without_directive_trace",
]

ALIAS_ROOTS = ("/proc", "/dev")
PSEUDO_FILES = frozenset({"<built-in>", "<command line>", "<command-line>"})
DIRECTIVE_TRACE_SUFFIX = " /* clang -E -dI */"
DIRECTIVE_START = "#"
MAIN_FILE = -1
LINE_BREAK = "\n"
HORIZONTAL_WHITESPACE = " \t\f\v\r"


@dataclass
class TracedSpan:
    name: str
    system: bool
    parent: int | None
    empty: bool = True


@dataclass
class TracedDirective:
    parent: int | None
    span: int | None = None


@dataclass
class IncludeTrace:
    spans: list[TracedSpan] = field(default_factory=list)
    directives: list[TracedDirective] = field(default_factory=list)


@dataclass
class _Reader:
    trace: IncludeTrace
    directive_lines: bool
    stack: list[int | None] = field(default_factory=list)
    pending: int | None = None
    in_main_file: bool = True

    def parent(self) -> int | None:
        if self.stack:
            return self.stack[-1]
        return MAIN_FILE if self.in_main_file else None

    def mark_parent_used(self) -> None:
        parent = self.parent()
        if parent is not None and parent != MAIN_FILE:
            self.trace.spans[parent].empty = False

    def directive(self) -> None:
        self.mark_parent_used()
        self.trace.directives.append(TracedDirective(self.parent()))
        self.pending = len(self.trace.directives) - 1

    def content(self, line: str) -> None:
        if line.strip(HORIZONTAL_WHITESPACE):
            self.mark_parent_used()
            self.pending = None

    def enter(self, name: str, system: bool) -> None:
        parent = self.parent()
        self.mark_parent_used()
        if name in PSEUDO_FILES:
            self.stack.append(None)
            self.pending = None
            return
        self.trace.spans.append(TracedSpan(name, system, parent))
        span = len(self.trace.spans) - 1
        if self.pending is not None:
            self.trace.directives[self.pending].span = span
        elif self.directive_lines:
            self.trace.directives.append(TracedDirective(parent, span))
        self.stack.append(span)
        self.pending = None

    def leave(self, name: str) -> None:
        if self.stack:
            self.stack.pop()
        if not self.stack:
            self.in_main_file = name not in PSEUDO_FILES
        self.pending = None

    def resync(self, name: str) -> None:
        if not self.stack:
            self.in_main_file = name not in PSEUDO_FILES


def enters_alias(name: str, cwd: str) -> bool:
    path = os.sep if os.path.isabs(name) else cwd
    for part in name.split(os.sep):
        path = os.path.normpath(os.path.join(path, part))
        if path in ALIAS_ROOTS:
            return True
    return False


def _is_directive_line(line: str) -> bool:
    return line.startswith(DIRECTIVE_START) and line.endswith(DIRECTIVE_TRACE_SUFFIX)


def without_directive_trace(pp_output: str) -> str:
    return LINE_BREAK.join("" if _is_directive_line(line) else line for line in pp_output.split(LINE_BREAK))


def include_trace(pp_output: str, *, directive_lines: bool) -> IncludeTrace:
    reader = _Reader(IncludeTrace(), directive_lines)
    for line in pp_output.split(LINE_BREAK):
        if directive_lines and _is_directive_line(line):
            reader.directive()
            continue
        marker = flagged_linemarker(line)
        if marker is None:
            reader.content(line)
        elif marker.enters:
            reader.enter(marker.file, marker.system)
        elif marker.returns:
            reader.leave(marker.file)
        else:
            reader.resync(marker.file)
    return reader.trace
