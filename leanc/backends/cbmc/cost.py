from __future__ import annotations

import re

from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, CbmcOutput

_ALL_UNWOUND_RE = re.compile(r"size of program expression: (?P<program_steps>\d+) steps")
_FIGURES = (
    _ALL_UNWOUND_RE,
    re.compile(r"Generated \d+ VCC\(s\), (?P<conditions>\d+) remaining"),
    re.compile(r"(?P<variables>\d+) variables, (?P<clauses>\d+) clauses"),
)
_UNWOUND_RE = re.compile(r"(?:Not u|U)nwinding loop (?P<loop>\S+ iteration \d+) file (?P<file>.+) line (?P<line>\d+) function ")
READING = "while reading the program"
UNWINDING = "while unwinding loops"
BUILDING_THE_FORMULA = "while building the formula for the solver"
SOLVING = "in the SAT solver"
_ARRAYS_WRITTEN_RE = re.compile(r"Runtime Post-process: (?P<seconds>\S+)s$")
_SOLVER_AT_WORK_RE = re.compile(r"Solving with |\d+ variables, \d+ clauses")
_PHASE_STARTS = (
    ("Starting Bounded Model Checking", UNWINDING),
    ("Passing problem to", BUILDING_THE_FORMULA),
    ("Solving with", SOLVING),
)


def _texts(output: CbmcOutput) -> list[str]:
    return [str(message.get(MESSAGE_TEXT_KEY, "")) for message in output.messages]


def cost_figures(output: CbmcOutput) -> dict[str, int]:
    figures: dict[str, int] = {}
    for text in _texts(output):
        for pattern in _FIGURES:
            if found := pattern.match(text):
                figures.update({name: int(value) for name, value in found.groupdict().items()})
    return figures


def unwound_every_loop(output: CbmcOutput) -> bool:
    return any(_ALL_UNWOUND_RE.match(text) for text in _texts(output))


def stopped_in_the_solver(output: CbmcOutput) -> bool:
    return any(_SOLVER_AT_WORK_RE.match(text) for text in _texts(output)[-1:])


def seconds_on_the_arrays(output: CbmcOutput) -> float | None:
    written = [found for text in _texts(output) if (found := _ARRAYS_WRITTEN_RE.match(text))]
    return float(written[-1]["seconds"]) if written else None


def where_it_stopped(output: CbmcOutput) -> str:
    phase, last_loop = READING, ""
    for text in _texts(output):
        phase = next((name for start, name in _PHASE_STARTS if text.startswith(start)), phase)
        if found := _UNWOUND_RE.match(text):
            last_loop = f", last at {found['loop']} ({found['file']}:{found['line']})"
    if phase is UNWINDING:
        return phase + last_loop
    figures = ", ".join(f"{value} {name.replace('_', ' ')}" for name, value in cost_figures(output).items())
    return f"{phase} ({figures})" if figures else phase
