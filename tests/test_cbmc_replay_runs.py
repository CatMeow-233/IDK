from __future__ import annotations

import struct
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from native_replay_support import BIASED_HEADER, BIASED_SOURCE, OWN_END, SIMPLE, replay_project, replayed

from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc import native_replay, replay_request, run_cbmc
from leanc.backends.cbmc.argv import COVER_MODES, PATH_MODES
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.native_replay import NO_RESULT, NOT_STARTED, NOT_TAKEN_OVER, STOPPED_BECAUSE
from leanc.backends.cbmc.replay_inputs import HEADER as RECORD
from leanc.backends.cbmc.replay_inputs import InputKind, replay_inputs
from leanc.backends.cbmc.replay_request import ReplayLimits
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome

ONE_VALUE = SIMPLE.replace("value > 0 && value < 9", "value == 4")
FULL_VALUE = 4
UNKNOWN_INPUT = 99


def passed(result: StageResult) -> StageResult:
    assert result.outcome is Outcome.PASS, result.summary
    return result


def finished(result: StageResult) -> int:
    return replayed(result)["inputs"] - sum(replayed(result)["not_completed"].values())


def with_id(identifier: int, value: bytes) -> bytes:
    return struct.pack(RECORD, identifier, InputKind.BYTES, len(value)) + value + b"s".ljust(len(value), b".")


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        (lambda identifier, value: with_id(UNKNOWN_INPUT, value), 65),
        (lambda identifier, value: with_id(identifier, value + bytes(4)), 65),
        (lambda identifier, value: with_id(identifier, value) * 2, 64),
        (lambda identifier, value: b"", 63),
    ],
    ids=["another id", "another size", "one record more", "no record"],
)
def test_a_record_that_does_not_fit_its_call_is_not_completed(changed, code, tmp_path, monkeypatch, needs_toolchain):
    def with_changed_record(trace, sites):
        read = replay_inputs(trace, sites)
        identifier, kind, size = struct.unpack_from(RECORD, read.data)
        assert (kind, size) == (InputKind.BYTES, FULL_VALUE)
        return replace(read, data=changed(identifier, read.data[-2 * size : -size]))

    monkeypatch.setattr(native_replay, "replay_inputs", with_changed_record)
    result = passed(run_cbmc(replay_project(tmp_path, ONE_VALUE)))
    assert STOPPED_BECAUSE[code] in replayed(result)["not_completed"] and finished(result) == 0


LARGE_BUFFER = """static int kind(unsigned char letter)
{
    switch (letter) {
    case 1: return 5;
    case 2: return 6;
    case 3: return 7;
    case 4: return 8;
    default: return 9;
    }
}
int main(void)
{
    unsigned char text[1024];
    int found = kind(text[1000]);
    LEANC_REACH("called");
    assert(twice(found) == found + found);
    return 0;
}
"""
WITH_AN_UNUSED_FUNCTION = '#include "p.h"\nint twice(int value)\n{\n    return value * 2;\n}\nint unused(void)\n{\n    return 1;\n}\n'
UNREACHED = {"files": {"src/p.c": {"functions": ["unused"], "lines": []}}}


@pytest.mark.parametrize(
    ("cut_at_bytes", "covering_runs", "inputs"),
    [(16 << 20, {"paths"}, 5), (1 << 19, {*PATH_MODES}, 2), (1024, {*COVER_MODES}, 1)],
    ids=["whole", "cut in the paths", "cut before the goals"],
)
def test_the_printed_paths_do_not_cost_the_list_of_unreached_code(
    cut_at_bytes, covering_runs, inputs, tmp_path, monkeypatch, needs_toolchain
):
    monkeypatch.setattr(cbmc_gate, "MAX_PATHS_BYTES", cut_at_bytes)
    ctx = replay_project(tmp_path, LARGE_BUFFER, WITH_AN_UNUSED_FUNCTION)
    result = passed(run_cbmc(ctx))
    assert result.details["unreached_code"] == UNREACHED
    assert set(result.details["argv"]) == {"verify", "vacuity", *covering_runs}
    assert finished(result) >= inputs
    assert all((ctx.raw_dir / f"cbmc-{mode}.json").stat().st_size <= cut_at_bytes for mode in covering_runs & {*PATH_MODES})


def test_the_run_that_prints_the_paths_never_gets_the_full_time_limit(tmp_path, monkeypatch):
    asked = {}

    def without_an_answer(self, mode, selected=(), limits=None):
        asked[mode] = limits.timeout_s
        run = SimpleNamespace(output=SimpleNamespace(goals=None, errors=[]), proc=SimpleNamespace(timed_out=True, output_truncated=False))
        return run, ToolProblem(Outcome.TIMEOUT, "stopped")

    monkeypatch.setattr(CbmcGate, "execute_checked", without_an_answer)
    monkeypatch.setattr(cbmc_gate, "reason_not_to_replay", lambda ctx: None)
    gate = CbmcGate.start(replay_project(tmp_path, SIMPLE, coverage=True, timeout_s=40))
    verify_run = SimpleNamespace(proc=SimpleNamespace(cpu_s=1.0, earlier=()))
    _, problem = cbmc_gate._covering_run(gate, verify_run, gate.limits)
    assert asked == {**dict.fromkeys(PATH_MODES, cbmc_gate.UNREACHED_CODE_MIN_TIMEOUT_S), "coverage": 40.0} and problem is not None


def test_a_path_that_only_the_probe_run_gives_is_replayed(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(cbmc_gate, "reason_not_to_replay", lambda ctx: "no covering paths")
    result = passed(run_cbmc(replay_project(tmp_path, ONE_VALUE)))
    assert set(result.details["argv"]) == {"verify", "vacuity", "coverage"}
    assert replayed(result)["inputs"] == 1 and finished(result) == 1


def test_the_editable_sources_are_built_with_the_flags_of_the_build(tmp_path, needs_toolchain):
    source = '#include "p.h"\nint twice(int value)\n{\n    char letter = (char)200;\n    return value * 2 + (letter != 200);\n}\n'
    result = passed(run_cbmc(replay_project(tmp_path, ONE_VALUE, source, flags=("-funsigned-char",))))
    assert finished(result) >= 1


def test_an_uninitialised_variable_of_editable_code_holds_the_same_bytes_in_every_run(tmp_path, needs_toolchain):
    source = '#include "p.h"\nint twice(int value)\n{\n    volatile unsigned left;\n    return value * 2 + (BIAS != 0 && left != 0xAAAAAAAAu);\n}\n'
    result = passed(run_cbmc(replay_project(tmp_path, OWN_END + ONE_VALUE, source, BIASED_HEADER)))
    assert finished(result) >= 1


def test_an_exit_before_the_end_of_main_is_not_completed(tmp_path, needs_toolchain):
    source = '#include "p.h"\n#include <stdlib.h>\nint twice(int value)\n{\n    if (BIAS != 0) exit(0);\n    return value * 2;\n}\n'
    result = passed(run_cbmc(replay_project(tmp_path, OWN_END + ONE_VALUE, source, BIASED_HEADER)))
    assert NO_RESULT in replayed(result)["not_completed"] and finished(result) == 0


TIME_TO_FILL_THE_MEMORY_S = 60.0
MORE_THAN_THE_MEMORY_LIMIT = """int main(void)
{
    size_t size = nondet_size_t();
    LEANC_ASSUME(size >= (size_t)3 << 30 && size < ((size_t)3 << 30) + 16);
    char *room = malloc(size);
    room[0] = 1;
    LEANC_REACH("called");
    assert(twice(room[0]) == 2);
    return 0;
}
"""


def test_a_run_ends_at_the_memory_limit(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "RUN_LIMIT_S", TIME_TO_FILL_THE_MEMORY_S)
    monkeypatch.setattr(native_replay, "BUDGET_S", 2 * TIME_TO_FILL_THE_MEMORY_S)
    ctx = replay_project(tmp_path, MORE_THAN_THE_MEMORY_LIMIT)
    assert ctx.spec.tests.memory_mb <= 1024
    stopped = replayed(passed(run_cbmc(ctx)))["not_completed"]
    assert NO_RESULT in stopped and NOT_TAKEN_OVER not in stopped


def test_more_inputs_than_the_limit_are_not_started(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(replay_request, "MAX_PATHS", 1)
    result = passed(run_cbmc(replay_project(tmp_path, SIMPLE)))
    assert replayed(result)["not_completed"][NOT_STARTED] == replayed(result)["inputs"] - 1 > 0


def test_no_input_is_started_when_the_time_is_up(tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, "ReplayLimits", lambda memory_mb, run_s, total_s: ReplayLimits(memory_mb, run_s, 0.0))
    monkeypatch.setattr(native_replay, "TIME_TO_REPORT_S", 20.0)
    found = replayed(passed(run_cbmc(replay_project(tmp_path, SIMPLE))))
    assert found["not_completed"] == {NOT_STARTED: found["inputs"]} and found["changed_copies"]["inputs"] == 0


def test_the_time_for_the_build_does_not_count_against_the_runs(tmp_path, monkeypatch, needs_toolchain):
    build = native_replay._Replay.build

    def slow_build(replay):
        time.sleep(native_replay.BUDGET_S + 0.5)
        return build(replay)

    monkeypatch.setattr(native_replay, "BUDGET_S", 3.0)
    monkeypatch.setattr(native_replay._Replay, "build", slow_build)
    result = run_cbmc(replay_project(tmp_path, OWN_END + ONE_VALUE.replace("== 4", "== 7"), BIASED_SOURCE, BIASED_HEADER))
    assert result.outcome is Outcome.INCONCLUSIVE and "nondet_int()=7" in result.summary
