from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import replace
from functools import partial
from pathlib import Path

from leanc.backends.cbmc.argv import JSON_OUTPUT, SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.known_zeros import limits_of_a_first_list
from leanc.backends.cbmc.lost_stores import UnreadableListing, lost_stores, may_lose_bytes
from leanc.backends.cbmc.output import only_message_value
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.cbmc.unknown_pointers import TWO_NAMES, listed, pointers_with_two_names
from leanc.backends.inductive.problems import BuildProblem, inconclusive, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.runs import cbmc_argv
from leanc.backends.inductive.stand_ins import SymexListing, names_with_an_address, place_of, read_listing
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import MIB, Limits
from leanc.rules.clang_nodes import Unit
from leanc.rules.loop_names import LoopNames
from leanc.toolchain.cprover import CproverTool

__all__ = ["ACCESSES_LABEL", "PROGRAM_LABEL", "lost_access_problem", "numbers_without_a_pointer_write"]

ACCESSES_LABEL = "verify accesses"
ACCESSES_FLAGS = ("--program-only", SHOW_POINTS_TO_SETS)
STORES_LABEL = "verify stores"
PROGRAM_LABEL = "verify instructions"
PROGRAM_FLAG = "--show-goto-functions"
MAX_LISTING_BYTES = 256 * MIB
FUNCTIONS_KEY = "functions"
KIND_KEY = "instructionId"
KINDS_THAT_NEVER_WRITE = frozenset(
    {"ASSERT", "ASSUME", "DEAD", "DECL", "END_FUNCTION", "GOTO", "LOCATION", "SET_RETURN_VALUE", "SKIP"}
)
KINDS_WITH_A_TARGET = frozenset({"ASSIGN", "FUNCTION_CALL"})
THROUGH_A_POINTER = "dereference"
ANY_ADDRESS = "a pointer that may hold any address, for example one that an assigns clause covers or whose value only an assumption gives"
FIXED_POINTER = "Leave the pointer unchanged in the loop, move an index instead (p[i]), and keep the pointer out of the assigns clause"
LOST_WRITE = (
    f"CBMC can lose a write through {ANY_ADDRESS}: the object it points to would keep its old value in the proof. {FIXED_POINTER}. When "
    "the pointer lies in an object that an assigns entry covers, name the changed fields instead of the whole object, and an array "
    "itself (s->buf) instead of a range of its bytes"
)
REPEATED_READ = (
    f"CBMC can answer two reads through {ANY_ADDRESS}, with one value although the values differ, so the proof would cover too few "
    f"states. {FIXED_POINTER}, or finish all reads (p[0], p[1]) before the pointer moves or memory changes"
)
CHANGED_BYTES = (
    "bytes of a store or of an assigns entry that starts inside one member of a struct and ends behind it or covers a part of a bit-field, so the member could "
    "keep its old value in the proof; assign the members one by one, or copy the bytes with memcpy(), and name the members in the assigns clause"
)
LOST_STORE = f"CBMC loses {CHANGED_BYTES}"
MAY_LOSE_A_STORE = f"CBMC may lose {CHANGED_BYTES}; its list of changed bytes, which would tell, cannot be read"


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


def numbers_without_a_pointer_write(program: str) -> frozenset[str] | str:
    functions = only_message_value(program, FUNCTIONS_KEY, list, "the program")
    if isinstance(functions, str):
        return functions
    try:
        instructions = [instruction for function in functions for instruction in function.get("instructions", [])]
        quiet = [entry["instruction"].splitlines()[0].strip() for entry in instructions if _writes_no_pointer_target(entry)]
        return frozenset(place_of(line).number for line in quiet)
    except (KeyError, TypeError, AttributeError, IndexError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"


def _listing(steps: ToolSteps, label: str, argv: list[str], limits: Limits | None = None) -> str | BuildProblem:
    limits = replace(limits or steps.limits, max_output_bytes=MAX_LISTING_BYTES, drops_indentation=argv[-1] == JSON_OUTPUT)
    run = steps.run(CproverTool.CBMC.value, label, argv, dump_limits=limits)
    return steps.exit_problem(run) or run.proc.stdout


def _unreadable(label: str, why: str) -> BuildProblem:
    return tool_error(f"inductive step '{label}': the listing cannot be read: {why}")


def _listed_stores(steps: ToolSteps, argv: list[str], *, may_take_long: bool) -> str | BuildProblem:
    return _listing(steps, STORES_LABEL, argv, steps.limits if may_take_long else limits_of_a_first_list(steps.limits, argv))


def _lost_store_problem(
    steps: ToolSteps, argv: list[str], listing: SymexListing, tables: Collection[SymbolTable], *, has_exact_stores: bool
) -> BuildProblem | None:
    if not may_lose_bytes(listing.messages, tables):
        return None
    try:
        lost = lost_stores(argv, tables, partial(_listed_stores, steps, may_take_long=has_exact_stores))
    except UnreadableListing as unreadable:
        return _unreadable(STORES_LABEL, str(unreadable))
    if isinstance(lost, BuildProblem) or not lost:
        return lost or None
    are_open = any(store.doubt for store in lost)
    problem = inconclusive(Reason.GATE_INCONCLUSIVE, MAY_LOSE_A_STORE if are_open else LOST_STORE, (store.describe() for store in sorted(lost)))
    return replace(problem, lost_stores=lost)


def lost_access_problem(
    steps: ToolSteps, program: Path, unwind: int, units: Sequence[Unit], tables: Collection[SymbolTable] = (), *,
    names: LoopNames | None = None, are_checked: bool = False, has_exact_stores: bool = False,
) -> BuildProblem | None:
    as_checked = (names or LoopNames()).as_checked
    argv = cbmc_argv(steps, BuildMode.VERIFY, program, unwind)
    text = _listing(steps, ACCESSES_LABEL, [*argv, *ACCESSES_FLAGS])
    if isinstance(text, BuildProblem):
        return text
    listing = read_listing(text, as_checked({name for unit in units for name in unit.functions}) if are_checked else ())
    if isinstance(listing, str):
        return _unreadable(ACCESSES_LABEL, listing)
    two_names = pointers_with_two_names(listing.messages, units)
    if two_names:
        return inconclusive(Reason.GATE_INCONCLUSIVE, TWO_NAMES.format(pointers=listed(two_names)))
    lost = list(listing.writes())
    if lost:
        text = _listing(steps, PROGRAM_LABEL, [*argv, PROGRAM_FLAG])
        if isinstance(text, BuildProblem):
            return text
        quiet = numbers_without_a_pointer_write(text)
        if isinstance(quiet, str):
            return _unreadable(PROGRAM_LABEL, quiet)
        lost = [write for write in lost if write.step.place.number not in quiet]
    found = lost or list(listing.repeated_reads(as_checked(names_with_an_address(units))))
    if not found:
        return _lost_store_problem(steps, argv, listing, tables, has_exact_stores=has_exact_stores)
    shown = [access for access in found if not access.step.is_a_check] or found
    details = dict.fromkeys(access.describe() for access in shown)
    return inconclusive(Reason.GATE_INCONCLUSIVE, LOST_WRITE if lost else REPEATED_READ, details, shown[0].location)
