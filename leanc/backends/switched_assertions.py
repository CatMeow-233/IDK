from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import NamedTuple

from leanc.rules.c_text import is_directive, without_certain_literals
from leanc.rules.preprocessor import identifiers, origin_lines
from leanc.toolchain.context import BackendContext

__all__ = ["MAX_TEXT_BYTES", "Line", "marked_assertions", "printed_lines", "spells_the_switch", "switched_off_assertion", "without_marks"]

SWITCH = "NDEBUG"
HEADER_DIR, HEADER = "assertions", "assert.h"
CHECKED, SWITCHED_OFF = "lean_c_assertion", "lean_c_no_assertion"
ASSERT_HEADER = f"""#undef assert
#ifdef {SWITCH}
#define assert(...) {SWITCHED_OFF}(__VA_ARGS__)
#else
#define assert(...) {CHECKED}(__VA_ARGS__)
#endif
"""
NO_FILES = ("<built-in>", "<command line>")
MAX_TEXT_BYTES = 64 << 20
WITHOUT_ASSERTION = (
    "the assert() at {place} checks nothing, because a project file defines NDEBUG before <assert.h> is included, so {consequence}; remove "
    "that #define, or write #undef NDEBUG behind it, before the file that includes <assert.h>"
)
_END_OF_A_DEFINITION_RE = re.compile(r"[{};]")
_NAME_BEFORE_A_LIST_RE = re.compile(r"([A-Za-z_]\w*)\s*\(")


class Line(NamedTuple):
    file: str
    number: int
    text: str

    @property
    def place(self) -> str:
        return f"{self.file}:{self.number}"


def spells_the_switch(ctx: BackendContext, file: str) -> bool:
    paths = (ctx.snapshot_dir / rel for rel in (file, *ctx.spec.sources.headers))
    return any(SWITCH.encode() in path.read_bytes() for path in paths if path.is_file())


def marked_assertions(directory: Path) -> tuple[str, str]:
    header = directory / HEADER_DIR / HEADER
    header.parent.mkdir(parents=True, exist_ok=True)
    header.write_text(ASSERT_HEADER, encoding="utf-8")
    return "-isystem", os.path.realpath(header.parent)


def printed_lines(printed: str) -> list[Line]:
    placed = zip(printed.split("\n"), origin_lines(printed))
    return [Line(at.file, at.line, text) for text, at in placed if at is not None and at.file not in NO_FILES and text.strip()]


def without_marks(line: Line) -> Line:
    return line._replace(text=line.text.replace(SWITCHED_OFF, CHECKED))


def _definitions(code: str) -> Iterator[tuple[int, str]]:
    depth = begin = 0
    for end in _END_OF_A_DEFINITION_RE.finditer(code):
        depth += (end[0] == "{") - (end[0] == "}")
        if depth == 0:
            yield begin, code[begin : end.end()]
            begin = end.end()


def _switched_off_where(lines: list[Line], used: set[str]) -> Line | None:
    code = without_certain_literals("\n".join(line.text for line in lines))
    found: list[tuple[set[str], int]] = []
    uses: dict[str, set[str]] = {}
    for begin, definition in _definitions(code):
        names = set(_NAME_BEFORE_A_LIST_RE.findall(definition.partition("{")[0]))
        if SWITCHED_OFF in definition:
            found.append((names, begin + definition.index(SWITCHED_OFF)))
        for name in names:
            uses.setdefault(name, set()).update(identifiers(definition))
        used = used if names else used | identifiers(definition)
    pending = used
    while pending:
        pending = set().union(*(uses.get(name, ()) for name in pending)) - used
        used = used | pending
    return next((lines[code.count("\n", 0, at)] for names, at in found if not names or names & used), None)


def switched_off_assertion(lines: Iterable[Line], own: str, consequence: str) -> str | None:
    project = [line for line in lines if not posixpath.isabs(line.file) and not is_directive(line.text)]
    of_the_file = [line for line in project if line.file == posixpath.normpath(own)]
    found = next((line for line in of_the_file if SWITCHED_OFF in line.text), None)
    found = found or _switched_off_where(project, identifiers("\n".join(line.text for line in of_the_file)))
    return None if found is None else WITHOUT_ASSERTION.format(place=found.place, consequence=consequence)
