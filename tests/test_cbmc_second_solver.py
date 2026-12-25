from __future__ import annotations

import dataclasses
import json
import shutil
from pathlib import Path

import pytest
from cbmc_support import _executable, make_cbmc_project
from inductive_build_support import tally_context, tally_spec_data
from inductive_replay_support import cbmc_checked

from leanc.backends.cbmc import run_cbmc, second_solver
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.second_solver import OWN_SOLVER, StuckSolver, answered_in_full
from leanc.backends.inductive import run_inductive
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.models import StageResult
from leanc.foundation.runner import ProcResult
from leanc.foundation.sandbox import detect_sandbox
from leanc.foundation.status import Outcome
from leanc.toolchain.cadical import find_cadical
from leanc.toolchain.context import BackendContext

FIXTURES = Path(__file__).resolve().parent / "fixtures"
TABLE_LOOKUP = FIXTURES / "second_solver" / "table_lookup.c"
CHECKS = ("--unwind", "6", "--unwinding-assertions", "--bounds-check", "--pointer-check", "--json-ui")
CADICAL_VERSION = "2.1.2"
CADICAL = f"CaDiCaL {CADICAL_VERSION}"
RIGHT_CODE = "arr_get_ok"
WRONG_CODE = "arr_get_off_by_one"
BELOW_LOOP = {
    "file": "src/tally.c",
    "line": 6,
    "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"],
    "assigns": ["i", "c"],
    "decreases": "n - i",
}
SOLVER_TEXT = "Solving with MiniSAT 2.2.1 with simplifier"
STUCK_AT_FIRST = """#!/bin/sh
case "$*" in
  *--external-sat-solver*|*--cover*|*--show-properties*|*--program-only*|*--show-goto-functions*) ;;
  *--unwinding-assertions*)
    seen="{folder}/stuck-$(echo "$*" | cksum | cut -d' ' -f1)"
    if [ ! -e "$seen" ]; then
      : > "$seen"
      printf '[\\n  {{\\n    "messageText": "{text}",\\n    "messageType": "STATUS-MESSAGE"\\n  }}'
      while :; do :; done
    fi;;
esac
exec {real} "$@"
"""
WRONG_ANSWERS = {
    "nothing": "exit 0",
    "nothing and a failure": "exit 3",
    "no solution, but a failure": "echo 's UNSATISFIABLE'; exit 1",
    "no solution, but exit 0": "echo 's UNSATISFIABLE'; exit 0",
    "no solution with the code of a solution": "echo 's UNSATISFIABLE'; exit 10",
    "a solution with the code of no solution": "echo 's SATISFIABLE'; echo 'v 1 0'; exit 20",
    "no solution, then killed": "echo 's UNSATISFIABLE'; kill -9 $$",
    "no solution, then out of time": "echo 's UNSATISFIABLE'; kill -XCPU $$",
    "both answers": "echo 's SATISFIABLE'; echo 's UNSATISFIABLE'; exit 20",
    "a solution without its values": "echo 's SATISFIABLE'; exit 10",
    "a solution that lacks most values": "echo 's SATISFIABLE'; echo 'v 1 -2 0'; exit 10",
    "a solution cut by a kill": "echo 's SATISFIABLE'; echo 'v 1 -2'; kill -9 $$",
    "a value out of range": "echo 's SATISFIABLE'; echo 'v 999999999 0'; exit 10",
    "a comment": "echo 'c s UNSATISFIABLE'; exit 20",
    "the answer in other letters": "echo 's unsatisfiable'; exit 20",
    "a cut answer": "printf 's UNSAT'; exit 20",
    "unknown": "echo 's UNKNOWN'; exit 0",
    "a cut formula": "exec {cadical} /dev/null",
    "never an answer": "while :; do :; done",
}


@pytest.fixture
def cadical() -> str:
    found = find_cadical()
    if found is None:
        pytest.skip("CaDiCaL not installed")
    return found


@pytest.fixture
def impatient(monkeypatch):
    monkeypatch.setattr(second_solver, "PATIENCE_S", 0.3)
    monkeypatch.setattr(second_solver, "PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL", 0)


def stuck_at_first(ctx: BackendContext, solver: str | None) -> BackendContext:
    text = STUCK_AT_FIRST.format(folder=ctx.build_dir.resolve(), text=SOLVER_TEXT, real=ctx.tools.cbmc)
    cbmc = _executable(ctx.run_dir / "stuck" / "cbmc", text)
    ctx.tools = dataclasses.replace(ctx.tools, cbmc=cbmc, cadical=solver, cadical_version=solver and CADICAL_VERSION)
    return ctx


def project(folder: Path, source: str, timeout_s: float = 4) -> BackendContext:
    return make_cbmc_project(folder, src=source, harness="arr_get_harness", function="arr_get", timeout_s=timeout_s)


def written_solver(tmp_path: Path, body: str) -> str:
    return _executable(tmp_path / "solver" / "bin" / "cadical", f"#!/bin/sh\n{body}\n")


def violations(result: StageResult) -> set[tuple[str, int | None]]:
    return {(failure.description, failure.location.line if failure.location else None) for failure in result.failures}


def solver_runs(result: StageResult) -> list[list[str]]:
    return [item.argv for item in result.invocations if "--external-sat-solver" in item.argv]


@pytest.mark.parametrize("answer", WRONG_ANSWERS)
def test_a_solver_that_answers_wrongly_never_gives_a_success(tmp_path, needs_toolchain, cadical, impatient, answer):
    solver = written_solver(tmp_path, WRONG_ANSWERS[answer].replace("{cadical}", cadical))
    result = run_cbmc(stuck_at_first(project(tmp_path, WRONG_CODE), solver))
    assert result.outcome in (Outcome.FAIL, Outcome.TIMEOUT), result.summary
    if result.outcome is Outcome.FAIL:
        assert result.details["solver"] == {"verify": OWN_SOLVER}
        assert f"{CADICAL} gave no usable answer" in result.details["notes"][0]
        assert violations(result) == violations(run_cbmc(project(tmp_path / "own", WRONG_CODE)))


@pytest.mark.parametrize("missing", [True, False])
def test_a_solver_that_does_not_run_changes_nothing(tmp_path, needs_toolchain, impatient, missing):
    solver = "/no/such/directory/cadical" if missing else written_solver(tmp_path, "exec /no/such/program")
    result = run_cbmc(stuck_at_first(project(tmp_path, RIGHT_CODE), solver))
    assert result.outcome is Outcome.PASS, result.summary
    assert set(result.details["solver"].values()) == {OWN_SOLVER}
    assert not any("SAT solver:" in line for line in result.details["assumptions"])


def test_without_a_second_solver_a_stuck_run_ends_at_the_time_limit(tmp_path, needs_toolchain, impatient):
    result = run_cbmc(stuck_at_first(project(tmp_path, RIGHT_CODE), None))
    assert result.outcome is Outcome.TIMEOUT and not solver_runs(result)


def test_two_stuck_solvers_are_a_timeout_that_names_both(tmp_path, needs_toolchain, impatient):
    result = run_cbmc(stuck_at_first(project(tmp_path, RIGHT_CODE), written_solver(tmp_path, "while :; do :; done")))
    assert result.outcome is Outcome.TIMEOUT
    assert CADICAL not in result.summary
    assert not result.details["solver"] and not any("SAT solver:" in line for line in result.details["assumptions"])
    (stopped,) = [item.message for item in result.diagnostics if item.rule_id == "cbmc-stopped-run"]
    assert stopped.startswith("CBMC (verify run) was stopped in the SAT solver (")
    assert stopped.endswith(f"); {OWN_SOLVER} was stuck and was stopped; {CADICAL} did not answer either")


@pytest.mark.parametrize(("source", "outcome", "modes"), [("arr_get_ok", Outcome.PASS, ("verify", "vacuity")), ("arr_get_off_by_one", Outcome.FAIL, ("verify",))])
def test_cadical_answers_what_the_solver_in_cbmc_answers(tmp_path, needs_toolchain, cadical, impatient, source, outcome, modes):
    result = run_cbmc(stuck_at_first(project(tmp_path, source), cadical))
    own = run_cbmc(project(tmp_path / "own", source))
    assert result.outcome is own.outcome is outcome, result.summary
    assert {mode for mode, solver in result.details["solver"].items() if solver == CADICAL} == set(modes)
    assert violations(result) == violations(own)
    assert outcome is Outcome.FAIL or result.summary == own.summary
    assert len(solver_runs(result)) == len(modes)
    assert all(result.details["argv"][mode][-1] == cadical for mode in modes)
    notes = [item.note for item in result.invocations if item.note]
    assert notes == [f"{OWN_SOLVER} was stuck and was stopped; {CADICAL} answered"] * len(modes)
    statement = f"SAT solver: {CADICAL} answered for the CBMC run(s) {', '.join(modes)}, where"
    assert sum(line.startswith(statement) for line in result.details["assumptions"]) == 1
    assert not any("--cover" in argv for argv in solver_runs(result))


def test_cadical_answers_for_the_inductive_gate(tmp_path, needs_toolchain, cadical, impatient):
    data = tally_spec_data(("tally_below",), timeout_s=20)
    ctx = cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [BELOW_LOOP]})))
    result = run_inductive(stuck_at_first(ctx, cadical))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["solver"] == {"verify": CADICAL, "vacuity": CADICAL}
    assert [argv[-1] for argv in solver_runs(result)] == [cadical] * 2
    assert any(line.startswith(f"SAT solver: {CADICAL} answered for the CBMC run(s) verify, vacuity") for line in result.details["assumptions"])


def test_a_wrong_answer_is_no_inductive_verdict(tmp_path, needs_toolchain, impatient):
    data = tally_spec_data(("tally_below",), timeout_s=20)
    ctx = cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [{**BELOW_LOOP, "invariant": ["i <= n"]}]})))
    result = run_inductive(stuck_at_first(ctx, written_solver(tmp_path, "echo 's UNSATISFIABLE'; exit 1")))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert set(result.details["solver"].values()) == {OWN_SOLVER}


@pytest.mark.parametrize("sandbox", ["auto", "none"])
def test_a_formula_on_which_the_solver_in_cbmc_is_stuck(tmp_path, needs_toolchain, cadical, monkeypatch, sandbox):
    ctx = project(tmp_path, RIGHT_CODE)
    ctx.sandbox = detect_sandbox(sandbox)
    shutil.copy(TABLE_LOOKUP, ctx.snapshot_dir)
    argv = [ctx.tools.cbmc, TABLE_LOOKUP.name, *CHECKS]
    limits = cbmc_limits(ctx)
    alone = ctx.run(argv, limits=limits)
    assert alone.timed_out and not alone.earlier
    monkeypatch.setattr(second_solver, "PATIENCE_S", 1)
    monkeypatch.setattr(second_solver, "PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL", 0)
    both = ctx.run(argv, limits=limits, second_try=second_solver.second_solver(ctx))
    assert both.exit_code == 0 and '"cProverStatus": "success"' in both.stdout
    assert both.display_argv[-1] == cadical and len(both.earlier) == 1


class Meter(CpuMeter):
    def sample(self, at_once: bool = False) -> None:
        return None


def asked(solver: StuckSolver, *steps: tuple[bytes, float]) -> list[bool]:
    output, meter = bytearray(), Meter(0, 0.0)
    answers = []
    for text, used_s in steps:
        output += text
        meter.sampled_s = used_s
        answers.append(solver(output, meter))
    return answers


def message(text: str) -> bytes:
    return f',\n  {{\n    "messageText": "{text}",\n    "messageType": "STATUS-MESSAGE"\n  }}'.encode()


CALL = message(SOLVER_TEXT)


@pytest.mark.parametrize(
    ("steps", "answers"),
    [
        ([(message("converting SSA"), 1), (b"", 200)], [False, False]),
        ([(CALL, 0.5), (b"", 30), (b"", 31)], [False, False, True]),
        ([(CALL[:40], 0.5), (CALL[40:], 0.5), (b"", 31)], [False, False, True]),
        ([(CALL, 0.5), (message("SAT checker: instance is UNSATISFIABLE"), 5), (b"", 200)], [False, False, False]),
        ([(CALL, 0.5), (message("Building error trace") + CALL, 30), (b"", 100)], [False, False, False]),
        ([(CALL, 0.5), (message("Building error trace") + CALL, 2), (b"", 93)], [False, False, True]),
        ([(CALL, 7.3), (b"", 299)], [False, False]),
        ([(CALL, 0.0), (b"", 0.0)], [False, False]),
    ],
)
def test_only_one_long_call_of_the_solver_counts_as_stuck(steps, answers):
    assert asked(StuckSolver(300), *steps) == answers


def test_a_time_limit_below_the_patience_leaves_the_run_alone():
    assert asked(StuckSolver(10), (CALL, 0.1), (b"", 9.9)) == [False, False]


def answered(exit_code: int | None, *texts: str, results: str = '{"result": []}', **changes) -> bool:
    messages = ", ".join([*(json.dumps({"messageText": text}) for text in texts), results])
    values = {"signal": None, "timed_out": False, "output_truncated": False, "duration_s": 1.0, "stderr": "", **changes}
    return answered_in_full(ProcResult(["cbmc"], "/", exit_code, stdout=f"[{messages}]", **values))


CODE_10, CODE_20 = "Solver returned code: 10", "Solver returned code: 20"
YES, NO = "result:SATISFIABLE", "result:UNSATISFIABLE"


def test_an_answer_needs_the_exit_codes_of_cbmc_and_of_the_solver():
    assert answered(0, CODE_20, NO)
    assert answered(10, CODE_10, YES, CODE_10, YES, CODE_20, NO)
    assert answered(10, CODE_10, YES)
    assert not answered(0)
    assert not answered(10, "Building error trace")
    assert not answered(0, CODE_10, YES, CODE_20, NO)
    assert not answered(6, CODE_20, NO)
    assert not answered(None, CODE_20, NO)
    assert not answered(0, CODE_20, NO, results='{"cProverStatus": "success"}')
    assert not answered(0, CODE_20, NO, results='{"result": [')
    for texts in ([CODE_20], [NO], [CODE_10, NO], [CODE_20, YES], [CODE_20, NO, NO], [CODE_10, YES, NO], [CODE_20, NO, CODE_20], ["Solver returned code: 0", NO]):
        assert not answered(10, *texts), texts
