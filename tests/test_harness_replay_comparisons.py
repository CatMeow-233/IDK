from __future__ import annotations

import struct
from collections import Counter
from functools import partial
from pathlib import Path

import pytest
from harness_replay_support import COPIES, finished, record, run_program

from leanc.backends.cbmc.native_replay import CONTRADICTION, FINISHED, NOT_STARTED_CODE, PLAN, REPORTS_COMPARISONS
from leanc.backends.cbmc.replay_inputs import ALLOCATION_ID, HEADER, InputKind

follow = partial(run_program, flags=REPORTS_COMPARISONS)
ASSUMPTION_FAILED, INPUT_MISSING = 62, 63
COPIES_AT_RANDOM = 256
UNSEEN_CHECK = '__attribute__((no_sanitize("coverage"))) static void differs(long one, long other) { assert(one != other); }\n'
TAKE = "    leanc_replay_input({number}, &{name}, sizeof {name});\n"
VALUES = "    unsigned first, second;\n    int number;\n    unsigned long wide;\n    unsigned char bytes[12];\n" + "".join(
    TAKE.format(number=number, name=name) for number, name in enumerate(("first", "second", "number", "wide", "bytes"), start=1)
)
PATH = b"".join(
    record(number, content, shape)
    for number, (content, shape) in enumerate(
        (
            (struct.pack("<I", 1000), b"u..."),
            (struct.pack("<I", 77), b"u..."),
            (struct.pack("<i", -3), b"s..."),
            (struct.pack("<Q", 5), b"u......."),
            (bytes(range(12)), b"u" * 12),
        ),
        start=1,
    )
)
FIELD = "bytes[4] + 256u * bytes[5] + 65536u * bytes[6]"
MIXED = "(wide ^ wide >> 13)"
SUM = "(unsigned char)(bytes[0] + bytes[1] + bytes[2] + bytes[3] + bytes[4])"


@pytest.mark.parametrize(
    "wanted",
    [
        "first * 31 + second == 91234567",
        "first - second == 0x7fffff01u",
        "first * 3 == 1",
        "wide * 0x9e3779b97f4a7c15u == 0x0123456789abcdefu",
        "number / 1000 == 45123",
        MIXED + " == 0x9e3a7b51c4d2e6f1u",
        "first >> 24 == 0xc3 && (first & 0xffffff) == 0x1234ab",
        "first >> 4 == 0x1234 && second >> 4 == 0x4321",
        "first >> 8 == 0x1234 && second >> 8 == 0x4321 && number >> 8 == 77",
        FIELD + " == 0xa1b2c3u",
        f"({FIELD}) * 3 == 0x120ed0u",
        "bytes[0] * 1000 + bytes[1] * 100 + bytes[2] * 10 + bytes[3] == 204871",
        "first == second && second == 0xdeadbee0u",
        SUM + " == bytes[5] && bytes[2] == 0xee && bytes[0] == 0x5a",
    ],
)
def test_a_value_computed_from_the_inputs_is_reached(wanted, tmp_path, needs_clang):
    code, endings, _ = follow(tmp_path, f"{VALUES}    assert(!({wanted}));", PATH)
    assert code == CONTRADICTION and len(endings.codes) > 1
    assert run_program(tmp_path, f"{VALUES}    assert(!({wanted}));", PATH)[0] == FINISHED


@pytest.mark.parametrize(
    "wanted",
    ['memcmp(bytes, "\\x91\\x02\\xfe\\x7f\\x33\\x80\\x61", 7) == 0', 'strncmp((char *)bytes, "--limit=x", 8) == 0', 'strcmp((char *)bytes, "on") == 0'],
)
def test_the_text_that_a_library_function_compares_is_reached(wanted, tmp_path, needs_clang):
    code, endings, _ = run_program(tmp_path, f"{VALUES}    assert(!({wanted}));", PATH)
    assert code == CONTRADICTION and len(endings.codes) > 1


def test_comparisons_that_hold_already_take_no_place_among_those_to_solve(tmp_path, needs_clang):
    holds = "\n    if (bytes[0] != 0) second = 1;" * 20
    body = f"{VALUES}    int found = {MIXED} == 0x9e3a7b51c4d2e6f1u;{holds}\n    assert(!found);"
    assert follow(tmp_path, body, PATH)[0] == CONTRADICTION


STATES = """    int state = 0;
    for (int i = 0; i < 12; i++) {
        switch (state) {
        case 0: state = bytes[i] == 0xC5; break;
        case 1: if (bytes[i] == 0x19) state = 2; break;
        case 2: if (bytes[i] == 0xE7) state = 3; break;
        default: assert(number != 70017);
        }
    }"""


def test_the_states_of_a_machine_are_reached_one_after_the_other(tmp_path, needs_clang):
    assert follow(tmp_path, VALUES + STATES, PATH)[0] == CONTRADICTION
    assert run_program(tmp_path, VALUES + STATES, PATH)[0] == FINISHED


CHECKSUM = """    unsigned crc = 0xffff;
    for (int i = 0; i < 6; i++) {
        crc ^= bytes[i] * 256u;
        for (int bit = 0; bit < 8; bit++) crc = (crc & 0x8000 ? crc * 2 ^ 0x1021 : crc * 2) & 0xffff;
    }
    assert(!(crc == bytes[6] * 256u + bytes[7] && bytes[2] == 0x99 && bytes[4] == 0x37));"""


def test_a_field_behind_a_checksum_is_reached(tmp_path, needs_clang):
    assert follow(tmp_path, VALUES + CHECKSUM, PATH)[0] == CONTRADICTION


HASH = """    unsigned hash = 2166136261u;
    for (int i = 0; i < 12; i++) { hash = (hash ^ bytes[i]) * 16777619u; hash ^= hash >> 15; }
    if (hash == 0x12345678) second = 1;
"""


def test_a_comparison_that_cannot_be_predicted_costs_few_copies(tmp_path, needs_clang):
    stages = " && ".join(f"bytes[{at}] * 3 == {3 * (200 - at)}" for at in range(11, 5, -1))
    assert follow(tmp_path, f"{VALUES}{HASH}    assert(!({stages}));", PATH)[0] == CONTRADICTION


def test_a_run_that_only_came_nearer_is_not_changed_bit_by_bit(tmp_path, needs_clang):
    body = "    unsigned value;\n    leanc_replay_input(1, &value, sizeof value);\n    if (value * value == 3000000) value = 0;"
    code, endings, _ = follow(tmp_path, body, record(1, struct.pack("<I", 1000), b"u..."))
    assert code == FINISHED and 0 < endings.from_comparisons < 100


def test_a_case_of_a_switch_is_reached(tmp_path, needs_clang):
    body = VALUES + "    switch (first ^ 0x5a5a5a5a) {\n    case 0x01020304: assert(0);\n    default: break;\n    }"
    assert follow(tmp_path, body, PATH)[0] == CONTRADICTION


@pytest.mark.parametrize("border", ["first > 99999", "first < 100001", "first >= 100001", "first <= 99999"])
def test_the_neighbours_of_a_border_are_tried(border, tmp_path, needs_clang):
    body = f"{VALUES}    if ({border}) second = 0;\n    differs(first, 100000);"
    assert follow(tmp_path, body, PATH, before_main=UNSEEN_CHECK)[0] == CONTRADICTION


def test_an_index_reaches_the_end_of_its_array(tmp_path, needs_clang):
    body = f"{VALUES}    static int cells[1200];\n    __CPROVER_assume(first % 4096 + second % 4096 <= 1200);\n    cells[first % 4096 + second % 4096] = 1;"
    code, _, report = follow(tmp_path, body, PATH, plan=PLAN)
    assert code == CONTRADICTION and "index 1200 out of bounds" in report


BEFORE_MAIN = "static unsigned limit = 7;\n__attribute__((constructor)) static void prepare(void) { if (limit == 7) limit = 8; }\n"


def test_a_comparison_before_main_is_not_followed(tmp_path, needs_clang):
    body = f"{VALUES}    assert(limit == 8 && first * 31 + second != 91234567);"
    assert follow(tmp_path, body, PATH, before_main=BEFORE_MAIN)[0] == CONTRADICTION


def test_a_run_whose_inputs_are_too_many_to_keep_is_no_start_for_others(tmp_path, needs_clang):
    body = f"    char *room = malloc(1 << 20);\n{VALUES}    assert(room != NULL && first * 31 + second != 91234567);"
    code, endings, _ = follow(tmp_path, body, record(ALLOCATION_ID, b"\1", b"u") + PATH)
    assert code == FINISHED and endings.from_comparisons == 0


def test_a_floating_value_is_left_to_the_random_copies(tmp_path, needs_clang):
    body = "    double value;\n    leanc_replay_input(1, &value, sizeof value);\n    if (value > -9 && value < 9 && (int)value == 7) value = 0;"
    code, endings, _ = follow(tmp_path, body, record(1, struct.pack("<d", 1.0), b"f......."))
    assert code == FINISHED and endings.from_comparisons == 0


ADDRESSES = """    unsigned long wide, stack = (unsigned long)&wide, heap = (unsigned long)malloc(8), code = (unsigned long)&main;
    leanc_replay_input(1, &wide, sizeof wide);
    assert(wide != stack && wide != heap && wide != code);
    if (wide == stack + 1 || wide == heap - 1) exit(1);"""


def test_an_address_is_never_chosen(tmp_path, needs_clang):
    path = record(ALLOCATION_ID, bytes(8), b"p.......") + record(1, struct.pack("<Q", 5), b"u.......")
    runs = [follow(tmp_path, ADDRESSES, path) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2] and runs[0][0] == FINISHED and set(runs[0][1].codes) == {FINISHED}


def test_equal_runs_choose_equal_values(tmp_path, needs_clang):
    body = f"{VALUES}    if ({FIELD} > 1000 && first / 7 > second) __CPROVER_assume(wide % 3 == 2);\n    assert(first * 7 + second != 91234567);"
    first, second = (follow(tmp_path, body, PATH) for _ in range(2))
    assert first == second and first[0] == CONTRADICTION


def test_the_choices_that_follow_a_comparison_are_counted(tmp_path, needs_clang):
    code, endings, _ = follow(tmp_path, VALUES + "    __CPROVER_assume(first >= 1000);\n    exit(number == 7001 ? 1 : 0);", PATH)
    assert code == FINISHED and endings.from_comparisons == 0
    code, endings, _ = follow(tmp_path, VALUES + "    __CPROVER_assume(first >= 1000);\n    if (number == 7001) second = 1;", PATH)
    assert code == FINISHED and 0 < endings.from_comparisons < COPIES
    assert Counter(endings.codes).keys() == {FINISHED, ASSUMPTION_FAILED}


NEVER_SOLVED = "wide * wide * 5 + number * wide == 0x123456789abcdefu"
MANY_COMPARISONS = "".join(f"\n    if (({NEVER_SOLVED}) || bytes[{at}] * bytes[{at}] * 3 == 7001) second = 1;" for at in range(12))


def values_of_the_runs(run, tmp_path: Path, body: str) -> tuple[list[str], int]:
    listed = tmp_path / "values.txt"
    listed.unlink(missing_ok=True)
    writes = f"""
    FILE *listed = fopen("{listed}", "a");
    fprintf(listed, "%u %u %d %lu ", first, second, number, wide);
    for (int i = 0; i < 12; i++) fprintf(listed, "%d ", bytes[i]);
    fprintf(listed, "\\n");
    fclose(listed);"""
    code, endings, _ = run(tmp_path, VALUES + writes + body, PATH)
    values = listed.read_text(encoding="ascii").splitlines()
    assert code == FINISHED and len(values) == 1 + COPIES
    return values, endings.from_comparisons


def test_the_copies_made_at_random_come_first_and_do_not_depend_on_the_comparisons(tmp_path, needs_clang):
    followed, from_comparisons = values_of_the_runs(follow, tmp_path, MANY_COMPARISONS)
    at_random, none = values_of_the_runs(run_program, tmp_path, MANY_COMPARISONS)
    assert (from_comparisons, none) == (COPIES - COPIES_AT_RANDOM, 0)
    first = slice(1 + COPIES_AT_RANDOM)
    assert followed[first] == at_random[first] and followed != at_random


def test_what_the_copies_made_at_random_do_has_no_influence_on_the_others(tmp_path, needs_clang):
    small_numbers = "".join(f"\n    if (bytes[{at}] == {at + 1} && {NEVER_SOLVED}) second = 1;" for at in range(12))
    runs = [values_of_the_runs(partial(follow, constants=(constant,)), tmp_path, small_numbers)[0] for constant in (3, 70)]
    first, others = slice(1, 1 + COPIES_AT_RANDOM), slice(1 + COPIES_AT_RANDOM, None)
    assert runs[0][first] != runs[1][first] and runs[0][others] == runs[1][others]


def test_a_path_that_does_not_end_is_followed_from_a_copy_of_it(tmp_path, needs_clang):
    body = f"{VALUES}    unsigned more;\n{TAKE.format(number=6, name='more')}    assert(first * 31 + second != 91234567);"
    code, endings, _ = follow(tmp_path, body, PATH)
    assert code == CONTRADICTION and endings.codes[0] == INPUT_MISSING and endings.from_comparisons > 0


LONG = 40_000
LONG_LOOP = f"""
    __CPROVER_assume(first <= {LONG});
    for (unsigned i = 0; i < first; i++) if (i % 977 == second) number++;"""


def test_a_long_run_is_no_start_for_others(tmp_path, needs_clang):
    values, _ = values_of_the_runs(follow, tmp_path, LONG_LOOP)
    lengths = [int(line.split()[0]) for line in values[1 + COPIES_AT_RANDOM :]]
    assert 0 < sum(LONG // 2 < length <= LONG for length in lengths) < 20


def test_a_copy_that_did_not_start_is_not_counted(tmp_path, needs_clang):
    body = VALUES + "    if (number == 7001 || first == 7002 || second == 7003) for (;;) { }" + MANY_COMPARISONS
    code, endings, _ = follow(tmp_path, body, PATH, run_s=0.5)
    not_started = endings.codes.count(NOT_STARTED_CODE)
    assert code == FINISHED and not_started > 0 and endings.from_comparisons == COPIES - COPIES_AT_RANDOM - not_started


OVERWRITE = """
    FILE *maps = fopen("/proc/self/maps", "r");
    char line[400];
    while (fgets(line, sizeof line, maps) != NULL) {{
        unsigned long start, end;
        if (strstr(line, " rw-s ") == NULL || sscanf(line, "%lx-%lx", &start, &end) != 2 || !(end - start {size})) continue;
        for (unsigned *word = (unsigned *)start + {kept}; word < (unsigned *)end; word++) if ({which}) *word = 0xffffffff;
    }}"""
MAX_LOG_BYTES = 1 << 20
LOG, COMPARISONS = f"> {MAX_LOG_BYTES}", f"< {MAX_LOG_BYTES}"


@pytest.mark.parametrize(("size", "kept", "which"), [(LOG, 6, "1"), (LOG, 4, "1"), (COMPARISONS, 1, "1"), (COMPARISONS, 1, "*word == 32")])
def test_a_program_that_overwrites_what_the_runs_share_does_not_stop_the_others(size, kept, which, tmp_path, needs_clang):
    body = f"{VALUES}    if (first == 1000 && second == 5) number = 0;{OVERWRITE.format(size=size, kept=kept, which=which)}"
    code, endings, _ = follow(tmp_path, body, PATH, total_s=20.0)
    assert (code, endings.codes) == (FINISHED, finished(1).codes)


KINDS = """    struct { unsigned char flag; char *address; int number; } value;
    leanc_replay_input(1, &value, sizeof value);
    char *room = malloc(4), *none = malloc(1), *cleared = calloc(1, 4), *other = calloc(1, 4);
    assert(value.flag <= 1 && value.address == (char *)0x1234 && room != NULL && none == NULL && cleared != NULL && other == NULL);
    if (value.flag == 200 || value.address == (char *)0x99 || value.number * 3 == 21000) exit(1);
    if (room[1] + room[2] == 99) exit(1);
    assert(room[3] == 0);"""


def test_a_choice_keeps_what_cbmc_excludes(tmp_path, needs_clang):
    value = record(1, b"\1" + bytes(7) + struct.pack("<Qi4x", 0x1234, 6), b"b" + b"u" * 7 + b"p.......s...pppp")
    kinds = (InputKind.NULL_POINTER, InputKind.UNKNOWN, InputKind.NULL_POINTER)
    memory = record(ALLOCATION_ID, b"\1\2\3\0", b"uuup") + b"".join(record(ALLOCATION_ID, kind=kind) for kind in kinds)
    code, endings, report = follow(tmp_path, KINDS, value + memory)
    assert (code, report) == (FINISHED, "") and set(endings.codes) > {FINISHED} and endings.from_comparisons > 0


def test_a_choice_repeats_the_values_of_the_run_it_starts_from(tmp_path, needs_clang):
    body = """    int count, value, sum = 0;
    leanc_replay_input(1, &count, sizeof count);
    __CPROVER_assume(count >= 0 && count <= 6);
    for (int i = 0; i < count; i++) {
        leanc_replay_input(2, &value, sizeof value);
        sum += value;
    }
    assert(!(count == 5 && sum == 7654321));"""
    path = record(1, struct.pack("<i", 2), b"s...") + record(2, struct.pack("<i", 3), b"s...") * 2
    code, endings, _ = follow(tmp_path, body, path)
    size = struct.calcsize(HEADER) + 8
    taken = [struct.unpack_from("<i", endings.taken, at + struct.calcsize(HEADER))[0] for at in range(0, len(endings.taken), size)]
    assert code == CONTRADICTION and taken[0] == 5 and sum(taken[1:]) == 7654321
