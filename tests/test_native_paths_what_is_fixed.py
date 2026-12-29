from __future__ import annotations

import pytest
from native_replay_support import HEADER, replay_project

from leanc.backends.cbmc import native_replay, run_cbmc
from leanc.backends.cbmc.assumptions import NATIVE_PATHS_LABEL, NOT_FIXED_BY_THE_PROGRAM
from leanc.backends.cbmc.native_paths import (
    COMPARED, DETAIL_KEY, MISSING, NOT_COMPARED, NOT_FIXED, NOTHING_FIXED, RULE_ID, _goes_the_same_way, _numbers_that_change,
)
from leanc.backends.cbmc.replay_request import NativeRun
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.harness_looks import Look

UNWIND = 12
RECORDS = HEADER + """#include <stddef.h>
#include <stdint.h>
#include <string.h>
struct message { uint8_t kind; uint16_t length; uint32_t id; };
union control { struct { unsigned on : 1, mode : 2, channel : 4; } bits; uint32_t word; };
struct node { struct node *next; int value; };
size_t written(uint8_t *out, uint32_t id);
unsigned slot_of(const void *p);
"""
SOURCE = """#include "p.h"
int twice(int value) { return value * 2; }
size_t written(uint8_t *out, uint32_t id)
{
    struct message m = { 1, 2, id };
    memcpy(out, &m, sizeof m);
    return sizeof m;
}
unsigned slot_of(const void *p)
{
    unsigned char bytes[sizeof p];
    unsigned hash = 5381;
    memcpy(bytes, &p, sizeof p);
    for (size_t i = 0; i < sizeof p; i++)
        hash = hash * 33u + bytes[i];
    return hash % 8u;
}
"""
A_POOL = """struct node *first = (struct node *)(void *)memory, *second = (struct node *)(void *)(memory + 16);
    first->next = second;
    first->value = value;
    second->next = NULL;
    LEANC_REACH("linked");
    assert(first->next == second && first->value == value);"""


def harness_with(statements: str) -> str:
    start = "int main(void)\n{\n    int value = nondet_int();\n    LEANC_ASSUME(value > 0 && value < 9);\n    assert(twice(value) == value + value);\n"
    return f"{start}    {statements}\n    return 0;\n}}\n"


def verdict_on(tmp_path, statements: str, source: str = SOURCE) -> StageResult:
    return run_cbmc(replay_project(tmp_path, harness_with(statements), source, RECORDS, unwind=UNWIND))


def names(result: StageResult) -> set[str]:
    return {found.split(" at ")[0].strip("`") for found in (result.details[DETAIL_KEY] or {}).get(NOT_FIXED, [])}


EIGHT = {f"[{at}]" for at in range(8)}
NOT_FIXED_BY_THE_BUILD = {
    "a padding byte that the editable code writes": (
        "uint8_t raw[8];\n    assert(written(raw, (uint32_t)value) == 8);\n    LEANC_REACH(\"written\");\n    assert(raw[0] == 1);", {"raw[1]"},
    ),
    "a padding byte of the harness": (
        "struct message m = { .kind = 1, .id = (uint32_t)value };\n    uint8_t raw[sizeof m];\n    memcpy(raw, &m, sizeof m);\n    LEANC_REACH(\"copied\");",
        {"raw[1]"},
    ),
    "bits without a name": (
        "union control seen = { .bits = { 1, 2, (unsigned)value } };\n    uint32_t whole = seen.word;\n    LEANC_REACH(\"seen\");\n    assert((whole & 7u) == 5);",
        {"whole"},
    ),
    "links in the bytes of a variable": (f"_Alignas(16) unsigned char memory[32];\n    {A_POOL}", {f"memory{at}" for at in EIGHT}),
    "links in static bytes": (f"static _Alignas(16) unsigned char memory[32];\n    {A_POOL}", {f"memory{at}" for at in EIGHT}),
    "a number computed from an address": (
        "static int here;\n    unsigned slot = slot_of(&here);\n    LEANC_REACH(\"hashed\");\n    assert(slot < 8);", {"slot"},
    ),
    "a pointer in a word": (
        "uint64_t words[2] = { 0 };\n    int *own = &value;\n    memcpy(words, &own, sizeof own);\n    LEANC_REACH(\"kept\");\n    assert(words[1] == 0);",
        {"words[0]"},
    ),
}


@pytest.mark.parametrize("what", NOT_FIXED_BY_THE_BUILD)
def test_a_number_that_the_compiled_program_does_not_fix_refuses_no_program(what, tmp_path, needs_toolchain):
    statements, not_fixed = NOT_FIXED_BY_THE_BUILD[what]
    result = verdict_on(tmp_path, statements)
    assert result.outcome is Outcome.PASS, result.summary
    found = result.details[DETAIL_KEY]
    assert found[COMPARED] > 4 and found[MISSING] == 0
    assert names(result) == not_fixed or (what == "a number computed from an address" and names(result) == set())
    (statement,) = [text for text in result.details["assumptions"] if text.startswith(NATIVE_PATHS_LABEL)]
    assert (NOT_FIXED_BY_THE_PROGRAM in statement) == (NOT_FIXED in found)


WRONG_ONLY_IN_THE_BUILD = SOURCE.replace("return value * 2;", """
    static const double limits[3] = { 10.0, 250.0, 1e300 * 1e300 };
    union { double number; unsigned long bits; } change;
    change.number = limits[value % 3] - limits[2];
    return value * 2 + (int)(change.bits >> 63) * (value % 3 == 2);""")


def test_a_wrong_number_beside_a_filling_byte_and_an_address_is_found(tmp_path, needs_toolchain):
    seen = "uint8_t raw[8], links[8];\n    int *own = &value;\n    memcpy(links, &own, sizeof own);\n    written(raw, 7);\n    int state = twice(value);\n    LEANC_REACH(\"called\");"
    harness = harness_with(seen).replace("assert(twice(value) == value + value);", "")
    result = run_cbmc(replay_project(tmp_path, harness, WRONG_ONLY_IN_THE_BUILD, RECORDS, unwind=UNWIND))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[DETAIL_KEY][MISSING] > 0, result.summary
    (found,) = [item for item in result.diagnostics if item.rule_id == RULE_ID]
    assert "`state` is " in found.message and names(result) == {"raw[1]", *(f"links{at}" for at in EIGHT)}


READS_ITS_LIST_TWICE = """#include <stdarg.h>
#include "p.h"
static int largest(int count, va_list list) { int best = 0; while (count-- > 0) { int one = va_arg(list, int); if (one > best) best = one; } return best; }
static int above(int limit, int count, va_list list) { int found = 0; while (count-- > 0) if (va_arg(list, int) > limit) found++; return found; }
static int widest(int *found, int count, ...)
{
    va_list list;
    va_start(list, count);
    int most = largest(count, list);
    *found = above(80, count, list);
    va_end(list);
    return most;
}
int twice(int value) { int found; widest(&found, 3, value, 90, 7); return found; }
"""


def test_a_number_that_changes_without_a_view_of_other_bytes_is_still_a_missing_one(tmp_path, needs_toolchain):
    harness = "int main(void)\n{\n    int found = twice(nondet_int() % 9);\n    LEANC_REACH(\"called\");\n    assert(found >= 0 && found <= 3);\n    return 0;\n}\n"
    result = run_cbmc(replay_project(tmp_path, harness, READS_ITS_LIST_TWICE, HEADER, unwind=UNWIND))
    assert result.outcome is not Outcome.PASS and names(result) == set(), result.details[DETAIL_KEY]


HOLDS_AT_ONE_PLACE = """int *block = malloc(8);
    if (block == NULL)
        return 0;
    uint64_t number;
    memcpy(&number, &block, sizeof number);
    unsigned part = (unsigned)(number % 64);
    free(block);
    LEANC_REACH("asked");
    assert(part == 0 || part == 16);"""


def test_a_check_that_fails_at_another_place_is_a_disagreement(tmp_path, needs_toolchain):
    result = verdict_on(tmp_path, HOLDS_AT_ONE_PLACE)
    (found,) = [item for item in result.diagnostics if item.rule_id == native_replay.RULE_ID]
    assert result.outcome is Outcome.INCONCLUSIVE and "fails the check `part == 0 || part == 16` at harness/h.c:" in found.message
    assert result.details[DETAIL_KEY][MISSING] > 0


@pytest.mark.parametrize(("name", "value"), [("OTHER_PLACES", 0), ("MOVES_SOURCE", "no_such_file.c")])
def test_a_run_that_cannot_be_repeated_stays_a_missing_one(name, value, tmp_path, monkeypatch, needs_toolchain):
    monkeypatch.setattr(native_replay, name, value)
    result = verdict_on(tmp_path, NOT_FIXED_BY_THE_BUILD["bits without a name"][0])
    assert result.outcome is Outcome.INCONCLUSIVE and "`whole` is " in result.summary and names(result) == set()


def test_a_program_that_fixes_none_of_its_numbers_is_not_compared(tmp_path, needs_toolchain):
    statements = "struct message m = { 1, 2, (uint32_t)nondet_int() };\n    union { struct message m; uint32_t word; } seen = { m };\n    twice(nondet_int() % 5);\n    called(seen.word);"
    harness = "static void called(uint32_t word) { LEANC_REACH(\"called\"); }\n" + f"int main(void)\n{{\n    {statements}\n    return 0;\n}}\n"
    result = run_cbmc(replay_project(tmp_path, harness, SOURCE, RECORDS, unwind=UNWIND))
    assert result.outcome is Outcome.PASS and result.details[DETAIL_KEY] == {NOT_COMPARED: NOTHING_FIXED}, result.details[DETAIL_KEY]


ON_THE_STACK, ON_THE_HEAP, NO_ADDRESS = 0x7FFC_1234_5678, 0x5020_0000_0010, 0x0002_1234_5678
BYTES = tuple(Look(5, 9, "unsigned char", f"raw[{at}]", "h.c", 3, is_beside=True) for at in range(8))
LOOKS = (*BYTES, Look(5, 9, "int", "count", "h.c", 3, is_beside=True), Look(20, 25, "unsigned char", "raw[i]", "h.c", 4))


def seen_by(word: int, *others: tuple[int, int], turns: int = 1) -> NativeRun:
    return NativeRun((), (*[(at, word >> 8 * at & 255) for at in range(8)] * turns, *others), taken=b"x")


@pytest.mark.parametrize("turns", [1, 3])
@pytest.mark.parametrize("address", [ON_THE_STACK, ON_THE_HEAP])
def test_every_byte_of_an_address_is_left_out_with_the_bytes_that_change(address, turns):
    once, elsewhere = seen_by(address, (8, 4), turns=turns), seen_by(address + 32, (8, 4), turns=turns)
    assert _numbers_that_change(LOOKS, [once], [{b"x": elsewhere}]) == set(range(8))
    assert _numbers_that_change(LOOKS, [once], [{b"x": once}, {}]) == set()


def test_only_the_numbers_that_change_are_left_out_where_the_bytes_hold_no_address():
    once, elsewhere = seen_by(NO_ADDRESS, (8, 4), (9, 7), (9, 8)), seen_by(NO_ADDRESS + 1, (8, 4), (9, 7), (9, 9))
    assert _numbers_that_change(LOOKS, [once], [{b"x": once}, {b"x": elsewhere}]) == {0, 9}


def test_a_run_that_goes_another_way_elsewhere_is_left_out():
    once, longer = NativeRun((), ((0, 1),), taken=b"x"), NativeRun((), ((0, 1), (0, 1)), taken=b"x")
    assert _goes_the_same_way(once, []) and _goes_the_same_way(once, [{b"x": once}, {}])
    assert not _goes_the_same_way(once, [{b"x": once}, {b"x": longer}]) and not _goes_the_same_way(once, [{b"x": None}])
