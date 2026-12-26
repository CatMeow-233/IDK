from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

_FUNCTION_RE = re.compile(r"^(\S+) /\* .* \*/$", re.MULTILINE)
_INSTRUCTION_RE = re.compile(r"^ +// \d+ .*$", re.MULTILINE)
_LABELS_LINE_RE = re.compile(r"^ +// Labels: .*\n", re.MULTILINE)
_NUMBER_RE = re.compile(r"\s*(\d+): ")
_JUMP_RE = re.compile(r"(\bIF\b.*)?\bGOTO (\d+)\s*$", re.DOTALL)


@dataclass(frozen=True)
class Instruction:
    number: int | None
    target: int | None
    is_conditional: bool


def _instruction(text: str) -> Instruction:
    text = _LABELS_LINE_RE.sub("", text).split("\n^")[0]
    number, jump = _NUMBER_RE.match(text), _JUMP_RE.search(text)
    return Instruction(number and int(number[1]), jump and int(jump[2]), bool(jump and jump[1]))


def goto_functions(listing: str) -> Iterator[tuple[str, list[Instruction]]]:
    names = list(_FUNCTION_RE.finditer(listing))
    for name, following in zip(names, [*(found.start() for found in names[1:]), len(listing)]):
        yield name[1], [_instruction(text) for text in _INSTRUCTION_RE.split(listing[name.end() : following])[1:]]


def exits_without_a_jump_to_them(program: list[Instruction]) -> set[int]:
    places = {instruction.number: place for place, instruction in enumerate(program) if instruction.number is not None}
    return {
        place + 1
        for place, instruction in enumerate(program[:-1])
        if instruction.is_conditional and places[instruction.target] <= place and program[place + 1].number is None
    }


def skipped_exits(program: list[Instruction]) -> set[int]:
    places = {instruction.number: place for place, instruction in enumerate(program) if instruction.number is not None}
    skipped: set[int] = set()
    for exit_ in exits_without_a_jump_to_them(program):
        start = max((place for place in range(exit_) if program[place].number is not None), default=0)
        jumps = [instruction for instruction in program[start : exit_ - 1] if instruction.is_conditional and instruction.target]
        skipped |= {exit_ for jump in jumps if places[jump.target] > exit_}
    return skipped
