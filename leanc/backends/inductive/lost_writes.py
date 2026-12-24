from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

from leanc.backends.cbmc.output import CBMC_JSON, only_message_value
from leanc.backends.counterexample.locations import is_cprover_pseudo_file, relative_file
from leanc.backends.inductive.problems import BuildProblem, inconclusive, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.runs import cbmc_argv
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.errors import JSON_LOAD_ERRORS
from leanc.foundation.models import Location
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import MIB
from leanc.toolchain.cprover import CproverTool

__all__ = ["PROGRAM_LABEL", "WRITES_LABEL", "lost_write_problem", "places_without_a_pointer_write", "writes_to_stand_ins"]

WRITES_LABEL = "verify writes"
WRITES_FLAGS = ("--program-only", "--show-points-to-sets")
PROGRAM_LABEL = "verify instructions"
PROGRAM_FLAG = "--show-goto-functions"
MAX_LISTING_BYTES = 256 * MIB
STEPS_HEADING = "\nProgram constraints:\n"
END_OF_LIST = "]"
POINTER_KEY = "Pointer"
TARGETS_KEY = "PointsToSet"
VALUE_KEY = "Value"
OBJECT = "object_descriptor("
NUMBER_AS_ADDRESS = f"{OBJECT}integer_address"
STAND_IN = r"(?:[\w$]*\$object|invalid_object(?:\$\d+)?)(?![\w$])"
PLACE_RE = re.compile(r"// \d+(?= )(?: file (?P<file>.+?))?(?: line (?P<line>\d+))?(?: function (?P<function>\S+))?(?: no location)?$")
FUNCTIONS_KEY = "functions"
KIND_KEY = "instructionId"
KINDS_THAT_NEVER_WRITE = frozenset(
    {"ASSERT", "ASSUME", "DEAD", "DECL", "END_FUNCTION", "GOTO", "LOCATION", "SET_RETURN_VALUE", "SKIP"}
)
KINDS_WITH_A_TARGET = frozenset({"ASSIGN", "FUNCTION_CALL"})
THROUGH_A_POINTER = "dereference"
WRITTEN_RE = re.compile(rf"\((?:\d+|sliced)\) (?P<name>{STAND_IN})\S* == ")
STAND_IN_RE = re.compile(rf"(?<![\w$]){STAND_IN}")
SYMEX_SUFFIX_RE = re.compile(r"!\d+(?:@\d+)?(?:#\d+)?")
SCOPE_RE = re.compile(r"(?:[\w$]+::)+")
PLAIN_POINTER_RE = re.compile(r"[\w$.\[\]>-]+")
SOME_POINTER = "a pointer"
SUMMARY = (
    "CBMC can lose a write through a pointer that may hold any address, for example one that an assigns clause covers: the object it "
    "points to would keep its old value in the proof. Leave the pointer unchanged in the loop and move an index instead (p[i]), and keep "
    "it out of the assigns clause; name the fields a loop changes instead of the whole object that also holds the pointer"
)


@dataclass(frozen=True)
class LostWrite:
    place: str
    pointer: str

    @property
    def location(self) -> Location:
        place = PLACE_RE.match(self.place)
        line = place and place["line"]
        return Location(file=relative_file(place["file"]), line=int(line), function=place["function"]) if line else Location()

    def describe(self) -> str:
        location = self.location
        in_a_model = is_cprover_pseudo_file(location.file or "")
        return f"{f'{location.function}()' if in_a_model else location.short()}: a write through {self.pointer}"


def _shown(pointer: str) -> str:
    plain = SCOPE_RE.sub("", SYMEX_SUFFIX_RE.sub("", pointer)).replace("..", ".")
    return plain if PLAIN_POINTER_RE.fullmatch(plain) else SOME_POINTER


def _is_known_object(target: str) -> bool:
    return target.startswith(OBJECT) and not target.startswith(NUMBER_AS_ADDRESS) and STAND_IN_RE.search(target) is None


def _pointers_behind_stand_ins(messages: list) -> dict[str, str | None]:
    pointers: dict[str, str | None] = {}
    for message in messages:
        if TARGETS_KEY not in message:
            continue
        shown = None if all(map(_is_known_object, message[TARGETS_KEY])) else _shown(message[POINTER_KEY])
        for name in STAND_IN_RE.findall(message[VALUE_KEY]):
            pointers[name] = pointers.get(name) or shown
    return pointers


def _written(steps: str) -> Iterator[tuple[str, str]]:
    place = ""
    for line in steps.splitlines():
        if PLACE_RE.match(line) is not None:
            place = line
        written = WRITTEN_RE.match(line)
        if written is not None:
            yield written["name"], place


def writes_to_stand_ins(listing: str) -> list[LostWrite] | str:
    messages, heading, steps = listing.partition(STEPS_HEADING)
    if not heading:
        return f"no line {STEPS_HEADING.strip()!r}"
    try:
        pointers = _pointers_behind_stand_ins(CBMC_JSON.decode(messages + END_OF_LIST))
    except (*JSON_LOAD_ERRORS, KeyError, TypeError, AttributeError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"
    written = ((place, pointers.get(name, SOME_POINTER)) for name, place in _written(steps))
    return [LostWrite(place, pointer) for place, pointer in dict.fromkeys(written) if pointer is not None]


def _writes_no_pointer_target(instruction: dict) -> bool:
    kind = instruction[KIND_KEY]
    if kind in KINDS_THAT_NEVER_WRITE:
        return True
    pending = [instruction["operands"][0]] if kind in KINDS_WITH_A_TARGET else [{"id": THROUGH_A_POINTER}]
    while pending:
        node = pending.pop()
        if node["id"] == THROUGH_A_POINTER:
            return False
        pending += node.get("sub", [])
    return True


def places_without_a_pointer_write(program: str) -> frozenset[str] | str:
    functions = only_message_value(program, FUNCTIONS_KEY, list, "the program")
    if isinstance(functions, str):
        return functions
    try:
        instructions = [instruction for function in functions for instruction in function.get("instructions", [])]
        return frozenset(entry["instruction"].splitlines()[0].strip() for entry in instructions if _writes_no_pointer_target(entry))
    except (KeyError, TypeError, AttributeError, IndexError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"


def _listing(steps: ToolSteps, label: str, argv: list[str]) -> str | BuildProblem:
    run = steps.run(CproverTool.CBMC.value, label, argv, dump_limits=replace(steps.limits, max_output_bytes=MAX_LISTING_BYTES))
    return steps.exit_problem(run) or run.proc.stdout


def _unreadable(label: str, why: str) -> BuildProblem:
    return tool_error(f"inductive step '{label}': the listing cannot be read: {why}")


def lost_write_problem(steps: ToolSteps, program: Path, unwind: int) -> BuildProblem | None:
    argv = cbmc_argv(steps, BuildMode.VERIFY, program, unwind)
    listing = _listing(steps, WRITES_LABEL, [*argv, *WRITES_FLAGS])
    if isinstance(listing, BuildProblem):
        return listing
    written = writes_to_stand_ins(listing)
    if not written or isinstance(written, str):
        return _unreadable(WRITES_LABEL, written) if written else None
    listing = _listing(steps, PROGRAM_LABEL, [*argv, PROGRAM_FLAG])
    if isinstance(listing, BuildProblem):
        return listing
    unchanged = places_without_a_pointer_write(listing)
    if isinstance(unchanged, str):
        return _unreadable(PROGRAM_LABEL, unchanged)
    lost = [write for write in written if write.place not in unchanged]
    if not lost:
        return None
    return inconclusive(Reason.GATE_INCONCLUSIVE, SUMMARY, dict.fromkeys(write.describe() for write in lost), lost[0].location)
