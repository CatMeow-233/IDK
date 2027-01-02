from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Sequence
from functools import partial

import pytest

from leanc.backends.cbmc import loop_bounds
from leanc.backends.cbmc.argv import unwind_args
from leanc.backends.cbmc.execution import CbmcRun
from leanc.backends.cbmc.gate_state import LOOP_BOUNDS_DETAIL, SEARCH_NOTE, CbmcGate
from leanc.backends.cbmc.loop_bounds import BoundsSearch, MetLoop, MetLoops, SearchBeside
from leanc.backends.cbmc.symbol_table import without_link_suffix
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.models import StageResult
from leanc.foundation.run_ahead import Command
from leanc.foundation.runner import Limits, ProcResult, minimal_env
from leanc.specs.model import VerificationConfig

LONG_ENOUGH_S = 1000.0
ENDED = "size of program expression: 90 steps"
UNWIND = 40


def search_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop_bounds, "FIRST_LOOK_S", 0.0)
    monkeypatch.setattr(loop_bounds, "GROWTH_BETWEEN_TWO_LOOKS", 0)
    monkeypatch.setattr(loop_bounds, "FREE_SEARCH_S", LONG_ENOUGH_S)


def search_once_every_loop_is_unrolled(monkeypatch: pytest.MonkeyPatch) -> None:
    look = loop_bounds._Look.__call__

    def looks_later(rule: loop_bounds._Look, output: bytearray, cpu: CpuMeter) -> bool:
        return loop_bounds.SYMEX_ENDED.encode() in output and look(rule, output, cpu)

    search_at_once(monkeypatch)
    monkeypatch.setattr(loop_bounds._Look, "__call__", looks_later)


def never_search_beside_a_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loop_bounds, "FIRST_LOOK_S", LONG_ENOUGH_S)


def _out_of_time(run: CbmcRun) -> None:
    run.proc.timed_out, run.output.results = True, None


def _cut_output(run: CbmcRun) -> None:
    run.proc.output_truncated, run.output.results = True, None


def _ends_with(text: str, run: CbmcRun) -> None:
    run.output.errors.append({"messageText": text, "messageType": "ERROR"})
    run.output.results = None


def _solver_out_of_memory(run: CbmcRun) -> None:
    results = run.output.results or []
    _ends_with("SAT checker ran out of memory", run)
    run.output.results = [{**result, "status": "ERROR"} if result["status"] == "SUCCESS" else result for result in results]


LIMITS = {
    "the time": _out_of_time,
    "the memory": partial(_ends_with, "Out of memory"),
    "the memory of the solver": _solver_out_of_memory,
    "the objects": partial(_ends_with, "too many addressed objects: maximum number of objects is set to 2^n=256"),
    "the output": _cut_output,
}


def stop_at(monkeypatch: pytest.MonkeyPatch, limit: str, stops: Callable[[CbmcRun], bool]) -> None:
    finished = CbmcGate.execute

    def stopped(gate: CbmcGate, *given, **limits) -> CbmcRun:
        run = finished(gate, *given, **limits)
        if stops(run):
            LIMITS[limit](run)
        return run

    monkeypatch.setattr(CbmcGate, "execute", stopped)


def used_bounds(result: StageResult) -> dict[str, dict[str, int]]:
    return result.details[LOOP_BOUNDS_DETAIL]["used"]


def search_of(result: StageResult) -> dict:
    return result.details[LOOP_BOUNDS_DETAIL]["search"]


def rounds_of_the_search(result: StageResult) -> list[list[str]]:
    return [item.argv for item in result.invocations if item.note == SEARCH_NOTE]


def verification(unwind: int = UNWIND, **unwindset: int) -> VerificationConfig:
    return VerificationConfig(harness="h.c", unwind=unwind, unwindset={name.replace("__", "."): bound for name, bound in unwindset.items()})


def file_of(loop: str) -> str:
    return "src/a b.c" if without_link_suffix(loop.partition(".")[0]) == loop.partition(".")[0] else "src/c.c"


def message(loop: str, *, cut: bool, iteration: int = 3) -> str:
    function = loop.partition(".")[0]
    kind, name, place = ("loop", loop, f" file {file_of(loop)} line 7 function {function} thread 0") if "." in loop else ("recursion", without_link_suffix(loop), "")
    return f"{'Not unwinding' if cut else 'Unwinding'} {kind} {name} iteration {iteration}{place}"


def property_of(loop: str) -> str:
    function, _, number = loop.partition(".")
    return f"{without_link_suffix(function)}.unwind.{number}" if number else f"{loop}.recursion"


def unwinding_results(shown: dict[str, bool]) -> list[dict]:
    results: dict[str, dict] = {}
    for loop, holds in shown.items():
        name = property_of(loop)
        result = results.setdefault(name, {"property": name, "status": "SUCCESS"})
        if not holds and result["status"] == "SUCCESS":
            at = {"file": file_of(loop), "line": "7"}
            result |= {"status": "FAILURE", "trace": [{"stepType": "failure", "property": name, "sourceLocation": at}]}
    return [*results.values()]


def printed(texts: Iterable[str], results: Sequence[dict] | None, status: str = "") -> str:
    messages: list[dict] = [{"program": "CBMC 5.95.1 (cbmc-5.95.1)"}, *({"messageText": text, "messageType": "STATUS-MESSAGE"} for text in texts)]
    messages += [{"result": list(results)}] if results is not None else []
    return json.dumps(messages + ([{"cProverStatus": status}] if status else []))


def ended(stdout: str, cpu_s: float = 0.1, *, timed_out: bool = False) -> ProcResult:
    return ProcResult([], "/", 0, None, timed_out, False, cpu_s, stdout, "", cpu_s=cpu_s)


class Program:
    def __init__(self, needs: dict[str, int], behind: dict[str, tuple[str, int]] | None = None, cost_s: float = 0.1):
        self.needs, self.behind, self.cost_s = needs, behind or {}, cost_s
        self.asked: list[dict[str, int]] = []
        self.limits: list[float] = []

    def bound(self, argv: Sequence[str], loop: str) -> int:
        given = argv[argv.index("--unwindset") + 1].split(",") if "--unwindset" in argv else []
        bounds = {name: int(value) for name, _, value in (entry.rpartition(":") for entry in given)}
        return bounds.get(loop, int(argv[argv.index("--unwind") + 1]))

    def __call__(self, command: Command, *_: object) -> ProcResult:
        argv = command.argv
        self.asked.append({loop: self.bound(argv, loop) for loop in self.needs})
        self.limits.append(command.limits.timeout_s)
        met = [loop for loop in self.needs if loop not in self.behind or self.bound(argv, self.behind[loop][0]) >= self.behind[loop][1]]
        texts = [message(loop, cut=True, iteration=self.bound(argv, loop)) for loop in met]
        results = unwinding_results({loop: self.bound(argv, loop) >= self.needs[loop] for loop in met})
        return ended(printed([*texts, ENDED], results), self.cost_s)


def command(config: VerificationConfig) -> Command:
    argv = ("cbmc", "h.i", *unwind_args(config), "--unwinding-assertions", "--json-ui")
    return Command(argv, "/", Limits(timeout_s=60, memory_mb=4096), minimal_env())


def cut_at_the_bound(*loops: str) -> MetLoops:
    return MetLoops({without_link_suffix(loop): MetLoop("src/m.c:7" if "." in loop else "", UNWIND if "." in loop else UNWIND + 1) for loop in loops})


def searched(program: Program, config: VerificationConfig, *loops: str, rounds: int = 40) -> BoundsSearch:
    search = SearchBeside(command(config), config).search()
    assert search.start(cut_at_the_bound(*loops))
    for _ in range(rounds):
        if search.end is None:
            search.one_round(program, 10)
    return search
