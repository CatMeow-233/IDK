from __future__ import annotations

import os
import resource
import struct
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import harness_replay_support
import pytest
from harness_replay_support import COPIES, compiled_program, compiled_runtime, finished, record, run_compiled, run_program

from leanc.backends.cbmc.native_replay import (
    CONTRADICTION, FINISHED, NO_RESULT_CODE, NOT_STARTED_CODE, PLAN, RUNTIME_SOURCE,
)
from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, HEADER, InputKind
from leanc.backends.cbmc.replay_request import MAX_RUNS_CUT_SHORT, STOPPED_BECAUSE, NativeRun, ReplayOption, RunEndings
from leanc.toolchain.context import leanc_runtime_dir

OTHER_INPUT_CODE, IMPOSSIBLE_BOOL_CODE, OTHER_BLOCKS_CODE = 65, 69, 70
MAX_CHANGED_BYTES = 1 << 16

TYPED = record(1, b"\1" + bytes(7) + struct.pack("<Qi4x", 0x1234, 6), b"b" + b"u" * 7 + b"p.......s...pppp")


def test_a_copy_keeps_bools_and_pointers(tmp_path, needs_clang):
    body = """    struct { unsigned char flag; char *address; int number; } value;
    leanc_replay_input(1, &value, sizeof value);
    assert(value.flag <= 1 && value.address == (char *)0x1234);"""
    assert run_program(tmp_path, body, TYPED) == (FINISHED, finished(1), "")


@pytest.mark.parametrize("wanted", ["value == 6", "value == -2147483647 - 1", "value == 2147483647", "value == 91772", "value == 7", "value < 0"])
def test_copies_reach_limits_constants_and_neighbours(wanted, tmp_path, needs_clang):
    body = f"    int value;\n    leanc_replay_input(1, &value, sizeof value);\n    assert(!({wanted}));"
    code, endings, report = run_program(tmp_path, body, record(1, struct.pack("<i", 5), b"s..."), constants=(91772,))
    assert code == CONTRADICTION and endings.codes[-1] == CONTRADICTION and f"!({wanted})" in report
    identifier, _, size, value, shape = struct.unpack(f"{HEADER}i4s", endings.taken)
    assert (identifier, size, shape) == (1, 4, b"s...") and eval(wanted, {"value": value})


def test_copies_reach_powers_of_two(tmp_path, needs_clang):
    body = "    unsigned value;\n    leanc_replay_input(1, &value, sizeof value);\n    assert(value < 1024 || value & (value - 1) || value >> 31);"
    assert run_program(tmp_path, body, record(1, struct.pack("<I", 5), b"u..."))[0] == CONTRADICTION


def test_a_value_wider_than_a_word_keeps_its_sign(tmp_path, needs_clang):
    body = "    __int128 value;\n    leanc_replay_input(1, &value, sizeof value);\n    assert(value != -1);"
    assert run_program(tmp_path, body, record(1, bytes(16), b"s" + b"." * 15))[0] == CONTRADICTION


def test_a_copy_fills_only_the_start_of_very_large_memory(tmp_path, needs_clang):
    body = f"""    char *room = malloc(1 << 20), changed;
    leanc_replay_input(2, &changed, 1);
    assert(room[{MAX_CHANGED_BYTES - 1}] == 7 && room[{MAX_CHANGED_BYTES}] == 0);"""
    path = record(ALLOCATION_ID, b"\7", b"p") + record(2, b"\1", b"u")
    assert run_program(tmp_path, body, path) == (FINISHED, RunEndings((OTHER_INPUT_CODE, *finished(0).codes)), "")


FRACTION = "value > 0 && value < 99 && value != (int)value"
LARGEST = "1.7976931348623157e308"


@pytest.mark.parametrize("wanted", ["value != value", FRACTION, f"value > {LARGEST}", f"value < -{LARGEST}", "value == 3"])
def test_copies_of_floating_values_reach_fractions_infinities_and_not_a_number(wanted, tmp_path, needs_clang):
    body = f"    double value;\n    leanc_replay_input(1, &value, sizeof value);\n    assert(!({wanted}));"
    code, endings, _ = run_program(tmp_path, body, record(1, struct.pack("<d", 1.0), b"f......."))
    assert code == CONTRADICTION and len(endings.codes) > 1


@pytest.mark.parametrize("wanted", ["values[0] == 91772 && values[1] == 91772", "values[0] == 5 && values[1] == 91772"])
def test_a_copy_changes_one_value_or_several(wanted, tmp_path, needs_clang):
    body = f"    int values[2];\n    leanc_replay_input(1, values, sizeof values);\n    assert(!({wanted}));"
    code, _, _ = run_program(tmp_path, body, record(1, struct.pack("<ii", 5, 6), b"s...s..."), constants=(91772,))
    assert code == CONTRADICTION


def test_a_copy_tries_the_neighbours_of_a_value_that_cbmc_chose(tmp_path, needs_clang):
    body = "    int value;\n    leanc_replay_input(1, &value, sizeof value);\n    assert(value != 123456791);"
    assert run_program(tmp_path, body, record(1, struct.pack("<i", 123456789), b"s..."))[0] == CONTRADICTION


def test_a_copy_repeats_a_value_that_the_run_read_before(tmp_path, needs_clang):
    body = """    unsigned long values[3];
    leanc_replay_input(1, values, sizeof values);
    assert(values[0] % 3 == 0 || values[0] < 1ul << 32 || (values[0] != values[1] && values[0] != values[2]));"""
    code, _, _ = run_program(tmp_path, body, record(1, struct.pack("<QQQ", 5, 6, 7), b"u......." * 3))
    assert code == CONTRADICTION


def test_a_copy_asks_for_values_that_its_path_does_not_hold(tmp_path, needs_clang):
    body = """    char *first, *second, *other; int choice;
    leanc_replay_input(3, &choice, sizeof choice);
    if (choice != 5) {
        leanc_replay_input(1, &first, sizeof first);
        leanc_replay_input(1, &second, sizeof second);
        leanc_replay_input(1, &second, sizeof second);
        leanc_replay_input(2, &other, sizeof other);
        assert(first == (char *)10 && second == (char *)11 && other == (char *)12);
    }"""
    choice = record(3, struct.pack("<i", 5), b"s...")
    unchanged = [record(number, struct.pack("<Q", address), b"p.......") for number, address in ((1, 10), (1, 11), (2, 12))]
    code, endings, report = run_program(tmp_path, body, choice, choice + b"".join(unchanged))
    assert (code, report) == (FINISHED, "") and endings.codes[2:] == (FINISHED,) * COPIES


ONE_BYTE = record(1, b"\1", b"u")


@pytest.mark.parametrize(
    ("path", "body", "ended", "copies"),
    [
        (ONE_BYTE, "", FINISHED, COPIES),
        (ONE_BYTE, "char more; leanc_replay_input(1, &more, 1);", 63, COPIES),
        (ONE_BYTE * 2, "", 64, COPIES),
        (ONE_BYTE * 2, "char other; leanc_replay_input(2, &other, 1);", OTHER_INPUT_CODE, COPIES),
    ],
)
def test_copies_are_made_of_every_input_that_fails_no_assumption(path, body, ended, copies, tmp_path, needs_clang):
    text = f"    char value;\n    leanc_replay_input(1, &value, 1);\n    {body}"
    code, endings, _ = run_program(tmp_path, text, path)
    assert (code, endings.codes) == (FINISHED, (ended, *(FINISHED,) * copies))


def test_an_input_that_fails_an_assumption_is_copied_only_where_every_other_one_does_too(tmp_path, needs_clang):
    body = "    unsigned char value;\n    leanc_replay_input(1, &value, 1);\n    __CPROVER_assume(value < 9);\n    assert(value != 3);"
    code, endings, _ = run_program(tmp_path, body, ONE_BYTE.replace(b"\1u", b"\x99u"))
    assert (code, endings.codes[0], endings.codes[-1]) == (CONTRADICTION, 62, CONTRADICTION)
    body = body.replace("value != 3", "value != 0x98")
    code, endings, _ = run_program(tmp_path, body, ONE_BYTE.replace(b"\1u", b"\x99u"), ONE_BYTE)
    assert endings.codes[0] == 62 and set(endings.codes[1:]) <= {FINISHED, 62} and code == FINISHED


RUN_WITH_LOOKS = """    int first; float second;
    leanc_replay_input(1, &first, 4);
    lean_c_input(1, first);
    __CPROVER_assume(first != 6);
    free(malloc(4));
    leanc_replay_input(2, &second, 4);
    lean_c_float_input(2, second);
    leanc_replay_reached(2);
    for (int i = 0; i < first; i++) lean_c_looked_at(7, -i);
    lean_c_looked_at_float(8, second);
    if (first == 5) leanc_replay_reached(3);"""


def inputs_with(first: int, second: float) -> bytes:
    return record(1, struct.pack("<i", first), b"p...") + record(ALLOCATION_ID, bytes(4), b"pppp") + record(2, struct.pack("<f", second), b"f...")


def test_finished_runs_are_written_down_with_their_inputs_and_looks(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 9)
    paths = [inputs_with(-2, 1.5), inputs_with(6, 0.0), inputs_with(2, -0.0), inputs_with(200, 1.0), inputs_with(0, float("nan"))]
    code, endings, _ = run_program(tmp_path, RUN_WITH_LOOKS, *paths, options=ReplayOption.KEEPS_RUNS)
    runs = [run for run in endings.finished if not run.is_copy]
    assert code == FINISHED and endings.codes[:5] == (FINISHED, 62, FINISHED, FINISHED, FINISHED) and endings.reached == 1 << 2
    word, one, one_and_a_half, no_number = 1 << 64, 0x3FF0000000000000, 0x3FF8000000000000, 0x7FF8000000000000
    taken = [paths[at] for at in (0, 2, 3, 4)]
    assert runs[0] == NativeRun(((1, word - 2), (2, one_and_a_half)), ((8, one_and_a_half),), taken=taken[0])
    assert runs[1] == NativeRun(((1, 2), (2, 0)), ((7, 0), (7, word - 1), (8, 0)), taken=taken[1])
    assert runs[2] == NativeRun(((1, 200), (2, one)), tuple((7, -number % word) for number in range(128)), taken=taken[2])
    assert runs[3] == NativeRun(((1, 0), (2, no_number)), ((8, no_number),), taken=taken[3])
    assert len(endings.finished) == 4 + endings.codes[5:].count(FINISHED) > 4
    code, endings, _ = run_program(tmp_path, RUN_WITH_LOOKS, *paths)
    assert code == FINISHED and endings.finished == ()


def test_runs_whose_numbers_find_no_room_are_left_out(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 512)
    body = """    unsigned char value, others[1000];
    leanc_replay_input(1, &value, 1);
    leanc_replay_input(2, others, sizeof others);
    for (int i = 0; i < 128; i++) { lean_c_input(1, -1 - value); lean_c_looked_at(1000000 + i, -1 - value); }"""
    path = record(1, b"\1", b"u") + record(2, bytes(1000), b"u" * 1000)
    code, endings, _ = run_program(tmp_path, body, path, options=ReplayOption.KEEPS_RUNS)
    assert code == FINISHED and endings.codes.count(FINISHED) == 513 and 200 < len(endings.finished) < 513
    assert {(len(run.inputs), len(run.looks), run.is_cut) for run in endings.finished} == {(128, 128, True)}


def test_a_run_whose_inputs_cannot_be_written_down_is_left_out(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    body = "    int size;\n    leanc_replay_input(1, &size, 4);\n    lean_c_looked_at(1, *(char *)malloc(size));"
    paths = [record(1, struct.pack("<i", size), b"s...") + record(ALLOCATION_ID, bytes(size), b"p" * size) for size in (1 << 19, 100)]
    _, endings, _ = run_program(tmp_path, body, *paths, options=ReplayOption.KEEPS_RUNS)
    assert endings.codes == (FINISHED, FINISHED) and [run.taken for run in endings.finished] == paths[1:]


TAKES_EVERY_KIND_OF_INPUT = """    int first; double second;
    leanc_replay_input(1, &first, sizeof first);
    char *block = malloc((unsigned)first % 300), *cleared = calloc(3, 5);
    if (block == NULL) { lean_c_looked_at(9, 1); return 0; }
    leanc_replay_input(2, &second, sizeof second);
    for (int i = 0; i < first % 300 && i < 9; i++) lean_c_looked_at(1, block[i]);
    block = realloc(block, 400);
    lean_c_looked_at_float(2, second);
    lean_c_looked_at(3, (block != NULL) + 2 * (cleared != NULL));"""


def test_a_finished_run_is_repeated_from_the_inputs_that_it_took(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 40)
    program = compiled_program(tmp_path, TAKES_EVERY_KIND_OF_INPUT, compiled_runtime(tmp_path))
    grown = record(ALLOCATION_ID, kind=InputKind.UNKNOWN)
    first, second = record(1, struct.pack("<i", 5), b"s..."), record(2, struct.pack("<d", 1.5), b"f.......")
    filled = first + record(ALLOCATION_ID, b"abcde", b"sssss") + grown + second + grown
    empty = first + record(ALLOCATION_ID, kind=InputKind.NULL_POINTER) + grown
    _, once, _ = run_compiled(program, "", filled, empty, options=ReplayOption.KEEPS_RUNS)
    assert len({run.looks for run in once.finished}) > 20 and {run.is_copy for run in once.finished} == {False, True}
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    for place, runs in ((0, once.finished[:32]), (3, once.finished[-32:])):
        _, again, _ = run_compiled(program, "", *(run.taken for run in runs), options=ReplayOption.KEEPS_RUNS, place=place)
        assert [(run.inputs, run.looks, run.taken) for run in again.finished] == [(run.inputs, run.looks, run.taken) for run in runs]


ADDRESSES_OF_EVERY_KIND = """    int here;
    void *blocks[] = { &here, malloc(1), malloc(200), malloc(100000), calloc(5, 5), realloc(malloc(7), 30) };
    for (int i = 0; i < 6; i++) lean_c_looked_at(i, (unsigned long)blocks[i] % 65536);"""


def test_the_stack_and_the_heap_lie_elsewhere_at_another_place(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    program = compiled_program(tmp_path, ADDRESSES_OF_EVERY_KIND, compiled_runtime(tmp_path))
    path = b"".join(record(ALLOCATION_ID, bytes(size), b"p" * size) for size in (1, 200, 100000))
    path += record(ALLOCATION_ID, kind=InputKind.UNKNOWN) + record(ALLOCATION_ID, bytes(7), b"p" * 7) + record(ALLOCATION_ID, kind=InputKind.UNKNOWN)
    seen = []
    for place in range(8):
        _, endings, _ = run_compiled(program, "", path, options=ReplayOption.KEEPS_RUNS, place=place)
        (run,) = endings.finished
        seen.append([number for _, number in run.looks])
    assert all(len(set(numbers)) > 2 for numbers in zip(*seen, strict=True)), seen


def test_every_path_is_replayed_where_the_request_asks_for_it(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    body = "    unsigned char value;\n    leanc_replay_input(1, &value, 1);\n    assert(value != 7);"
    paths = [record(1, bytes([value]), b"u") for value in (7, 1, 7, 2)]
    _, endings, _ = run_program(tmp_path, body, *paths, options=ReplayOption.REPLAYS_EVERY_PATH)
    assert endings.codes == (CONTRADICTION, FINISHED, CONTRADICTION, FINISHED)
    assert run_program(tmp_path, body, *paths)[1].codes == (CONTRADICTION,)


def test_an_allocation_fails_in_a_copy_only_where_its_path_fails_one(tmp_path, needs_clang):
    body = """    int fails;
    leanc_replay_input(1, &fails, sizeof fails);
    char *first = malloc(4), *second = calloc(1, 4);
    assert(first != NULL && (second == NULL) == (fails < 0));
    __CPROVER_assume(first[0] == 3);"""
    one = record(ALLOCATION_ID, bytes([3, 3, 3, 3]), b"pppp")
    failing = record(1, struct.pack("<i", -1), b"p...") + one + record(ALLOCATION_ID, kind=InputKind.NULL_POINTER) + record(2, b"\1", b"u")
    succeeding = record(1, struct.pack("<i", 1), b"p...") + one + record(ALLOCATION_ID, kind=InputKind.UNKNOWN) + record(2, b"\1", b"u")
    body += "\n    char last;\n    leanc_replay_input(2, &last, sizeof last);"
    assert run_program(tmp_path, body, failing, succeeding) == (FINISHED, finished(2), "")


def test_a_run_that_is_cut_while_it_reports_is_a_contradiction(tmp_path, needs_clang):
    body = "    __asan_on_error();\n    for (;;) { }"
    code, endings, _ = run_program(tmp_path, body, b"", run_s=0.2)
    assert code == CONTRADICTION and endings.codes == (CONTRADICTION,)


def test_every_input_runs_in_its_own_process(tmp_path, needs_clang):
    body = """    static int runs;
    int value;
    leanc_replay_input(1, &value, sizeof value);
    assert(++runs == 1);
    if (value % 3 == 0) _Exit(0);
    if (value % 3 == 1) exit(0);"""
    code, endings, report = run_program(tmp_path, body, record(1, struct.pack("<i", 5), b"s..."))
    counted = Counter(endings.codes)
    assert (code, report) == (FINISHED, "") and counted.keys() == {FINISHED, NO_RESULT_CODE}
    assert counted[NO_RESULT_CODE] > MAX_RUNS_CUT_SHORT and NOT_STARTED_CODE not in counted


@pytest.mark.parametrize(
    ("ends", "how"),
    [
        ("abort();", "signal 6"), ("raise(SIGABRT);", "signal 6"), ("raise(SIGTRAP);", "signal 5"), ("exit(1);", "exit status 1"),
        ("_Exit(200);", "exit status 200"), ("exit(60);", "exit status 60"), ("exit(256 + 61);", "exit status 61"), ("exit(67);", "exit status 67"),
        ('__asm__ volatile("syscall" : : "a"(60), "D"(9) : "rcx", "r11", "memory");', "exit status 9"),
    ],
)
def test_a_run_that_ends_itself_with_a_failure_is_a_contradiction(ends, how, tmp_path, needs_clang):
    ended = run_program(tmp_path, f"    {ends}", b"", before_main="#include <signal.h>\n")
    assert ended == (CONTRADICTION, RunEndings((CONTRADICTION,)), f"LEANC-REPLAY-ENDED {how}\n")


@pytest.mark.parametrize("ends", ["exit(0);", "_Exit(256);", "raise(SIGKILL);", "raise(SIGTERM);"])
def test_a_run_that_ends_itself_otherwise_has_no_result(ends, tmp_path, needs_clang):
    code, endings, report = run_program(tmp_path, f"    {ends}", b"", before_main="#include <signal.h>\n")
    assert (code, endings.codes, report) == (FINISHED, (NO_RESULT_CODE,), "")


def test_the_runtime_calls_nothing_that_the_program_can_define(tmp_path, needs_clang):
    listed = subprocess.run(["nm", "-u", "-P", compiled_runtime(tmp_path)], check=True, capture_output=True, text=True).stdout
    names = {line.split()[0] for line in listed.splitlines()}
    assert names == {
        "__real_main", "__real_malloc", "__real_calloc", "__real_realloc",
        "__sanitizer_set_report_fd", "__sanitizer_set_death_callback", "__ubsan_get_current_report_data",
    }


@pytest.mark.parametrize(("before", "ending"), [("", CONTRADICTION), ("free(malloc(1));", IMPOSSIBLE_BOOL_CODE)])
def test_a_bool_with_another_byte_is_no_finding_where_a_copy_fills_memory_of_malloc(before, ending, tmp_path, needs_clang):
    body = f"""    {before}
    _Bool flag;
    leanc_replay_input(1, &flag, 1);
    assert(flag == 0 || flag == 1);"""
    path = record(ALLOCATION_ID, b"\0", b"u") + record(1, b"\1", b"u")
    code, endings, _ = run_program(tmp_path, body, path if before else record(1, b"\1", b"u"), plan=PLAN)
    assert ending in endings.codes[1:] and (code == CONTRADICTION) == (ending == CONTRADICTION)


def test_a_bool_that_cbmc_itself_gives_another_byte_in_memory_of_malloc_is_a_finding(tmp_path, needs_clang):
    body = "    _Bool *flag = malloc(1);\n    assert(*flag == 0 || *flag == 1);"
    code, endings, _ = run_program(tmp_path, body, record(ALLOCATION_ID, b"\2", b"u"), plan=PLAN)
    assert (code, endings.codes) == (CONTRADICTION, (CONTRADICTION,))


@pytest.mark.parametrize("never_ends", ["for (;;) { }", "pause();"])
def test_no_run_starts_after_the_time_limit_of_the_whole_step(never_ends, tmp_path, needs_clang):
    started = time.monotonic()
    ended = run_program(tmp_path, never_ends, record(1, b"\1", b"u"), record(1, b"\2", b"u"), run_s=30, total_s=0.2)
    assert ended == (FINISHED, RunEndings((NO_RESULT_CODE, NOT_STARTED_CODE)), "") and time.monotonic() - started < 30
    assert run_program(tmp_path, "", record(1, b"\1", b"u"), total_s=0)[1] == RunEndings((NOT_STARTED_CODE,))


def test_a_run_that_waits_for_ever_ends_at_its_own_limit(tmp_path, needs_clang):
    code, endings, _ = run_program(tmp_path, "pause();", b"", b"", run_s=0.1)
    assert (code, endings.codes) == (FINISHED, (NO_RESULT_CODE, NO_RESULT_CODE))


def _runs_of(program: Path) -> list[str]:
    return [entry.name for entry in Path("/proc").glob("[0-9]*") if os.path.realpath(entry / "exe") == str(program)]


def test_a_run_ends_when_the_process_that_watches_it_is_killed(tmp_path, monkeypatch, needs_clang):
    program = compiled_program(tmp_path, "for (;;) { }", compiled_runtime(tmp_path))
    monkeypatch.setattr(harness_replay_support, "PROGRAM_TIMEOUT_S", 1)
    with pytest.raises(subprocess.TimeoutExpired):
        run_compiled(program, "", b"", run_s=30.0, total_s=30.0)
    deadline = time.monotonic() + 10
    while _runs_of(program) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert _runs_of(program) == []


def cpu_seconds_of_children() -> float:
    used = resource.getrusage(resource.RUSAGE_CHILDREN)
    return used.ru_utime + used.ru_stime


def runtime_without_a_wall_limit(tmp_path: Path) -> str:
    text = (leanc_runtime_dir() / RUNTIME_SOURCE).read_text(encoding="utf-8")
    source = tmp_path / RUNTIME_SOURCE
    source.write_text(text.replace("WALL_TIME_PER_CPU_TIME = 4,", "WALL_TIME_PER_CPU_TIME = 1000,"), encoding="utf-8")
    assert source.read_text(encoding="utf-8") != text
    return compiled_runtime(tmp_path, source)


def test_the_limits_of_one_run_and_of_all_runs_count_cpu_seconds(tmp_path, needs_clang):
    body = "for (;;) { }"
    program = compiled_program(tmp_path, body, runtime_without_a_wall_limit(tmp_path))
    before = cpu_seconds_of_children()
    ended = run_compiled(program, body, b"", b"", b"", run_s=1.0, total_s=1.2)
    assert ended == (FINISHED, RunEndings((NO_RESULT_CODE, NO_RESULT_CODE, NOT_STARTED_CODE)), "")
    assert cpu_seconds_of_children() - before < 1.7


BUSY_PROCESSES = 3
A_FIFTH_OF_A_SECOND = "    long clock(void);\n    while (clock() < 200000) { }"


@pytest.mark.alone
def test_runs_beside_busy_processes_are_completed_as_on_a_quiet_machine(tmp_path, needs_clang):
    processors = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {min(processors)})
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(BUSY_PROCESSES)]
    try:
        started = time.monotonic()
        code, endings, _ = run_program(tmp_path, A_FIFTH_OF_A_SECOND, b"", b"", b"", run_s=0.5, total_s=2.0)
        assert (code, endings.codes) == (FINISHED, (FINISHED,) * 3)
        assert time.monotonic() - started > 1.0
    finally:
        os.sched_setaffinity(0, processors)
        for process in busy:
            process.kill()
            process.wait()


@pytest.mark.parametrize("cut", [0, 20, -1])
def test_a_request_that_is_not_whole_has_no_result(cut, tmp_path, needs_clang):
    assert run_program(tmp_path, "", record(1, b"\1", b"u"), cut=cut) == (NO_RESULT_CODE, RunEndings(), "")


MANY_INPUTS = 4000
SUM_OF_MANY = f"""    int total = 0;
    for (int i = 0; i < {MANY_INPUTS}; i++) {{
        int value;
        leanc_replay_input(1, &value, sizeof value);
        total += value & 1;
    }}
    assert(total <= {MANY_INPUTS});"""


def test_a_copy_reads_many_inputs_in_time(tmp_path, needs_clang):
    path = b"".join(record(1, struct.pack("<i", number), b"s...") for number in range(MANY_INPUTS))
    code, endings, _ = run_program(tmp_path, SUM_OF_MANY, path, total_s=15.0)
    assert code == FINISHED and Counter(endings.codes) == {FINISHED: 1 + COPIES}


def test_a_copy_that_asks_for_an_input_with_a_number_too_large_has_no_result(tmp_path, needs_clang):
    code, endings, _ = run_program(tmp_path, "    char value;\n    leanc_replay_input(4096, &value, 1);", record(4096, b"a", b"s"))
    assert code == FINISHED and Counter(endings.codes) == {FINISHED: 1, NO_RESULT_CODE: COPIES}


FREED_BLOCK, KEPT_BLOCK, UNSET_BLOCK = record(ALLOCATION_ID, b"\7", b"u"), record(ALLOCATION_ID, b"\5\6", b"uu"), record(ALLOCATION_ID, kind=InputKind.UNKNOWN)
NO_BLOCK, OTHER_KEPT_BLOCK = record(ALLOCATION_ID, kind=InputKind.NULL_POINTER), record(ALLOCATION_ID, b"\10\6", b"uu")
ONLY_THE_KEPT_BLOCK = """    char *kept = malloc(2), next;
    leanc_replay_input(1, &next, 1);
    assert(next == 1 && ({expected}));"""


@pytest.mark.parametrize(
    ("before", "expected", "ended"),
    [
        (FREED_BLOCK, "kept[0] == 5", FINISHED),
        (FREED_BLOCK * 2, "kept[0] == 5", FINISHED),
        (b"", "kept[0] == 5", FINISHED),
        (OTHER_KEPT_BLOCK, "kept[0] == 8 || kept[0] == 5", OTHER_BLOCKS_CODE),
        (UNSET_BLOCK, "kept[0] == 0 || kept[0] == 5", OTHER_BLOCKS_CODE),
        (NO_BLOCK, "kept == NULL || kept[0] == 5", OTHER_BLOCKS_CODE),
    ],
    ids=["one", "two", "none", "same size", "cleared", "failed"],
)
def test_a_build_without_a_block_still_gets_the_other_inputs(before, expected, ended, tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    body = ONLY_THE_KEPT_BLOCK.format(expected=expected)
    path = before + KEPT_BLOCK + FREED_BLOCK + ONE_BYTE + FREED_BLOCK
    code, endings, report = run_program(tmp_path, body, path, options=ReplayOption.BLOCKS_MAY_BE_REMOVED)
    assert (code, endings.codes, report) == (FINISHED, (ended,), "")
    code, endings, _ = run_program(tmp_path, body, path)
    assert (code, endings.codes) == (FINISHED, (OTHER_INPUT_CODE,))


@pytest.mark.parametrize("wrong_for", [5, 8])
@pytest.mark.parametrize("assumed", ["1", "kept[0] == {wrong_for}"])
def test_a_build_without_one_of_two_like_blocks_runs_with_both(wrong_for, assumed, tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    assumption = f"    __CPROVER_assume({assumed.format(wrong_for=wrong_for)});\n    assert"
    body = ONLY_THE_KEPT_BLOCK.format(expected=f"kept[0] != {wrong_for}").replace("    assert", assumption)
    code, _, report = run_program(tmp_path, body, OTHER_KEPT_BLOCK + KEPT_BLOCK + ONE_BYTE, options=ReplayOption.BLOCKS_MAY_BE_REMOVED)
    assert code == CONTRADICTION and f"kept[0] != {wrong_for}" in report


OF_THE_HARNESS = 4
BLOCK_OF_THE_HARNESS = struct.pack(HEADER, ALLOCATION_ID, OF_THE_HARNESS, 2) + b"\5\6uu"
CLEARED_BY_THE_HARNESS = struct.pack(HEADER, ALLOCATION_ID, InputKind.UNKNOWN | OF_THE_HARNESS, 0)
TWO_BLOCKS_OF_THE_HARNESS = """    char *cleared = leanc_harness_calloc(3, 1), *kept = leanc_harness_malloc(2), next;
    leanc_replay_input(1, &next, 1);
    assert(next == 1 && cleared[2] == 0 && kept[0] == 5 && kept[1] == 6);"""
ASKED_BY_THE_HARNESS = "void *leanc_harness_malloc(size_t); void *leanc_harness_calloc(size_t, size_t);\n"


@pytest.mark.parametrize("same_size", [True, False])
@pytest.mark.parametrize("removed", [KEPT_BLOCK, UNSET_BLOCK, NO_BLOCK], ids=["filled", "cleared", "failed"])
def test_a_block_of_the_harness_is_not_given_the_record_of_a_removed_one(removed, same_size, tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    removed = removed if same_size else FREED_BLOCK + removed
    path = removed + CLEARED_BY_THE_HARNESS + removed + BLOCK_OF_THE_HARNESS + removed + ONE_BYTE
    options = ReplayOption.BLOCKS_MAY_BE_REMOVED
    ended = run_program(tmp_path, TWO_BLOCKS_OF_THE_HARNESS, path, before_main=ASKED_BY_THE_HARNESS, options=options)
    assert ended == (FINISHED, RunEndings((OTHER_BLOCKS_CODE if removed.endswith(NO_BLOCK) else FINISHED,)), "")


def test_a_block_that_the_recorded_run_did_not_ask_for_is_not_taken_from_the_harness(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 0)
    body, options = "    return malloc(2) == NULL;", ReplayOption.BLOCKS_MAY_BE_REMOVED
    assert run_program(tmp_path, body, BLOCK_OF_THE_HARNESS, options=options)[1].codes == (OTHER_INPUT_CODE,)
    assert "optimiser removed" in STOPPED_BECAUSE[OTHER_BLOCKS_CODE]


def test_a_kept_run_tells_the_blocks_of_the_harness_from_the_others(tmp_path, monkeypatch, needs_clang):
    monkeypatch.setattr(harness_replay_support, "COPIES", 1)
    body = f"    free(malloc(2));\n{TWO_BLOCKS_OF_THE_HARNESS.partition('assert')[0]}"
    path = KEPT_BLOCK + UNSET_BLOCK + KEPT_BLOCK + ONE_BYTE
    _, endings, _ = run_program(tmp_path, body, path, before_main=ASKED_BY_THE_HARNESS, options=ReplayOption.KEEPS_RUNS)
    exact, copy = endings.finished
    assert exact.taken == KEPT_BLOCK + CLEARED_BY_THE_HARNESS + BLOCK_OF_THE_HARNESS + ONE_BYTE
    assert copy.is_copy and len(copy.taken) == len(exact.taken) and copy.taken[4] == 0 and copy.taken[20 + 4] == InputKind.UNKNOWN | OF_THE_HARNESS
