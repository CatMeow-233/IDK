from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from leanc.rules.c_names import forbidden_definition

__all__ = [
    "CPP_NOT_COMPUTED",
    "EditableDefinitions",
    "EditableName",
    "ProgramReading",
    "ProgramTool",
    "classified_definitions",
    "definable_needed_names",
    "definitions_json",
    "definitions_lines",
    "not_computed_definitions",
    "unread",
]

CPP_NOT_COMPUTED = "not computed for C++ projects"
HEADING = (
    "Names the editable code must define: the functions and objects the approved programs use that no approved "
    "file and no library defines, so only the editable code (the AI-written part) can define them:"
)
MEANING = (
    "What this means: what the approved programs get from these names is whatever the editable code computes, so a "
    "check that compares the target with one of them compares editable code with editable code."
)
LIMITS = (
    "Limits: names that only the editable code itself uses are not listed; with -l options in compile.flags a listed "
    "name may come from that library natively when the editable code does not define it; library names are "
    "classified by Lean C's pinned lists."
)
NO_PROGRAM = "No approved program to read (no verification harness, no test driver, no Lean vector driver)."
MAY_MISS = "the list may be missing names"
TARGET_MARK = "the target"
UNUSED_TARGET = "no approved program that was read uses it"
INDENT = "  "


class ProgramTool(Enum):
    CBMC = "cbmc --show-symbol-table"
    NATIVE = "clang -c and nm"


@dataclass(frozen=True)
class ProgramReading:
    label: str
    tool: ProgramTool
    needed: frozenset[str] | None
    reason: str | None = None

    @property
    def read(self) -> bool:
        return self.needed is not None


@dataclass(frozen=True)
class ProgramView:
    label: str
    tool: ProgramTool
    read: bool
    reason: str | None
    names: tuple[str, ...]


@dataclass(frozen=True)
class EditableName:
    name: str
    is_target: bool
    used_by: tuple[str, ...]
    declared_at: str | None


@dataclass(frozen=True)
class EditableDefinitions:
    target: str
    programs: tuple[ProgramView, ...]
    names: tuple[EditableName, ...]
    not_computed: str | None = None

    @property
    def complete(self) -> bool:
        return self.not_computed is None and all(program.read for program in self.programs)

    @property
    def missing_programs(self) -> bool:
        return self.not_computed is None and not self.complete


def unread(readings: Iterable[ProgramReading], reason: str) -> list[ProgramReading]:
    return [replace(reading, needed=None, reason=reading.reason or reason) for reading in readings]


def definable_needed_names(readings: Iterable[ProgramReading]) -> frozenset[str]:
    needed = frozenset().union(*(reading.needed or frozenset() for reading in readings))
    return frozenset(name for name in needed if forbidden_definition(name) is None)


def _for_editable(name: str, library: Mapping[str, str]) -> bool:
    return forbidden_definition(name) is None and name not in library


def _view(reading: ProgramReading, library: Mapping[str, str]) -> ProgramView:
    names = sorted(name for name in reading.needed or () if _for_editable(name, library))
    return ProgramView(reading.label, reading.tool, reading.read, reading.reason, tuple(names))


def classified_definitions(
    target: str, readings: Iterable[ProgramReading], library: Mapping[str, str], declared_at: Mapping[str, str]
) -> EditableDefinitions:
    readings = list(readings)
    views = tuple(_view(reading, library) for reading in readings)
    names = sorted({name for view in views for name in view.names} - {target})
    target_users = tuple(reading.label for reading in readings if target in (reading.needed or ()))
    entries = [EditableName(target, True, target_users, declared_at.get(target))]
    entries += [
        EditableName(name, False, tuple(view.label for view in views if name in view.names), declared_at.get(name))
        for name in names
    ]
    return EditableDefinitions(target, views, tuple(entries))


def not_computed_definitions(target: str, reason: str) -> EditableDefinitions:
    return EditableDefinitions(target, (), (EditableName(target, True, (), None),), reason)


def _row(entry: EditableName) -> str:
    parts = [entry.name + (f" ({TARGET_MARK})" if entry.is_target else "")]
    parts.append("used by " + ", ".join(entry.used_by) if entry.used_by else UNUSED_TARGET)
    if entry.declared_at:
        parts.append(f"declared at {entry.declared_at}")
    return INDENT + "- " + "; ".join(parts)


def _program_lines(definitions: EditableDefinitions) -> list[str]:
    if not definitions.programs:
        return [NO_PROGRAM]
    read = [f"{view.label} with {view.tool.value}" for view in definitions.programs if view.read]
    lines = ["Read: " + "; ".join(read) + "."] if read else []
    for view in definitions.programs:
        if not view.read:
            lines.append(f"NOT READ: {view.label} ({view.tool.value}): {view.reason}; {MAY_MISS}.")
    return lines


def definitions_lines(definitions: EditableDefinitions) -> list[str]:
    if definitions.not_computed is not None:
        return [f"Names the editable code must define: {definitions.not_computed}."]
    return [HEADING, *(_row(entry) for entry in definitions.names), MEANING, *_program_lines(definitions), LIMITS]


def definitions_json(definitions: EditableDefinitions) -> dict[str, Any]:
    return {
        "complete": definitions.complete,
        "target": definitions.target,
        "names": [
            {"name": e.name, "target": e.is_target, "used_by": list(e.used_by), "declared_at": e.declared_at}
            for e in definitions.names
        ],
        "programs": [
            {"program": v.label, "tool": v.tool.value, "read": v.read, "reason": v.reason, "names": list(v.names)}
            for v in definitions.programs
        ],
        "not_computed": definitions.not_computed,
    }
