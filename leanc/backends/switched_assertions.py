from __future__ import annotations

import posixpath
import re
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from leanc.lang.c_identifiers import C_KEYWORDS
from leanc.rules.c_text import is_directive, without_certain_literals
from leanc.rules.preprocessor import identifiers, origin_lines
from leanc.toolchain.context import BackendContext

__all__ = ["Line", "printed_lines", "switched_off", "without_the_switch"]

NO_FILES = ("<built-in>", "<command line>")
OTHER_NAME = rb"\g<define>lean_c_ndebug"
SWITCHED_OFF = (
    "a project file defines NDEBUG, which changes the code at {place} (an assert() there checks nothing), so {consequence}; remove that "
    "#define, or write #undef NDEBUG behind it and in front of what depends on it (for assert(), the #include of <assert.h>)"
)
_SWITCH_RE = re.compile(rb"(?P<define>\bdefine(?:\s|\\\r?\n|/\*.*?\*/)+)NDEBUG\b", re.DOTALL)
_END_OF_A_DEFINITION_RE = re.compile(r"[{};]")
_NAME_BEFORE_A_LIST_RE = re.compile(r"([A-Za-z_]\w*)\s*\(")


class Line(NamedTuple):
    file: str
    number: int
    text: str

    @property
    def place(self) -> str:
        return f"{self.file}:{self.number}"


class _Definition(NamedTuple):
    names: set[str]
    words: set[str]
    lines: range


def printed_lines(printed: str) -> list[Line]:
    placed = zip(printed.split("\n"), origin_lines(printed))
    return [Line(at.file, at.line, text) for text, at in placed if at is not None and at.file not in NO_FILES and text.strip()]


def without_the_switch(ctx: BackendContext, file: str, directory: Path) -> Path | None:
    listed = [rel for rel in (file, *ctx.spec.sources.headers) if (ctx.snapshot_dir / rel).is_file()]
    switching = [rel for rel in listed if _SWITCH_RE.search((ctx.snapshot_dir / rel).read_bytes())]
    if not switching:
        return None
    shutil.rmtree(directory, ignore_errors=True)
    shutil.copytree(ctx.snapshot_dir, directory)
    for rel in switching:
        (directory / rel).write_bytes(_SWITCH_RE.sub(OTHER_NAME, (directory / rel).read_bytes()))
    return directory


def _definitions(lines: list[Line]) -> Iterator[_Definition]:
    code = without_certain_literals("\n".join(line.text for line in lines))
    depth = begin = line = 0
    for end in _END_OF_A_DEFINITION_RE.finditer(code):
        depth += (end[0] == "{") - (end[0] == "}")
        if depth == 0:
            definition = code[begin : end.end()]
            words = identifiers(definition) - C_KEYWORDS
            called = set(_NAME_BEFORE_A_LIST_RE.findall(definition.partition("{")[0])) - C_KEYWORDS
            last = line + definition.count("\n")
            yield _Definition(called or words, words, range(last - definition.strip().count("\n"), last + 1))
            begin, line = end.end(), last


def _reached(definitions: list[_Definition], start: set[str]) -> set[str]:
    uses: dict[str, set[str]] = {}
    for definition in definitions:
        for name in definition.names:
            uses.setdefault(name, set()).update(definition.words)
    reached, pending = set(), start
    while pending:
        reached = reached | pending
        pending = set().union(*(uses.get(name, ()) for name in pending)) - reached
    return reached


def _other_code(lines: list[Line], others: list[Line], own: str) -> Line | None:
    known = set(others)
    differs = [at for at, line in enumerate(lines) if line not in known]
    if not differs:
        return None
    definitions = list(_definitions(lines))
    reached = _reached(definitions, identifiers("\n".join(line.text for line in lines if line.file == own)))
    used = [definition.lines for definition in definitions if definition.names & reached]
    return next((lines[at] for at in differs if lines[at].file == own or any(at in inside for inside in used)), None)


def switched_off(as_built: list[Line], without: list[Line], file: str, consequence: str) -> str | None:
    own = posixpath.normpath(file)
    built, free = ([line for line in lines if not posixpath.isabs(line.file) and not is_directive(line.text)] for lines in (as_built, without))
    found = _other_code(free, built, own) or _other_code(built, free, own)
    return None if found is None else SWITCHED_OFF.format(place=found.place, consequence=consequence)
