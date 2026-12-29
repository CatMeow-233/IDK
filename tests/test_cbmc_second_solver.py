from __future__ import annotations

import dataclasses
import json
import shutil
import time
from pathlib import Path
from typing import get_args

import pytest
from cbmc_support import _executable, make_cbmc_project, rewrite_protected
from inductive_build_support import tally_context, tally_spec_data
from inductive_replay_support import cbmc_checked
from native_replay_support import SIMPLE, replay_project

from leanc.backends.cbmc import native_paths, run_cbmc, second_solver
from leanc.backends.cbmc.argv import COVER_MODES, Mode, build_cbmc_argv
from leanc.backends.cbmc.execution import analysis_options, cbmc_limits
from leanc.backends.cbmc.second_solver import OWN_SOLVER, StuckSolver, answers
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
EMPTY_HARNESS, HARNESS_FILE = "arr_get_contradictory_harness", "harness/h.c"
ENTERS_THE_TARGET = "int cell = 1, copy = 0; (void)arr_get(&cell, 1, 0, &copy);"
BELOW_LOOP = {
    "file": "src/tally.c",
    "line": 6,
    "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"],
    "assigns": ["i", "c"],
    "decreases": "n - i",
}
SOLVER_TEXT = "Solving with MiniSAT 2.2.1 with simplifier"
SOLUTION_FOUND = "SAT checker: instance is SATISFIABLE"
FOR_EVER = "while :; do :; done"
FOR_A_WHILE = """/usr/bin/python3 -c 'import time
while time.process_time() < 1.5: pass'"""
SLOW = """#!/bin/sh
case "$*" in
  {spared}|*--external-sat-solver*|*--cover*|*--show-properties*|*--program-only*|*--show-goto-functions*) ;;
  *--unwinding-assertions*)
    printf '[{messages}'
    {works}
    {real} "$@" > {folder}/slow.json
    code=$?
    sed '1s/^\\[/,/' {folder}/slow.json
    exit $code;;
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
    "a cut formula": "echo 'c parsing input'; echo 'cadical: error: parse error: unexpected end of file' >&2; exit 1",
    "never an answer": "while :; do :; done",
}
TOOK_TURNS = f"{OWN_SOLVER} took long, so {CADICAL} took turns with it, and gave no usable answer"
FELL_BACK = (
    f"{OWN_SOLVER} was stuck and was stopped; {CADICAL} gave no usable answer in the time that was left; "
    f"{OWN_SOLVER} ran again with the full time limit"
)
SOLUTIONS_THAT_CBMC_DOES_NOT_CHECK = ("a solution without its values", "a solution that lacks most values")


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
    monkeypatch.setattr(second_solver, "PATIENCE_PER_CPU_SECOND_WITHOUT_A_PAUSE", 0)


def stuck(
    ctx: BackendContext, solver: str | None, spared: str = "", before: str = "converting SSA", works: str = FOR_EVER, sandbox: str = "auto"
) -> BackendContext:
    messages = ",\\n".join(json.dumps({"messageText": text}) for text in (before, SOLVER_TEXT))
    text = SLOW.format(folder=ctx.build_dir.resolve(), messages=messages, spared=spared or "''", works=works, real=ctx.tools.cbmc)
    cbmc = _executable(ctx.run_dir / "stuck" / "cbmc", text)
    ctx.sandbox = detect_sandbox(sandbox)
    ctx.tools = dataclasses.replace(ctx.tools, cbmc=cbmc, cadical=solver, cadical_version=solver and CADICAL_VERSION)
    return ctx


def project(folder: Path, source: str, timeout_s: float = 4, harness: str = "arr_get_harness") -> BackendContext:
    return make_cbmc_project(folder, src=source, harness=harness, function="arr_get", timeout_s=timeout_s)


def written_solver(tmp_path: Path, body: str) -> str:
    return _executable(tmp_path / "solver" / "bin" / "cadical", f"#!/bin/sh\n{body}\n")


def violations(result: StageResult) -> set[tuple[str, int | None]]:
    return {(failure.description, failure.location.line if failure.location else None) for failure in result.failures}


def solver_runs(result: StageResult) -> list[list[str]]:
    return [item.argv for item in result.invocations if "--external-sat-solver" in item.argv]


@pytest.mark.parametrize(("answer", "sandbox"), [*((answer, "auto") for answer in WRONG_ANSWERS), ("no solution, but a failure", "none"), ("never an answer", "none")])
def test_a_solver_that_answers_wrongly_never_gives_a_success(tmp_path, needs_toolchain, needs_bwrap, impatient, answer, sandbox):
    solver = written_solver(tmp_path, WRONG_ANSWERS[answer])
    result = run_cbmc(stuck(project(tmp_path, WRONG_CODE), solver, works=FOR_A_WHILE, sandbox=sandbox))
    assert result.outcome is Outcome.FAIL, result.summary
    assert result.details["solver"] == {"verify": OWN_SOLVER}
    assert result.details["notes"][0] == f"CBMC (verify run): {TOOK_TURNS if sandbox == 'auto' else FELL_BACK}"
    assert violations(result) == violations(run_cbmc(project(tmp_path / "own", WRONG_CODE)))


@pytest.mark.parametrize("answer", [answer for answer, script in WRONG_ANSWERS.items() if "'s SATISFIABLE'" in script])
def test_of_the_wrong_answers_only_a_solution_without_values_makes_an_empty_harness_pass(tmp_path, needs_toolchain, impatient, answer):
    ctx = project(tmp_path, RIGHT_CODE, harness=EMPTY_HARNESS)
    harness = (ctx.snapshot_dir / HARNESS_FILE).read_text(encoding="utf-8")
    rewrite_protected(ctx, HARNESS_FILE, harness.replace("    LEANC_ASSUME(len > 4);", f"    {ENTERS_THE_TARGET}\n    LEANC_ASSUME(len > 4);"))
    result = run_cbmc(stuck(ctx, written_solver(tmp_path, WRONG_ANSWERS[answer]), spared="*--bounds-check*", works=FOR_A_WHILE))
    assert solver_runs(result) or any(TOOK_TURNS in note for note in result.details["notes"])
    assert result.outcome is (Outcome.PASS if answer in SOLUTIONS_THAT_CBMC_DOES_NOT_CHECK else Outcome.INCONCLUSIVE), result.summary


def test_an_answer_that_contradicts_the_stopped_run_does_not_count(tmp_path, needs_toolchain, impatient):
    solver = written_solver(tmp_path, "echo 's UNSATISFIABLE'; exit 20")
    result = run_cbmc(stuck(project(tmp_path, WRONG_CODE), solver, before=SOLUTION_FOUND, works=FOR_A_WHILE))
    assert result.outcome is Outcome.FAIL, result.summary
    assert result.details["solver"] == {"verify": OWN_SOLVER}


@pytest.mark.parametrize("missing", [True, False])
def test_a_solver_that_does_not_run_changes_nothing(tmp_path, needs_toolchain, impatient, missing):
    solver = "/no/such/directory/cadical" if missing else written_solver(tmp_path, "exec /no/such/program")
    result = run_cbmc(stuck(project(tmp_path, RIGHT_CODE), solver, works=FOR_A_WHILE))
    assert result.outcome is Outcome.PASS, result.summary
    assert set(result.details["solver"].values()) == {OWN_SOLVER}
    assert not any("SAT solver:" in line for line in result.details["assumptions"])


def test_without_a_second_solver_a_stuck_run_ends_at_the_time_limit(tmp_path, needs_toolchain, impatient):
    result = run_cbmc(stuck(project(tmp_path, RIGHT_CODE), None))
    assert result.outcome is Outcome.TIMEOUT and not solver_runs(result)


def test_two_stuck_solvers_are_a_timeout_that_names_both(tmp_path, needs_toolchain, impatient):
    result = run_cbmc(stuck(project(tmp_path, RIGHT_CODE), written_solver(tmp_path, "while :; do :; done")))
    assert result.outcome is Outcome.TIMEOUT
    assert CADICAL not in result.summary
    assert not result.details["solver"] and not any("SAT solver:" in line for line in result.details["assumptions"])
    (stopped,) = [item.message for item in result.diagnostics if item.rule_id == "cbmc-stopped-run"]
    assert stopped == f"CBMC (verify run) was stopped in the SAT solver; {TOOK_TURNS}"


@pytest.mark.parametrize(("source", "outcome", "modes"), [("arr_get_ok", Outcome.PASS, ("verify", "vacuity")), ("arr_get_off_by_one", Outcome.FAIL, ("verify",))])
def test_cadical_answers_what_the_solver_in_cbmc_answers(tmp_path, needs_toolchain, cadical, impatient, source, outcome, modes):
    result = run_cbmc(stuck(project(tmp_path, source), cadical))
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


def test_native_runs_are_looked_for_without_cadical_and_end_at_their_share(tmp_path, needs_toolchain, cadical, impatient, monkeypatch):
    monkeypatch.setattr(native_paths, "COST_BESIDE_THE_VACUITY_RUN", 0.0)
    monkeypatch.setattr(native_paths, "_share_s", lambda gate: 1.0)
    monkeypatch.setattr(native_paths, "LEAST_TIMEOUT_S", 0.5)
    result = run_cbmc(stuck(replay_project(tmp_path, SIMPLE, timeout_s=20), cadical))
    assert result.outcome is Outcome.PASS and set(result.details["solver"].values()) == {CADICAL, OWN_SOLVER}, result.summary
    assert "timed out after 1 s of CPU time" in result.details[native_paths.DETAIL_KEY][native_paths.NOT_COMPARED]
    assert not any(native_paths.RUNS_THE_HARNESS in argv for argv in solver_runs(result))


def test_the_gate_asks_cadical_to_check_its_solutions(tmp_path, needs_toolchain, cadical, impatient):
    solver = written_solver(tmp_path, f'[ "$CADICAL_CHECK$CADICAL_CHECKPROOF" = 10 ] || exit 3; exec {cadical} "$@"')
    result = run_cbmc(stuck(project(tmp_path, WRONG_CODE), solver, sandbox="none"))
    assert result.outcome is Outcome.FAIL and result.details["solver"] == {"verify": CADICAL}


@pytest.mark.parametrize("mode", get_args(Mode))
def test_a_run_that_lists_goals_is_never_given_to_the_second_solver(tmp_path, mode):
    ctx = project(tmp_path, RIGHT_CODE)
    ctx.tools = dataclasses.replace(ctx.tools, cadical="/bin/cadical", cadical_version=CADICAL_VERSION)
    second_try = analysis_options(ctx, mode, cbmc_limits(ctx))["second_try"]
    assert (second_try is None) == (mode in COVER_MODES)
    assert ("--cover" in build_cbmc_argv(ctx, mode=mode, inputs=["h.i"])) == (mode in COVER_MODES)


def test_cadical_answers_for_the_inductive_gate(tmp_path, needs_toolchain, cadical, impatient):
    data = tally_spec_data(("tally_below",), timeout_s=20)
    ctx = cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [BELOW_LOOP]})))
    result = run_inductive(stuck(ctx, cadical))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["solver"] == {"verify": CADICAL, "vacuity": CADICAL}
    assert [argv[-1] for argv in solver_runs(result)] == [cadical] * 2
    answered = f"{OWN_SOLVER} was stuck and was stopped; {CADICAL} answered"
    assert [note for note in result.details["notes"] if "stuck" in note] == [f"CBMC (inductive {mode} run): {answered}" for mode in ("verify", "vacuity")]
    assert [item.note for item in result.invocations if item.note] == [answered] * 2
    assert any(line.startswith(f"SAT solver: {CADICAL} answered for the CBMC run(s) verify, vacuity") for line in result.details["assumptions"])


def test_an_inductive_run_that_no_solver_answers_is_a_timeout(tmp_path, needs_toolchain, impatient):
    data = tally_spec_data(("tally_below",), timeout_s=4)
    ctx = cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [BELOW_LOOP]})))
    result = run_inductive(stuck(ctx, written_solver(tmp_path, "exit 3")))
    assert result.outcome is Outcome.TIMEOUT, result.summary
    assert not result.details["solver"]
    assert f"CBMC (inductive verify run): {TOOK_TURNS}" in result.details["notes"]


def test_a_wrong_answer_is_no_inductive_verdict(tmp_path, needs_toolchain, impatient):
    data = tally_spec_data(("tally_below",), timeout_s=20)
    ctx = cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [{**BELOW_LOOP, "invariant": ["i <= n"]}]})))
    result = run_inductive(stuck(ctx, written_solver(tmp_path, "echo 's UNSATISFIABLE'; exit 1"), works=FOR_A_WHILE))
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert set(result.details["solver"].values()) == {OWN_SOLVER}


@pytest.mark.parametrize("sandbox", ["auto", "none"])
def test_a_formula_on_which_the_solver_in_cbmc_is_stuck(tmp_path, needs_toolchain, cadical, impatient, monkeypatch, sandbox):
    ctx = project(tmp_path, RIGHT_CODE)
    ctx.sandbox = detect_sandbox(sandbox)
    shutil.copy(TABLE_LOOKUP, ctx.snapshot_dir)
    argv = [ctx.tools.cbmc, TABLE_LOOKUP.name, *CHECKS]
    limits = cbmc_limits(ctx)
    alone = ctx.run(argv, limits=limits)
    assert alone.timed_out and not alone.earlier
    monkeypatch.setattr(second_solver, "PATIENCE_S", 1)
    both = ctx.run(argv, limits=limits, second_try=second_solver.second_solver(ctx))
    assert both.exit_code == 0 and '"cProverStatus": "success"' in both.stdout
    assert both.display_argv[-1] == cadical and len(both.earlier) == 1


class Meter(CpuMeter):
    def at_most_s(self) -> float:
        return self.sampled_s


def asked(solver: StuckSolver, *steps: tuple[bytes, float]) -> list[bool]:
    output, meter = bytearray(), Meter(0, 0.0)
    stuck = []
    for text, used_s in steps:
        output += text
        meter.sampled_s = used_s
        stuck.append(solver(output, meter))
    return stuck


def message(text: str) -> bytes:
    return f',\n  {{\n    "messageText": "{text}",\n    "messageType": "STATUS-MESSAGE"\n  }}'.encode()


CALL = message(SOLVER_TEXT)


@pytest.mark.parametrize(
    ("steps", "expected"),
    [
        ([(message("converting SSA"), 1), (b"", 200)], [False, False]),
        ([(CALL, 0.5), (b"", 15.5), (b"", 16)], [False, False, True]),
        ([(CALL[:40], 0.5), (CALL[40:], 0.5), (b"", 16)], [False, False, True]),
        ([(CALL, 0.5), (message("SAT checker: instance is UNSATISFIABLE"), 1), (b"", 200)], [False, False, False]),
        ([(CALL, 0.5), (message("Building error trace") + CALL, 15), (b"", 100)], [False, False, False]),
        ([(CALL, 0.5), (message("Building error trace") + CALL, 2), (b"", 32), (b"", 33)], [False, False, False, True]),
        ([(CALL, 26.4), (b"", 299)], [False, False]),
        ([(CALL, 0.0), (b"", 0.0)], [False, False]),
    ],
)
def test_only_one_long_call_of_the_solver_counts_as_stuck(steps, expected):
    assert asked(StuckSolver(300, waits=True), *steps) == expected


@pytest.mark.parametrize(("timeout_s", "stopped"), [(10, False), (55, False), (56, True)])
def test_a_run_is_stopped_only_when_the_patience_ends_before_the_time_limit(timeout_s, stopped):
    assert asked(StuckSolver(timeout_s, waits=False), (CALL, 1.1), (b"", 55.2)) == [False, stopped]


def test_a_run_that_would_lose_its_work_gets_more_patience():
    steps = (CALL, 1.0), (b"", 21.1), (b"", 51.1)
    assert asked(StuckSolver(300, waits=True), *steps) == [False, True, True]
    assert asked(StuckSolver(300, waits=False), *steps) == [False, False, True]


def test_the_cpu_time_since_the_last_sample_counts_for_the_patience():
    meter = CpuMeter(0, time.monotonic() - 1, 0.0)
    solver = StuckSolver(300, waits=True)
    assert not solver(bytearray(CALL), meter)
    meter.sampled_s = 20.9
    assert not solver(bytearray(CALL), meter)


def cbmc_ended(exit_code: int | None, *texts: str, results: str = '{"result": []}') -> ProcResult:
    messages = ", ".join([*(json.dumps({"messageText": text}) for text in texts), results])
    return ProcResult(["cbmc"], "/", exit_code, None, False, False, 1.0, stdout=f"[{messages}]", stderr="")


def answered(exit_code: int | None, *texts: str, results: str = '{"result": []}', before: tuple[str, ...] = ()) -> bool:
    return answers(cbmc_ended(None, *before, results="{").stdout, cbmc_ended(exit_code, *texts, results=results))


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


def test_no_solution_at_all_contradicts_a_solution_that_the_stopped_run_had_found():
    assert answered(0, CODE_20, NO, before=(SOLVER_TEXT,))
    assert not answered(0, CODE_20, NO, before=(SOLUTION_FOUND, SOLVER_TEXT))
    assert answered(10, CODE_10, YES, CODE_20, NO, before=(SOLUTION_FOUND, SOLVER_TEXT))
