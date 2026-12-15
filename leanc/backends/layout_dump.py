from __future__ import annotations

import re
from enum import Enum

from leanc.rules.record_census import LaidOutRecord
from leanc.rules.record_layout import RecordKind

__all__ = [
    "LAYOUT_DUMP_FLAGS",
    "LayoutDumpError",
    "laid_out_records",
]

LAYOUT_DUMP_FLAGS = ("-Xclang", "-fdump-record-layouts-simple", "-Xclang", "-fdump-record-layouts-complete")
AST_HEADER = "*** Dumping AST Record Layout"
IRGEN_HEADER = "*** Dumping IRgen Record Layout"
TYPE_PREFIX = "Type: "
MAX_SHOWN_LABEL = 80
_NAME = r"[^\s:()]+"
_TAGGED_RE = re.compile(rf"^(?P<kind>struct|union) (?P<tag>{_NAME})$")
_PLACED_RE = re.compile(r"^(?P<kind>struct|union) (?:.*::)?\((?:unnamed|anonymous) at .+:(?P<line>[0-9]+):[0-9]+\)$")
_TYPEDEF_NAMED_RE = re.compile(rf"^{_NAME}$")
IRGEN_END = "]>"
_LAYOUT_LINE_RE = re.compile(r"^(?:Layout: <ASTRecordLayout|  (?:Size|DataSize|Alignment):[0-9]+)?$")
_LAYOUT_END_RE = re.compile(r"^  FieldOffsets: \[[0-9, ]*\]>$")


class LayoutDumpError(ValueError):
    pass


class _Section(Enum):
    OUTSIDE = "outside"
    TYPE = "type"
    LAYOUT = "layout"
    IRGEN = "irgen"


_SECTION_AFTER = {AST_HEADER: _Section.TYPE, IRGEN_HEADER: _Section.IRGEN}


def _laid_out(number: int, line: str) -> LaidOutRecord:
    if not line.startswith(TYPE_PREFIX):
        raise LayoutDumpError(f"line {number} of clang's record layout dump does not name the record of its entry")
    label = line[len(TYPE_PREFIX) :]
    tagged = _TAGGED_RE.match(label)
    if tagged is not None:
        return LaidOutRecord(label, RecordKind(tagged["kind"]), tagged["tag"])
    placed = _PLACED_RE.match(label)
    if placed is not None:
        return LaidOutRecord(label, RecordKind(placed["kind"]), None, int(placed["line"]))
    if _TYPEDEF_NAMED_RE.match(label) is not None:
        return LaidOutRecord(label)
    raise LayoutDumpError(f"line {number} of clang's record layout dump names a record in an unknown way ({label[:MAX_SHOWN_LABEL]})")


def _unknown_shape(number: int) -> LayoutDumpError:
    return LayoutDumpError(f"line {number} of clang's record layout dump has an unknown shape")


def _after_layout_line(number: int, line: str) -> _Section:
    if _LAYOUT_END_RE.match(line) is not None:
        return _Section.OUTSIDE
    if _LAYOUT_LINE_RE.match(line) is None:
        raise _unknown_shape(number)
    return _Section.LAYOUT


def _after_irgen_line(number: int, line: str) -> _Section:
    if line == IRGEN_END:
        return _Section.OUTSIDE
    if line in _SECTION_AFTER:
        raise LayoutDumpError(f"line {number} of clang's record layout dump starts an entry inside another")
    return _Section.IRGEN


def laid_out_records(text: str) -> tuple[LaidOutRecord, ...]:
    records: list[LaidOutRecord] = []
    section = _Section.OUTSIDE
    for number, line in enumerate(text.split("\n"), 1):
        if section is _Section.TYPE:
            records.append(_laid_out(number, line))
            section = _Section.LAYOUT
        elif section is _Section.LAYOUT:
            section = _after_layout_line(number, line)
        elif section is _Section.IRGEN:
            section = _after_irgen_line(number, line)
        elif line in _SECTION_AFTER:
            section = _SECTION_AFTER[line]
        elif line:
            raise _unknown_shape(number)
    if section is not _Section.OUTSIDE:
        raise LayoutDumpError("clang's record layout dump ends inside an entry")
    return tuple(records)
