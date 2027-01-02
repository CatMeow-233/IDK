from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest
from cbmc_support import wall_clock_out_of_reach
from inductive_iset_support import iset_project
from integrity_support import SOURCE, by_rule, integrity_gate

from leanc.backends.cbmc import block_size_search, loop_bounds, second_solver
from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc.native_replay import _Replay
from leanc.cli import JOBS_VARIABLE, MAX_JOBS, build_parser, main
from leanc.foundation.run_ahead import RunAhead, default_jobs
from leanc.foundation.runner import Limits
from leanc.foundation.workspace import Workspace
from leanc.pipeline import controller
from leanc.pipeline.commands.session import verify_options
from leanc.pipeline.controller import verify
from leanc.specs.approval import approve_spec
from leanc.specs.loader import load_spec
from leanc.toolchain import context
from leanc.toolchain.cadical import find_cadical
from leanc.toolchain.context import VerifyOptions, make_context

REPO = Path(__file__).resolve().parent.parent
LONG_PROOF = Path(__file__).parent / "fixtures" / "second_solver" / "distribute"
CORPUS = REPO / "tests" / "fixtures" / "corpus" / "projects"
SPEC = "spec.yaml"
RUN_ID = "the-run"
MOST_JOBS = 4
LONG_ENOUGH_ON_A_BUSY_MACHINE_S = 100
TIMES = ("duration_s", "started_at", "finished_at")
CHANGES_WITH_EVERY_RUN = re.compile(r"0x[0-9a-f]{6,}|SOURCE_DATE_EPOCH=[0-9]+|(?<=-)[0-9a-f]{6}(?=\.o\b)")
REPEATED_WITH_BLOCKS_OF_BYTES = "every run repeated"
PROJECTS = {
    "two files, a pass": (CORPUS / "m" / "v11_twofile", "VERIFIED_BOUNDED"),
    "the compiled program contradicts CBMC": (CORPUS / "p" / "e_end_untested", "UNKNOWN"),
    "a counterexample": (REPO / "examples" / "array_oob", "COUNTEREXAMPLE_FOUND"),
    "a time limit": (REPO / "examples" / "cbmc_timeout", "TIMEOUT"),
    "an inductive pass": (None, "VERIFIED_INDUCTIVE"),
    REPEATED_WITH_BLOCKS_OF_BYTES: (CORPUS / "ctl" / "m2x_loop_over_a_block", "VERIFIED_INDUCTIVE"),
}


def without_times(value):
    if isinstance(value, dict):
        return {key: without_times(item) for key, item in value.items() if key not in TIMES}
    return [without_times(item) for item in value] if isinstance(value, list) else value


def verified(root: Path, jobs: int) -> tuple[str, list[str], str]:
    run_dir = root / ".leanc" / "runs" / RUN_ID
    result = verify(root / SPEC, options=VerifyOptions(jobs=jobs), run_dir=run_dir, run_id=RUN_ID)
    text = json.dumps(without_times(json.loads((run_dir / "verification.json").read_text())), indent=1)
    files = [str(path.relative_to(run_dir)) for path in sorted(run_dir.rglob("*")) if path.is_file()]
    shutil.rmtree(run_dir)
    return CHANGES_WITH_EVERY_RUN.sub("", text), files, result.status.value


@pytest.fixture
def approved(tmp_path, needs_toolchain):
    def approve(source: Path | None) -> Path:
        root = iset_project(tmp_path, "fixed") if source is None else tmp_path / source.name
        if source is not None:
            shutil.copytree(source, root, ignore=shutil.ignore_patterns(".leanc"))
        approve_spec(load_spec(root / SPEC), SPEC, Workspace(root), approved_by="the test")
        return root

    return approve


@pytest.mark.parametrize("name", PROJECTS)
def test_the_record_and_the_files_do_not_depend_on_the_number_of_jobs(approved, monkeypatch, name):
    monkeypatch.setattr(context, "memory_budget_mb", lambda: 1 << 20)
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", LONG_ENOUGH_ON_A_BUSY_MACHINE_S)
    monkeypatch.setattr(loop_bounds, "FIRST_LOOK_S", LONG_ENOUGH_ON_A_BUSY_MACHINE_S)
    wall_clock_out_of_reach(monkeypatch)
    unused: list[tuple[str, ...]] = []
    started: list[tuple[str, ...]] = []
    pools: list[RunAhead] = []
    start, discard, run_gate = RunAhead.start, RunAhead.discard, controller._run_gate

    def gate_that_leaves_no_run(gate, ctx):
        result = run_gate(gate, ctx)
        pools.append(ctx.pool)
        assert not ctx.pool._tasks()
        return result

    def recorded_start(pool, command, *follow):
        started.append(command.argv)
        start(pool, command, *follow)

    def recorded_discard(pool, **kept):
        unused.extend(task.command.argv for task in pool._tasks())
        discard(pool, **kept)

    monkeypatch.setattr(controller, "_run_gate", gate_that_leaves_no_run)
    monkeypatch.setattr(RunAhead, "start", recorded_start)
    monkeypatch.setattr(RunAhead, "discard", recorded_discard)
    source, status = PROJECTS[name]
    root = approved(source)
    one_after_the_other = verified(root, 1)
    assert one_after_the_other[2] == status
    assert not unused
    started.clear()
    side_by_side = verified(root, MOST_JOBS)
    assert side_by_side == one_after_the_other
    assert len(started) > 10
    assert not pools[-1].idle
    assert bool(unused) == (status in ("COUNTEREXAMPLE_FOUND", "TIMEOUT") or name == REPEATED_WITH_BLOCKS_OF_BYTES)


def test_the_record_of_a_stuck_solver_does_not_depend_on_the_number_of_jobs(approved, monkeypatch):
    if find_cadical() is None:
        pytest.skip("CaDiCaL not installed")
    monkeypatch.setattr(context, "memory_budget_mb", lambda: 1 << 20)
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", LONG_ENOUGH_ON_A_BUSY_MACHINE_S)
    monkeypatch.setattr(second_solver, "PATIENCE_S", 0.3)
    monkeypatch.setattr(second_solver, "PATIENCE_PER_CPU_SECOND_BEFORE_THE_CALL", 0)
    wall_clock_out_of_reach(monkeypatch)
    root = approved(LONG_PROOF)
    one_after_the_other = verified(root, 1)
    assert one_after_the_other[2] == "VERIFIED_BOUNDED"
    assert f"{second_solver.OWN_SOLVER} was stuck and was stopped; {second_solver.CADICAL_NAME}" in one_after_the_other[0]
    assert verified(root, MOST_JOBS) == one_after_the_other


def test_the_record_of_a_first_try_that_is_stopped_does_not_depend_on_the_number_of_jobs(approved, monkeypatch):
    monkeypatch.setattr(context, "memory_budget_mb", lambda: 1 << 20)
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", LONG_ENOUGH_ON_A_BUSY_MACHINE_S)
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", 0.5)
    monkeypatch.setattr(block_size_search, "COSTLY_ARRAYS_S", 0.0)
    wall_clock_out_of_reach(monkeypatch)
    root = approved(CORPUS / "ctl" / "hb3x_text_that_grows")
    one_after_the_other = verified(root, 1)
    assert one_after_the_other[2] == "VERIFIED_BOUNDED"
    assert block_size_search.LISTED_SIZES.format(sizes="realloc: 4, 8") in one_after_the_other[0]
    assert verified(root, MOST_JOBS) == one_after_the_other


@pytest.mark.parametrize(("flags", "overlap"), [(["-Wall", "-O2"], True), (["-save-temps"], False), (["-MD"], False), (["-ftime-trace"], False)])
def test_flags_that_make_clang_write_more_files_keep_the_runs_apart(approved, tmp_path, flags, overlap):
    root = approved(CORPUS / "m" / "v11_twofile")
    spec = load_spec(root / SPEC)
    spec.compile.flags = flags
    ctx = make_context(spec, root, tmp_path / "run", VerifyOptions(jobs=MOST_JOBS))
    assert ctx.pool.starts_ahead == overlap


HUGE_FRAME = "int deep(void) { volatile char big[2 * 1048576]; big[0] = 1; return big[0]; }\n"
SMALL_FRAME = "int flat(void) { return 1; }\n"


@pytest.mark.parametrize("sources", [{"src/util_init.c": HUGE_FRAME, "src/util/init.c": SMALL_FRAME}, {"src/util_init.c": SMALL_FRAME, "src/util/init.c": HUGE_FRAME}])
def test_two_sources_with_one_safe_name_keep_their_own_stack_report(example_copy, tmp_path, needs_clang, sources):
    edits = {f"editable: [{SOURCE}]": f"editable: [{', '.join((SOURCE, *sources))}]"}
    checked = integrity_gate(example_copy, tmp_path, spec_edits=edits, extra_files=sources, options=VerifyOptions(jobs=MOST_JOBS))
    assert [found.location.file for found in by_rule(checked, "STACK_FRAME_TOO_LARGE")] == [
        rel for rel, text in sources.items() if text == HUGE_FRAME
    ]


def test_a_text_that_a_live_compile_may_read_is_not_written_again(tmp_path):
    replay = _Replay(None, "cbmc", None, [], tmp_path, Limits())
    path = replay.written("harness.i", "int a;\n")
    os.utime(path, (0, 0))
    assert replay.written("harness.i", "int a;\n") == path and path.stat().st_mtime == 0
    assert replay.written("harness.i", "int b;\n").read_text() == "int b;\n"


def test_the_number_of_jobs_comes_from_the_option_then_the_variable_then_the_machine(tmp_path, monkeypatch):
    def jobs(*arguments: str) -> int:
        return verify_options(build_parser().parse_args(["verify", SPEC, *arguments]), tmp_path).jobs

    monkeypatch.delenv(JOBS_VARIABLE, raising=False)
    assert jobs() == default_jobs()
    monkeypatch.setenv(JOBS_VARIABLE, "")
    assert jobs() == default_jobs()
    monkeypatch.setenv(JOBS_VARIABLE, "3")
    assert jobs() == 3 and jobs("--jobs", "2") == 2
    assert VerifyOptions().jobs == 1


@pytest.mark.parametrize("asked", ["0", str(MAX_JOBS + 1), "many"])
def test_an_unusable_number_of_jobs_is_a_usage_error(monkeypatch, capsys, asked):
    for arguments, variable in ((["--jobs", asked], "1"), ([], asked)):
        monkeypatch.setenv(JOBS_VARIABLE, variable)
        try:
            code = main(["verify", SPEC, *arguments])
        except SystemExit as refused:
            code = refused.code
        assert code == 2 and "--jobs" in capsys.readouterr().err
