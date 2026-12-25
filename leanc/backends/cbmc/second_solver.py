from __future__ import annotations

from dataclasses import dataclass
from itertools import zip_longest

from leanc.backends.cbmc.output import MESSAGE_TEXT_KEY, interpret_output
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import SecondTry
from leanc.foundation.runner import ProcResult
from leanc.toolchain.cadical import cadical_directories
from leanc.toolchain.context import BackendContext

__all__ = ["CADICAL_NAME", "OWN_SOLVER", "StuckSolver", "answered_in_full", "how_it_ran", "second_solver", "solver_name", "solver_statements"]

EXTERNAL_SOLVER_FLAG = "--external-sat-solver"
CADICAL_NAME = "CaDiCaL"
OWN_SOLVER = "the SAT solver in CBMC"
MESSAGE = f'"{MESSAGE_TEXT_KEY}": "'.encode()
SOLVER_CALL = MESSAGE + b"Solving with "
LAST_MESSAGE_BYTES = 256
PATIENCE_S = 10
PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL = 40
SOLVER_REPORTS = ("Solver returned code: ", "result:")
SATISFIABLE = ("Solver returned code: 10", "result:SATISFIABLE")
UNSATISFIABLE = ("Solver returned code: 20", "result:UNSATISFIABLE")
ANSWERS_FOR_EXIT_CODE = {0: {UNSATISFIABLE}, 10: {SATISFIABLE, UNSATISFIABLE}}
MAX_SHOWN_ERROR_CHARS = 200


@dataclass
class StuckSolver:
    timeout_s: float
    read_bytes: int = 0
    before_the_call_s: float | None = None

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        if len(output) != self.read_bytes:
            self.read_bytes = len(output)
            self.before_the_call_s = None
            end = output[-LAST_MESSAGE_BYTES:]
            if SOLVER_CALL in end and end.rfind(SOLVER_CALL) == end.rfind(MESSAGE):
                cpu.sample(at_once=True)
                self.before_the_call_s = cpu.sampled_s
        if self.before_the_call_s is None:
            return False
        patience_s = PATIENCE_S + PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL * self.before_the_call_s
        return patience_s < self.timeout_s and cpu.sampled_s - self.before_the_call_s > patience_s


def answered_in_full(proc: ProcResult) -> bool:
    output = interpret_output(proc.stdout)
    texts = [str(message.get(MESSAGE_TEXT_KEY, "")) for message in output.messages]
    reports = [text for text in texts if text.startswith(SOLVER_REPORTS)]
    answers = set(zip_longest(reports[::2], reports[1::2]))
    read = output.parse_error is None and output.results is not None
    return read and bool(answers) and answers <= ANSWERS_FOR_EXIT_CODE.get(proc.exit_code, set())


def second_solver(ctx: BackendContext) -> SecondTry | None:
    cadical = ctx.tools.cadical
    if cadical is None:
        return None
    return SecondTry((EXTERNAL_SOLVER_FLAG, cadical), cadical_directories(cadical), StuckSolver, answered_in_full)


def _cadical(ctx: BackendContext) -> str:
    return f"{CADICAL_NAME} {ctx.tools.cadical_version}"


def solver_name(ctx: BackendContext, proc: ProcResult) -> str:
    return _cadical(ctx) if EXTERNAL_SOLVER_FLAG in proc.display_argv else OWN_SOLVER


def _how_it_ended(proc: ProcResult) -> str:
    last_error = next((line.strip() for line in reversed(proc.stderr.splitlines()) if line.strip()), "")
    code = f"signal {proc.signal}" if proc.signal is not None else f"exit code {proc.exit_code}"
    return f"{code}: {last_error[:MAX_SHOWN_ERROR_CHARS]}" if last_error else code


def how_it_ran(ctx: BackendContext, proc: ProcResult) -> str:
    if not proc.earlier:
        return ""
    stopped = f"{OWN_SOLVER} was stuck and was stopped"
    if len(proc.earlier) == 1:
        return f"{stopped}; {_cadical(ctx)} {'did not answer either' if proc.timed_out else 'answered'}"
    failed = f"{_cadical(ctx)} gave no usable answer ({_how_it_ended(proc.earlier[-1])})"
    return f"{stopped}; {failed}; {OWN_SOLVER} ran again with the full time limit"


def solver_statements(solvers: dict[str, str]) -> list[str]:
    modes = [mode for mode, name in solvers.items() if name != OWN_SOLVER]
    if not modes:
        return []
    return [
        f"SAT solver: {solvers[modes[0]]} answered for the CBMC run(s) {', '.join(modes)}, where {OWN_SOLVER} was stuck; "
        "nothing checks the answer of either solver"
    ]
