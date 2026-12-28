from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import zip_longest

from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, interpret_output
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import SecondTry
from leanc.foundation.runner import ProcResult
from leanc.toolchain.cadical import EACH_SOLUTION_IS_CHECKED, cadical_directories
from leanc.toolchain.context import BackendContext

__all__ = [
    "CADICAL_NAME",
    "EXTERNAL_SOLVER_FLAG",
    "OWN_SOLVER",
    "StuckSolver",
    "answered_in_full",
    "answers",
    "how_it_ran",
    "own_solver_s",
    "second_solver",
    "solver_name",
    "solver_statements",
]

EXTERNAL_SOLVER_FLAG = "--external-sat-solver"
CADICAL_NAME = "CaDiCaL"
OWN_SOLVER = "the SAT solver in CBMC"
MESSAGE = f'"{MESSAGE_TEXT_KEY}": "'.encode()
SOLVER_CALL = MESSAGE + b"Solving with "
LAST_MESSAGE_BYTES = 256
PATIENCE_S = 10
PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL = 10
PATIENCE_PER_CPU_SECOND_WITHOUT_A_PAUSE = 40
SOLVER_REPORTS = ("Solver returned code: ", "result:")
SATISFIABLE = ("Solver returned code: 10", "result:SATISFIABLE")
UNSATISFIABLE = ("Solver returned code: 20", "result:UNSATISFIABLE")
ANSWERS_FOR_EXIT_CODE = {0: {UNSATISFIABLE}, 10: {SATISFIABLE, UNSATISFIABLE}}
FOUND_A_SOLUTION = "SAT checker: instance is SATISFIABLE"


@dataclass
class StuckSolver:
    timeout_s: float
    waits: bool
    read_bytes: int = 0
    patience_ends_s: float = math.inf

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        if len(output) != self.read_bytes:
            self.read_bytes = len(output)
            self.patience_ends_s = math.inf
            end = output[-LAST_MESSAGE_BYTES:]
            if SOLVER_CALL in end and end.rfind(SOLVER_CALL) == end.rfind(MESSAGE):
                before_the_call_s = cpu.at_most_s()
                per_second = PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL if self.waits else PATIENCE_PER_CPU_SECOND_WITHOUT_A_PAUSE
                self.patience_ends_s = before_the_call_s + PATIENCE_S + per_second * before_the_call_s
        return self.patience_ends_s < min(cpu.sampled_s, self.timeout_s)


def answered_in_full(proc: ProcResult) -> bool:
    output = interpret_output(proc.stdout)
    texts = [str(message.get(MESSAGE_TEXT_KEY, "")) for message in output.messages]
    reports = [text for text in texts if text.startswith(SOLVER_REPORTS)]
    answers = set(zip_longest(reports[::2], reports[1::2]))
    read = output.parse_error is None and output.results is not None
    return read and bool(answers) and answers <= ANSWERS_FOR_EXIT_CODE.get(proc.exit_code, set())


def answers(printed_by_the_first: str, proc: ProcResult) -> bool:
    return answered_in_full(proc) and not (proc.exit_code == 0 and FOUND_A_SOLUTION in printed_by_the_first)


def second_solver(ctx: BackendContext) -> SecondTry | None:
    cadical = ctx.tools.cadical
    if cadical is None:
        return None
    args = (EXTERNAL_SOLVER_FLAG, cadical)
    return SecondTry(args, EACH_SOLUTION_IS_CHECKED, cadical_directories(cadical), StuckSolver, answers)


def _cadical(ctx: BackendContext) -> str:
    return f"{CADICAL_NAME} {ctx.tools.cadical_version}"


def solver_name(ctx: BackendContext, proc: ProcResult) -> str:
    return _cadical(ctx) if EXTERNAL_SOLVER_FLAG in proc.display_argv else OWN_SOLVER


def own_solver_s(proc: ProcResult) -> float:
    earlier_s = sum(run.cpu_s for run in proc.earlier)
    if EXTERNAL_SOLVER_FLAG in proc.display_argv:
        return earlier_s
    return proc.cpu_s - sum(run.cpu_s for run in proc.earlier if EXTERNAL_SOLVER_FLAG in run.display_argv)


def how_it_ran(ctx: BackendContext, proc: ProcResult) -> str:
    if not proc.earlier:
        return ""
    if solver_name(ctx, proc) != OWN_SOLVER:
        return f"{OWN_SOLVER} was stuck and was stopped; {_cadical(ctx)} answered"
    if len(proc.earlier) == 1:
        return f"{OWN_SOLVER} took long, so {_cadical(ctx)} took turns with it, and gave no usable answer"
    return (
        f"{OWN_SOLVER} was stuck and was stopped; {_cadical(ctx)} gave no usable answer in the time that was left; "
        f"{OWN_SOLVER} ran again with the full time limit"
    )


def solver_statements(solvers: dict[str, str]) -> list[str]:
    modes = [mode for mode, name in solvers.items() if name != OWN_SOLVER]
    if not modes:
        return []
    return [
        f"SAT solver: {solvers[modes[0]]} answered for the CBMC run(s) {', '.join(modes)}, where {OWN_SOLVER} was stuck; "
        "nothing checks that a formula which either solver calls unsatisfiable has no solution"
    ]
