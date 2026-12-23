from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from leanc.rules.c_names import forbidden_definition

__all__ = [
    "CPP_NOT_COMPUTED",
    "REVIEW_BUDGET_S",
    "REVIEW_STEP_CAP_S",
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
REVIEW_STEP_CAP_S = 30
REVIEW_BUDGET_S = 120
HEADING = (
    "Names the approved programs take from the editable code (functions and objects by link-level name; the "
    "editable code is the AI-written part), per program: names an approved program uses that no approved file "
    "linked into that program defines and that are no library name, so in that program only the editable code can "
    "define them (another approved program may define the same name for itself); names a native driver defines "
    "only in a non-strong form (weak, common, unique, indirect, absolute or another kind), so a definition in the "
    "editable code may replace the driver's own or clash with it at link time; and names the verification harness "
    "defines in a file other than the harness file itself (as a rule a protected header), which the editable code "
    "can compile too, so CBMC keeps one body for both:"
)
MEANING = (
    "What this means: what the approved programs get from these names is, or can be, what the editable code "
    "defines, so a check that compares the target with one of them can compare editable code with editable code."
)
LIMITS = (
    "Limits:",
    "link-level names only (no macros, types or file-local names); names that only the editable code itself uses "
    "are not listed",
    "a complete list means every named program was read by these rules, not that no other route exists",
    "Lean C does not open the editable files: each is replaced by a placeholder that fails a #include of it (and, as "
    "best effort, a plain assembler .include), so an approved program that includes an editable file is NOT READ; "
    "inline assembly in an approved program can still read a file unnoticed (.incbin, assembler macros); the gates pass "
    "only if the harness text or driver object is the same without the editable files",
    "the tools read a copy inside the sandbox; without a working sandbox (no bwrap) an approved file that includes "
    "a path outside the copy, such as an absolute path into the project, is read from there, and what that file "
    "declares counts as library names",
    "linker inputs named in compile.flags (a -T linker script, -L and -l libraries) are not read: a listed name may "
    "come from such a library when the editable code does not define it, and a linker script can bind a name a "
    "driver defines strongly to another definition (for a C project on Linux the sanitizer gate and the Lean vectors "
    "never pass with a linker script)",
    "a driver definition in an explicit COMDAT group (assembly .section with comdat) reads as a strong definition and "
    "is not listed, although an editable definition in the same group can replace it",
    "a definition in the harness file itself (also a tentative one, int g;) counts as the harness's own and is not "
    "listed: the cbmc gate stops with ERROR when the editable code defines the name at another location",
    "the inductive harness (inductive.harness) is never read: it is always NOT READ, so the list of a project with an "
    "inductive section is never complete, and a name only that harness takes from the editable code is not listed; "
    "the inductive gate stops with ERROR when the editable code defines a function or object that the inductive "
    "harness's own unit (the harness file and what it includes) also defines",
    "every named program other than the inductive harness is read whatever spec.gates says",
    "library names are classified by Lean C's pinned lists",
    "Mach-O objects: weak and common definitions are read from nm -m text by the same rules; this is not tested on "
    "macOS",
    f"each tool step stops after {REVIEW_STEP_CAP_S} s and the whole reading after {REVIEW_BUDGET_S} s, whatever "
    "verification.timeout_s says; a program not read in time is NOT READ",
    "a signal that kills Lean C (SIGTERM, SIGKILL) can leave a /tmp/leanc-review-* directory behind",
)
NO_PROGRAM = (
    "No approved program to read (no verification harness, no inductive harness, no test driver, no Lean vector "
    "driver)."
)
MAY_MISS = "the list may be missing names"
TARGET_MARK = "the target"
UNUSED_TARGET = "no approved program that was read uses it"
REPLACEABLE_IN_DRIVER = (
    "defines it only in a non-strong form (weak, common, unique, indirect, absolute or another kind): a definition in "
    "the editable code may replace the driver's own or clash with it"
)
REPLACEABLE_IN_HARNESS = (
    "defines it in a file other than the harness file itself: the editable code can compile the same definition, and "
    "CBMC keeps one body for both"
)
INDENT = "  "
LIMIT_BULLET = INDENT + "- "


class ProgramTool(Enum):
    CBMC = "cbmc --show-symbol-table"
    NATIVE = "clang -c and nm"
    NEVER_READ = "not read by any tool"


REPLACEABLE = {ProgramTool.CBMC: REPLACEABLE_IN_HARNESS, ProgramTool.NATIVE: REPLACEABLE_IN_DRIVER}


@dataclass(frozen=True)
class ProgramReading:
    label: str
    tool: ProgramTool
    needed: frozenset[str] | None
    reason: str | None = None
    replaceable: frozenset[str] = frozenset()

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
    replaceable: tuple[str, ...] = ()


@dataclass(frozen=True)
class EditableName:
    name: str
    is_target: bool
    used_by: tuple[str, ...]
    declared_at: str | None
    replaceable_in: tuple[str, ...] = ()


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
    return [
        replace(reading, needed=None, replaceable=frozenset(), reason=reading.reason or reason) for reading in readings
    ]


def definable_needed_names(readings: Iterable[ProgramReading]) -> frozenset[str]:
    needed = frozenset().union(*((reading.needed or frozenset()) | reading.replaceable for reading in readings))
    return frozenset(name for name in needed if forbidden_definition(name) is None)


def _for_editable(name: str, library: Mapping[str, str]) -> bool:
    return forbidden_definition(name) is None and name not in library


def _view(reading: ProgramReading, library: Mapping[str, str]) -> ProgramView:
    names = sorted(name for name in reading.needed or () if _for_editable(name, library))
    replaceable = sorted(name for name in reading.replaceable if _for_editable(name, library))
    return ProgramView(reading.label, reading.tool, reading.read, reading.reason, tuple(names), tuple(replaceable))


def classified_definitions(
    target: str, readings: Iterable[ProgramReading], library: Mapping[str, str], declared_at: Mapping[str, str]
) -> EditableDefinitions:
    readings = list(readings)
    views = tuple(_view(reading, library) for reading in readings)
    names = sorted({name for view in views for name in (*view.names, *view.replaceable)} - {target})
    target_users = tuple(reading.label for reading in readings if target in (reading.needed or ()))
    target_replaceable = tuple(reading.label for reading in readings if target in reading.replaceable)
    entries = [EditableName(target, True, target_users, declared_at.get(target), target_replaceable)]
    entries += [
        EditableName(
            name,
            False,
            tuple(view.label for view in views if name in view.names),
            declared_at.get(name),
            tuple(view.label for view in views if name in view.replaceable),
        )
        for name in names
    ]
    return EditableDefinitions(target, views, tuple(entries))


def not_computed_definitions(target: str, reason: str) -> EditableDefinitions:
    return EditableDefinitions(target, (), (EditableName(target, True, (), None),), reason)


def _row(entry: EditableName, tools: Mapping[str, ProgramTool]) -> str:
    parts = [entry.name + (f" ({TARGET_MARK})" if entry.is_target else "")]
    if entry.used_by:
        parts.append("used by " + ", ".join(entry.used_by))
    parts.extend(f"{label} {REPLACEABLE[tools[label]]}" for label in entry.replaceable_in)
    if not entry.used_by and not entry.replaceable_in:
        parts.append(UNUSED_TARGET)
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


def _limit_lines() -> list[str]:
    return [LIMITS[0], *(LIMIT_BULLET + limit for limit in LIMITS[1:])]


def definitions_lines(definitions: EditableDefinitions) -> list[str]:
    if definitions.not_computed is not None:
        return [f"Names the approved programs take from the editable code: {definitions.not_computed}."]
    tools = {view.label: view.tool for view in definitions.programs}
    rows = [_row(entry, tools) for entry in definitions.names]
    return [HEADING, *rows, MEANING, *_program_lines(definitions), *_limit_lines()]


def definitions_json(definitions: EditableDefinitions) -> dict[str, Any]:
    return {
        "complete": definitions.complete,
        "target": definitions.target,
        "names": [
            {
                "name": e.name,
                "target": e.is_target,
                "used_by": list(e.used_by),
                "declared_at": e.declared_at,
                "replaceable_in": list(e.replaceable_in),
            }
            for e in definitions.names
        ],
        "programs": [
            {
                "program": v.label,
                "tool": v.tool.value,
                "read": v.read,
                "reason": v.reason,
                "names": list(v.names),
                "replaceable": list(v.replaceable),
            }
            for v in definitions.programs
        ],
        "not_computed": definitions.not_computed,
    }
