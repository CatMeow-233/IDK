from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.function_references import operands
from leanc.backends.cbmc.output import only_message_value
from leanc.backends.cbmc.symbol_table import IDENTIFIER_KEY, SYMBOL_EXPRESSION_ID, SymbolTable, named_sub, node_id
from leanc.backends.inductive.loops import goto_instrument_path
from leanc.backends.inductive.problems import BuildProblem, inconclusive, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import MIB
from leanc.toolchain.cprover import CproverTool

__all__ = ["LINKED_LABEL", "Instruction", "linked_program_problem", "lost_jumps", "read_functions", "unlisted_arguments"]

LINKED_LABEL = "verify functions before dfcc"
AS_DFCC_STARTS = ("--add-library", "--remove-function-pointers", "--show-goto-functions", "--json-ui")
FUNCTIONS_KEY = "functions"
MAX_LISTING_BYTES = 256 * MIB
GOTO, ASSIGN, CALL, EXPRESSION = "GOTO", "ASSIGN", "FUNCTION_CALL", "EXPRESSION"
KINDS_THAT_CHANGE_NOTHING = frozenset({"ASSERT", "ASSUME", "DEAD", "END_FUNCTION", EXPRESSION, GOTO, "LOCATION", "SET_RETURN_VALUE", "SKIP"})
CONVERTED_TO_A_POINTER = frozenset({"pointer", "signedbv", "unsignedbv", "c_bool"})
FLAG_OF_LEANC, TAKES_AN_ADDRESS = "leanc_", "address_of("
LOST_JUMP = (
    "goto-instrument 5.95.1 redirects the jump that stands directly in front of a loop, or of the condition of a do loop, into the loop, so a "
    "part of the program would be missing in the proof; put a statement that does something, for example `int unused = 0;`, there"
)
MORE_ARGUMENTS = (
    "a function gets more arguments than it declares, and goto-instrument 5.95.1 puts its list of the objects that the function may write in "
    "the place of the first one of them, so writes of the function would not be checked; give the function a parameter for each argument "
    "(no `...`) in its declaration, its definition and the calls"
)
_INSTRUCTION_RE = re.compile(
    r"\s*// \d+(?: file (?P<file>[^\n]+?))?(?: line (?P<line>\d+))?(?: function [^\n]+?)?(?: no location)?\n(?:\s*// [^\n]*\n)*\s*(?:(?P<label>\d+): )?(?:(?P<condition>IF )|(?P<expression>EXPRESSION ))?"
)
_TARGET_RE = re.compile(r"GOTO (\d+)\n?$")


@dataclass(frozen=True)
class Instruction:
    kind: str
    text: str
    place: str
    label: str | None
    target: str | None
    is_conditional: bool
    operands: Sequence[Any]


def _instruction(entry: dict[str, Any]) -> Instruction:
    text = entry["instruction"]
    head = _INSTRUCTION_RE.match(text)
    target = _TARGET_RE.search(text) if entry["instructionId"] == GOTO else None
    if head is None or (entry["instructionId"] == GOTO and target is None):
        raise ValueError(f"the instruction {text!r} has no known form")
    place = f"{head['file']}:{head['line']}" if head["file"] else "?"
    kind = EXPRESSION if head["expression"] else entry["instructionId"]
    return Instruction(kind, text, place, head["label"], target and target[1], head["condition"] is not None, entry.get("operands", ()))


def read_functions(listing: str) -> dict[str, list[Instruction]] | str:
    functions = only_message_value(listing, FUNCTIONS_KEY, list, "the function list")
    if isinstance(functions, str):
        return functions
    try:
        return {function["name"]: [_instruction(entry) for entry in function.get("instructions", ())] for function in functions}
    except (KeyError, TypeError, ValueError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"


def _falls_through_past_a_jump(instructions: Sequence[Instruction], at: int, labels: dict[str, int]) -> bool:
    before = instructions[at - 1] if at else None
    return before is not None and before.is_conditional and labels.get(before.target or "") != at


def lost_jumps(functions: dict[str, list[Instruction]]) -> list[str]:
    found: dict[str, None] = {}
    for name, instructions in functions.items():
        labels = {instruction.label: at for at, instruction in enumerate(instructions) if instruction.label is not None}
        for end, latch in enumerate(instructions):
            head = labels.get(latch.target or "", len(instructions))
            if head >= end:
                continue
            places = [head, end] if latch.is_conditional else [head]
            if any(_falls_through_past_a_jump(instructions, at, labels) for at in places):
                found[f"{instructions[head].place} in {name}()"] = None
    return list(found)


def _symbol_name(node: Any) -> str:
    return node_id(named_sub(node, IDENTIFIER_KEY)) or "" if node_id(node) == SYMBOL_EXPRESSION_ID else ""


def _needs_the_list(instruction: Instruction) -> bool:
    if TAKES_AN_ADDRESS in instruction.text:
        return True
    if instruction.kind == ASSIGN:
        return not _symbol_name(instruction.operands[0]).startswith(FLAG_OF_LEANC)
    return instruction.kind not in KINDS_THAT_CHANGE_NOTHING


def _stops_cbmc(in_the_place_of_the_list: Any) -> bool:
    return node_id(named_sub(in_the_place_of_the_list, "type")) not in CONVERTED_TO_A_POINTER


def unlisted_arguments(functions: dict[str, list[Instruction]], table: SymbolTable) -> Iterator[str]:
    for name, instructions in functions.items():
        for instruction in instructions:
            callee = _symbol_name(instruction.operands[1]) if instruction.kind == CALL else ""
            symbol = table.get(callee)
            if symbol is None or not symbol.has_value or not symbol.real_file:
                continue
            declared = len(operands(named_sub(symbol.type_node, "parameters")))
            more = operands(instruction.operands[2])[declared:]
            if more and (_stops_cbmc(more[0]) or any(map(_needs_the_list, functions.get(callee, ())))):
                yield f"{instruction.place}: {name}() calls {callee}(), which declares {declared}"


def linked_program_problem(steps: ToolSteps, program: Path, table: SymbolTable) -> BuildProblem | None:
    argv = [goto_instrument_path(steps.ctx), *AS_DFCC_STARTS, str(program)]
    limits = replace(steps.limits, max_output_bytes=MAX_LISTING_BYTES, drops_indentation=True)
    run = steps.run(CproverTool.GOTO_INSTRUMENT.value, LINKED_LABEL, argv, dump_limits=limits)
    problem = steps.exit_problem(run)
    if problem is not None:
        return problem
    functions = read_functions(run.proc.stdout)
    if isinstance(functions, str):
        return tool_error(f"inductive step '{LINKED_LABEL}': the listing cannot be read: {functions}")
    lost = lost_jumps(functions)
    if lost:
        return inconclusive(Reason.GATE_INCONCLUSIVE, LOST_JUMP, lost)
    unlisted = list(dict.fromkeys(unlisted_arguments(functions, table)))
    return inconclusive(Reason.GATE_INCONCLUSIVE, MORE_ARGUMENTS, unlisted) if unlisted else None
