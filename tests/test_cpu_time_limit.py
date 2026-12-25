from __future__ import annotations

import dataclasses
import json
import resource
import shutil
import signal
import time
from pathlib import Path

import pytest
from cbmc_support import _executable, make_cbmc_project, wall_clock_out_of_reach
from inductive_build_support import tally_context, tally_spec_data
from inductive_replay_support import cbmc_checked

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import GATE_WALL_SECONDS_PER_CPU_SECOND, auxiliary_run_problem, cbmc_limits
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation import cpu_meter, runner
from leanc.foundation.models import ReasonCode
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import (
    GCC_CHILD_ENDED_BY_CPU_LIMIT,
    LLVM_SIGNAL_REPORT,
    WALL_SECONDS_PER_CPU_SECOND,
    Limits,
    run_command,
)
from leanc.foundation.sandbox import SandboxMounts, detect_sandbox
from leanc.foundation.status import Outcome
from leanc.pipeline.repair_progress import _reason_code_key
from leanc.toolchain.context import BackendContext

COST_FIGURES = {"program_steps", "conditions", "variables", "clauses"}
SPIN = ["/bin/sh", "-c", "while :; do :; done"]
GOES_ON_AFTER_THE_SIGNAL = "trap 'printf \"%s\" \"$0\" >&2; exit {status}' XCPU; while :; do :; done"
SAYS_THE_SAME_AT_ONCE = "printf '%s' \"$0\" >&2; exit 1"
ONE_CPU_SECOND = "1 s of CPU time"
WORKED_S = 0.6
WORKS_IN_A_CHILD_THEN_WAITS = (
    f"/usr/bin/python3 -c 'import time\nwhile time.process_time() < {WORKED_S}: pass'; sleep 2; :"
)
SEGFAULT_STATUS = 128 + signal.SIGSEGV
WAITING_CBMC = '#!/bin/sh\ncase "$*" in *--bounds-check*) sleep {wait_s};; esac\nexec {real} "$@"\n'
CPU_LIMIT_S = 4
WAIT_S = 5
BELOW_LOOP = {
    "file": "src/tally.c",
    "line": 6,
    "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"],
    "assigns": ["i", "c"],
    "decreases": "n - i",
}
SLOW_TEXT = "".join(f"#define A{n} {' '.join([f'A{n - 1}'] * 8)}\n" for n in range(1, 9)) + "int f(void) { return A8 A8 A8 A8 0; }\n"
SLOW_UNIT = "slow.c"
TOOLS_ON_A_SLOW_TEXT = {
    "cbmc": ["cbmc", "--preprocess", SLOW_UNIT],
    "goto-cc": ["goto-cc", "-c", SLOW_UNIT, "-o", "/dev/null"],
    "gcc": ["gcc", "-fsyntax-only", SLOW_UNIT],
    "clang": ["clang", "-E", SLOW_UNIT, "-o", "/dev/null"],
}


def _cpu_counted(timeout_s: float, gate_wall_s: float = 600.0) -> Limits:
    return Limits(timeout_s=timeout_s, busy_until=time.monotonic() + gate_wall_s)


def _context(tmp_path: Path, **verification) -> BackendContext:
    return make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get", **verification)


def _with_waiting_cbmc(ctx: BackendContext) -> BackendContext:
    waiting = _executable(ctx.run_dir / "waiting" / "cbmc", WAITING_CBMC.format(wait_s=WAIT_S, real=ctx.tools.cbmc))
    ctx.tools = dataclasses.replace(ctx.tools, cbmc=waiting)
    return ctx


def test_a_program_that_uses_its_cpu_seconds_has_timed_out(tmp_path, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    result = run_command(SPIN, cwd=tmp_path, limits=_cpu_counted(1))
    assert result.timed_out and result.time_limit == ONE_CPU_SECOND
    assert result.signal == signal.SIGXCPU
    assert result.to_invocation("sh").timed_out


def test_a_part_of_a_second_is_rounded_up(tmp_path, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    result = run_command(SPIN, cwd=tmp_path, limits=_cpu_counted(0.2))
    assert result.time_limit == ONE_CPU_SECOND


def test_waiting_does_not_count_until_the_wall_limit(tmp_path):
    waited = run_command(["sleep", "1.5"], cwd=tmp_path, limits=_cpu_counted(1))
    assert waited.ok and waited.time_limit == ""
    stopped = run_command(["sleep", "30"], cwd=tmp_path, limits=_cpu_counted(1))
    assert stopped.timed_out and stopped.time_limit == f"{WALL_SECONDS_PER_CPU_SECOND} s of wall-clock time"
    assert stopped.signal == signal.SIGKILL


def test_a_gate_that_used_its_wall_time_gives_each_later_step_the_plain_limit(tmp_path):
    stopped = run_command(["sleep", "30"], cwd=tmp_path, limits=_cpu_counted(1, gate_wall_s=0.0))
    assert stopped.time_limit == "1 s of wall-clock time"
    partly = run_command(["sleep", "30"], cwd=tmp_path, limits=_cpu_counted(1, gate_wall_s=2.0))
    assert partly.time_limit == "2 s of wall-clock time"


def test_a_limit_on_untrusted_programs_is_not_a_cpu_budget(tmp_path):
    result = run_command(SPIN, cwd=tmp_path, limits=Limits(timeout_s=30, cpu_s=1))
    assert result.signal == signal.SIGXCPU and not result.timed_out and result.time_limit == ""


@pytest.mark.parametrize("status, limit", [(0, ONE_CPU_SECOND), (1, ONE_CPU_SECOND), (SEGFAULT_STATUS, "")])
def test_an_llvm_tool_that_goes_on_after_the_cpu_limit_has_timed_out(tmp_path, monkeypatch, status, limit):
    wall_clock_out_of_reach(monkeypatch)
    program = ["/bin/sh", "-c", GOES_ON_AFTER_THE_SIGNAL.format(status=status), LLVM_SIGNAL_REPORT]
    result = run_command(program, cwd=tmp_path, limits=_cpu_counted(1))
    assert result.exit_code == status and result.time_limit == limit


@pytest.mark.parametrize("text", [LLVM_SIGNAL_REPORT, GCC_CHILD_ENDED_BY_CPU_LIMIT])
def test_a_run_that_is_shorter_than_the_limit_did_not_reach_it(tmp_path, text):
    result = run_command(["/bin/sh", "-c", SAYS_THE_SAME_AT_ONCE, text], cwd=tmp_path, limits=_cpu_counted(30))
    assert text in result.stderr and result.time_limit == ""


def test_the_wall_clock_counts_alone_where_the_cpu_limit_cannot_be_set(tmp_path, monkeypatch):
    monkeypatch.setattr(resource, "getrlimit", lambda _: (1, 1))
    assert run_command(["sleep", "30"], cwd=tmp_path, limits=_cpu_counted(1)).time_limit == "1 s of wall-clock time"
    monkeypatch.setattr(runner, "resource", None)
    assert run_command(["sleep", "30"], cwd=tmp_path, limits=_cpu_counted(1)).time_limit == "1 s of wall-clock time"


@pytest.mark.parametrize("sandboxed", [False, True])
def test_the_cpu_time_of_a_run_leaves_the_waiting_out(tmp_path, needs_bwrap, sandboxed):
    sandbox = detect_sandbox("auto") if sandboxed else None
    result = run_command(["/bin/sh", "-c", WORKS_IN_A_CHILD_THEN_WAITS], cwd=tmp_path, sandbox=sandbox, mounts=SandboxMounts(rw=[str(tmp_path)]))
    assert result.ok and WORKED_S <= result.cpu_s < result.duration_s - 1


def test_a_run_whose_processes_cannot_be_read_counts_all_its_time(tmp_path, monkeypatch):
    monkeypatch.setattr(cpu_meter, "PROCESSES", tmp_path)
    result = run_command(["sleep", "0.7"], cwd=tmp_path)
    assert result.cpu_s >= result.duration_s


@pytest.mark.parametrize("tool", TOOLS_ON_A_SLOW_TEXT)
def test_every_tool_stopped_by_the_cpu_limit_has_timed_out(tmp_path, needs_cbmc, needs_clang, monkeypatch, tool):
    wall_clock_out_of_reach(monkeypatch)
    ctx = _context(tmp_path, timeout_s=1)
    (ctx.snapshot_dir / SLOW_UNIT).write_text("#define A0 1 +\n" + SLOW_TEXT)
    argv = TOOLS_ON_A_SLOW_TEXT[tool]
    limits = cbmc_limits(ctx)
    proc = ctx.run([shutil.which(argv[0]) or argv[0], *argv[1:]], limits=limits)
    problem = auxiliary_run_problem(tool, proc, limits)
    assert problem is not None and problem.outcome is Outcome.TIMEOUT, problem
    assert problem.summary == f"{tool} timed out after {ONE_CPU_SECOND}; no verdict"
    assert (LLVM_SIGNAL_REPORT in proc.stderr) == (tool == "clang")


def test_an_inductive_step_stopped_by_the_cpu_limit_is_a_timeout(tmp_path, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    steps = ToolSteps.start(tally_context(tmp_path, data=tally_spec_data(timeout_s=1)))
    problem = steps.run_problem(steps.run("sh", "busy step", SPIN))
    assert problem is not None and problem.reason is Reason.GATE_TIMEOUT
    assert problem.summary.startswith(f"inductive step 'busy step' timed out after {ONE_CPU_SECOND} (verification.timeout_s=1,")


def test_a_verify_run_that_waits_longer_than_the_limit_still_passes(tmp_path, needs_cbmc, needs_clang):
    result = run_cbmc(_with_waiting_cbmc(_context(tmp_path, timeout_s=CPU_LIMIT_S)))
    assert result.outcome is Outcome.PASS, result.summary


def test_an_inductive_run_that_waits_longer_than_the_limit_still_passes(tmp_path, needs_cbmc, monkeypatch):
    gate_ends = set()
    run = BackendContext.run

    def noting_run(self, argv, *, limits, **kwargs):
        gate_ends.add(limits.busy_until)
        return run(self, argv, limits=limits, **kwargs)

    data = tally_spec_data(("tally_below",), timeout_s=CPU_LIMIT_S)
    ctx = tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [BELOW_LOOP]}))
    ctx = _with_waiting_cbmc(cbmc_checked(ctx))
    monkeypatch.setattr(BackendContext, "run", noting_run)
    result = run_inductive(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert len(gate_ends) == 1 and None not in gate_ends
    assert {mode: set(figures) for mode, figures in result.details["cost"].items()} == {"verify": COST_FIGURES, "vacuity": COST_FIGURES}


def test_the_gate_limits_scale_with_the_timeout(tmp_path):
    ctx = _context(tmp_path, timeout_s=3)
    ctx.options.timeout_scale = 2.0
    before = time.monotonic()
    limits = cbmc_limits(ctx)
    assert limits.timeout_s == 6.0
    assert limits.busy_until - before == pytest.approx(6.0 * GATE_WALL_SECONDS_PER_CPU_SECOND, abs=1.0)


def _timeout_code(limit: str) -> ReasonCode:
    return ReasonCode(
        code=Reason.GATE_TIMEOUT,
        stage="inductive",
        detail=f"CBMC (inductive verify run) timed out after {limit} (verification.timeout_s=30, timeout scale 1); no verdict",
    )


def test_the_limit_that_was_hit_does_not_change_the_progress_key():
    keys = {_reason_code_key(_timeout_code(limit)) for limit in ("30 s of CPU time", "120 s of wall-clock time", "31 s of wall-clock time")}
    assert len(keys) == 1
