from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from library_model_support import run_tool, symbol_table
from native_replay_support import SIMPLE, replay_project
from verdict_runs_support import bounds_of

from leanc.backends.cbmc import block_size_search, bounded_runs, gate_state, run_cbmc
from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc.argv import block_sizes_argv
from leanc.backends.cbmc.execution import execute_cbmc
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import NO_LISTED_SIZES, LibraryModels, called_library_functions, library_models
from leanc.backends.cbmc.listed_blocks import (
    LONGEST_LISTED_BLOCK, NOTED_SIZE_PROPERTIES, OTHER_SIZE_CHECK, BlockSizes, FoundSizes, beside_the_listed_sizes, sizes_that_occur,
)
from leanc.backends.cbmc.loop_bounds import BoundsSearch
from leanc.backends.cbmc.object_sizes import BlocksOfAnySize, ObjectSizes, blocks_of_any_size, object_sizes
from leanc.backends.cbmc.program_inputs import ProgramInputs
from leanc.backends.cbmc.property_selection import selection_args
from leanc.foundation.models import StageResult
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

START = """#include <stdlib.h>
#include <string.h>
struct record { char *name; int age; };
struct node { struct node *next; char name[64]; };
size_t nondet_size(void);
char nondet_letter(void);
int main(void)
{
    size_t n = nondet_size(), m = nondet_size(), k = nondet_size();
    __CPROVER_assume(n >= 1 && n <= 4 && m >= 1 && m <= 4 && k < n);
"""
CHECKS = ("--pointer-check", "--bounds-check", "--pointer-overflow-check", "--unwind", "9", "--unwinding-assertions")
RESULT_RE = re.compile(r"^\[(?P<property>\S+)\] (?:file \S+ )?(?:line \d+ )?(?P<text>.*): (?P<status>SUCCESS|FAILURE)$", re.M)
SMALL = tuple(range(9))
NO_ARRAY = ObjectSizes(0, 0, 1, True, True, False)
LISTED = {"malloc": (*SMALL, 12, 16, 24, 32, 48, 64), "calloc": (*SMALL, 12, 16, 32, 48, 64), "realloc": (*SMALL, 10, 12, 14, 16, 20, 24, 32, 40)}
MORE_THAN_64_BYTES = {"malloc": (48, 64, 80, 88, 96, 104), "realloc": (48, 64, 80, 96)}
RIGHT, WRONG = 0, 1
OUTSIDE, GONE = "pointer outside object bounds in ", "deallocated dynamic object in "
PROGRAMS = {
    "the last byte and one more": ("char *p = malloc(n); p[n - 1 + WRONG] = 1; free(p);", OUTSIDE),
    "one byte before the block": ("char *p = calloc(n, 1); p[-WRONG] = 1; free(p);", OUTSIDE),
    "the last number and one more": ("int *p = malloc(n * sizeof *p); p[n - 1 + WRONG] = 1; free(p);", OUTSIDE),
    "part of a number behind the end": ("char *p = malloc(n + 3 - WRONG); *(int *)(p + n - 1) = 1; free(p);", OUTSIDE),
    "the size of the block": ("char *p = malloc(n); __CPROVER_assert(__CPROVER_OBJECT_SIZE(p) == n + WRONG, \"claim\"); free(p);", "claim"),
    "a block starts at its first byte": ("char *p = malloc(n); __CPROVER_assert(__CPROVER_POINTER_OFFSET(p) == WRONG, \"claim\"); free(p);", "claim"),
    "a cleared block": ("char *p = WRONG ? malloc(n) : calloc(n, 1); __CPROVER_assert(p[k] == 0, \"claim\"); free(p);", "claim"),
    "a cleared block of numbers": ("int *p = calloc(n, sizeof *p); __CPROVER_assert(p[k] == WRONG, \"claim\"); free(p);", "claim"),
    "bytes that realloc keeps": (
        "char *p = malloc(n); p[k] = 7; p = realloc(p, m); __CPROVER_assert(k >= m + WRONG || p[k < m ? k : 0] == 7, \"claim\"); free(p);", "claim",
    ),
    "bytes that realloc adds": (
        "char *p = calloc(n, 1); p = realloc(p, n + 1); __CPROVER_assert(p[k + WRONG] == 0, \"claim\"); free(p);", "claim",
    ),
    "a number that realloc adds": (
        "int *p = malloc(n * 4); p = realloc(p, 4 * n + 4); __CPROVER_assert(!WRONG || p[n] != 77, \"claim\"); free(p);", "claim",
    ),
    "a number that realloc adds to a block of a known size": (
        "int *p = malloc(8); p[1] = 5; p = realloc(p, 8 + 4 * n); __CPROVER_assert(p[1] == 5 && (!WRONG || p[2] != 77), \"claim\"); free(p);", "claim",
    ),
    "two bytes that realloc adds": (
        "char *p = calloc(8, 1); p = realloc(p, 8 + 2 * n); __CPROVER_assert(p[k] == 0 && (!WRONG || p[8] == p[9]), \"claim\"); free(p);", "claim",
    ),
    "a block that shrinks and grows": (
        "char *p = malloc(n + 1); p[k] = 5; p[n] = 7; p = realloc(realloc(p, n), n + 1); "
        "__CPROVER_assert(p[k] == 5 && (!WRONG || p[n] == 7), \"claim\"); free(p);", "claim",
    ),
    "a known size after any size": ("char *p = malloc(n); p[k] = 5; p = realloc(p, 8); __CPROVER_assert(p[k] == 5, \"kept\"); p[7 + WRONG] = 1; free(p);", OUTSIDE),
    "a block that realloc shortens": ("char *p = realloc(malloc(n + 1), n); p[n - 1 + WRONG] = 1; free(p);", OUTSIDE),
    "the old block after realloc": ("char *p = malloc(n), *q = realloc(p, n + 1); q[n] = 1; if (WRONG) p[0] = 1; free(q);", GONE),
    "realloc of no block": ("char *p = realloc(0, n); p[n - 1 + WRONG] = 1; free(p);", OUTSIDE),
    "realloc to no byte": ("char *p = realloc(malloc(n), n - 1); if (n > 1 || WRONG) p[0] = 1; free(p);", OUTSIDE),
    "two blocks": ("char *p = malloc(n), *q = malloc(m); p[0] = 1; q[0] = 2; __CPROVER_assert(p != q && p[0] == 1 + WRONG, \"claim\"); free(p); free(q);", "claim"),
    "a block freed twice": ("char *p = malloc(n), *q = p; free(p); if (WRONG) free(q);", "double free"),
    "a pointer into the block given to free": ("char *p = malloc(n + 1); free(p + WRONG);", "free argument has offset zero"),
    "a block after free": ("char *p = malloc(n); p[0] = 1; free(p); if (WRONG) p[0] = 2;", GONE),
    "a block nobody frees": ("char *p = malloc(n); p[0] = 1; if (!(WRONG && n == 3)) free(p);", "dynamically allocated memory never freed"),
    "no byte": ("char *p = malloc(n - 1); if (n > 1 || WRONG) p[0] = 1; free(p);", OUTSIDE),
    "a copied text": ("char s[4] = {nondet_letter(), nondet_letter(), nondet_letter(), 0}, *p = malloc(strlen(s) + 1 - WRONG); if (p) strcpy(p, s); free(p);", OUTSIDE),
    "a text that is the same": (
        "char s[4] = {nondet_letter(), nondet_letter(), nondet_letter(), 0}, *p = malloc(strlen(s) + 1); strcpy(p, s); "
        "__CPROVER_assert(strcmp(p, s) == 0 && strlen(p) <= 3 - WRONG, \"claim\"); free(p);", "claim",
    ),
    "a copy of an unknown length": (
        "char s[4], *p = calloc(4 * n, 1); memcpy(p + 3 * k, s, m); size_t i = nondet_size(); __CPROVER_assume(i < 4 * n); "
        "__CPROVER_assert(p[i] == (i >= 3 * k && i < 3 * k + m - WRONG ? s[i - 3 * k] : 0), \"claim\"); free(p);", "claim",
    ),
    "a copy of numbers of an unknown length": (
        "int s[4], *p = calloc(n, sizeof *p); if (m > n) m = n; memcpy(p, s, m * sizeof *p); "
        "__CPROVER_assert(p[k] == (k < m - WRONG ? s[k] : 0), \"claim\"); free(p);", "claim",
    ),
    "a set part of a block": (
        "short *p = calloc(n, sizeof *p); if (m > n) m = n; memset(p, 1, m * sizeof *p); __CPROVER_assert(p[k] == (k < m - WRONG ? 257 : 0), \"claim\"); free(p);",
        "claim",
    ),
    "an array of pointers": (
        "int one = 1, two = 2, **p = malloc(n * sizeof *p); for (size_t i = 0; i < n; i++) p[i] = i ? &two : &one; "
        "__CPROVER_assert(*p[k] == (k ? 2 : 1 + WRONG), \"claim\"); free(p);", "claim",
    ),
    "an array of pointers that grows": (
        "int one = 1, two = 2, **p = malloc(n * sizeof *p); p[k] = &one; p = realloc(p, (n + 1) * sizeof *p); p[n] = &two; "
        "__CPROVER_assert(*p[n] == 2 && *p[k] == 1 + WRONG, \"claim\"); free(p);", "claim",
    ),
    "records with pointers": (
        "char text[2] = \"a\"; struct record *p = malloc(n * sizeof *p); p[k].name = text; p[k].age = 7; "
        "__CPROVER_assert(p[k].name[0] == 'a' && p[k].age == 7 + WRONG, \"claim\"); free(p);", "claim",
    ),
    "records moved through a copy": (
        "char text[2] = \"a\"; struct record one = {text, 7}, *p = calloc(n, sizeof *p); memcpy(&p[k], &one, sizeof one); "
        "__CPROVER_assert(p[k].name == text && p[k].age == 7 + WRONG, \"claim\"); free(p);", "claim",
    ),
    "bytes of an unknown length into records": (
        "struct record *p = calloc(n, sizeof *p); char s[4], *b = (char *)p; memcpy(b + 5 * k, s, m); size_t i = nondet_size(); "
        "__CPROVER_assume(i < n * sizeof *p); __CPROVER_assert(b[i] == (i >= 5 * k && i < 5 * k + m - WRONG ? s[i - 5 * k] : 0), \"claim\"); free(p);",
        "claim",
    ),
    "records that memset clears": (
        "struct record *p = malloc(n * sizeof *p); memset(p, 0, (n - WRONG) * sizeof *p); "
        "__CPROVER_assert(p[k].name == 0 && p[k].age == 0, \"claim\"); free(p);", "claim",
    ),
    "an allocation that fails": ("char *p = malloc(n); if (p || WRONG) p[0] = 1; free(p);", "pointer NULL in "),
}
LONG_BLOCKS = {
    "two records of a long block that change places": (
        "struct record *p = malloc((n + 2) * sizeof *p), was; ((char *)&p[0].age)[1] = 5; ((char *)&p[1].age)[1] = 6; was = p[0]; p[0] = p[1]; p[1] = was; "
        "__CPROVER_assert(((char *)&p[0].age)[1] == 6 && ((char *)&p[1].age)[1] == 5 + WRONG, \"claim\"); free(p);", "claim",
    ),
    "a text in a long block": (
        "struct node *p = malloc(sizeof *p + 8 * n); p->next = 0; strcpy(p->name, \"abc\"); strcat(p->name, \"d\"); "
        "__CPROVER_assert(p->next == 0 && p->name[1] == 'b' && strlen(p->name) == 4 + WRONG, \"claim\"); free(p);", "claim",
    ),
    "a long block that realloc moves": (
        "char text[2] = \"a\"; struct record *p = malloc(4 * sizeof *p); p->name = text; p->age = 7; p = realloc(p, (n + 2) * sizeof *p); p[n + 1] = *p; "
        "__CPROVER_assert(((char *)p)[8] == 7 && *p->name == 'a' && p[n + 1].age == 7 + WRONG, \"claim\"); free(p);", "claim",
    ),
}


def _program(directory: Path, body: str, sizes: BlockSizes | None | str, *defines: str) -> list[str]:
    (directory / "unit.c").write_text(f"{START}    {body}\n    return 0;\n}}\n")
    given = ["unit.c", *defines]
    table = symbol_table(directory, *given)
    called, defined = called_library_functions([table])
    may_fail = "p || WRONG" in body
    models = library_models(called, defined, malloc_may_fail=may_fail, objects=lambda: object_sizes([table]))
    hold_pointers = blocks_of_any_size([table]) is BlocksOfAnySize.WITH_POINTERS
    general = (models.with_blocks_of_bytes or (lambda: models.text))()
    text = general if sizes == "any" else models.with_blocks_by_size(sizes, hold_pointers=hold_pointers)
    (directory / "library.i").write_text(text)
    return [str(find_cbmc()), *given, "library.i", *CHECKS, *(["--malloc-may-fail", "--malloc-fail-null"] if may_fail else [])]


def _results(directory: Path, body: str, sizes: BlockSizes | str, wrong: int) -> list[dict]:
    done = run_tool([*_program(directory, body, sizes, f"-DWRONG={wrong}"), "--memory-leak-check"], directory)
    results = [{"property": item["property"], "description": item["text"], "status": item["status"]} for item in RESULT_RE.finditer(done.stdout)]
    assert results and done.returncode in (0, 10), done.stdout[-2000:] + done.stderr[-2000:]
    return results


def _failed(results: list[dict]) -> set[str]:
    return {result["description"] for result in results if result["status"] != "SUCCESS"}


@pytest.mark.parametrize("name", sorted(PROGRAMS | LONG_BLOCKS))
def test_blocks_of_the_listed_sizes_behave_as_blocks_of_any_size(tmp_path, needs_cbmc, name):
    body, refuted = (PROGRAMS | LONG_BLOCKS)[name]
    for sizes in ("any", MORE_THAN_64_BYTES if name in LONG_BLOCKS else LISTED):
        for wrong in (RIGHT, WRONG):
            results = _results(tmp_path, body, sizes, wrong)
            counted = results if sizes == "any" else beside_the_listed_sizes(results)
            assert counted is not None, results
            failed = _failed(counted)
            assert (failed == set()) if wrong == RIGHT else any(refuted in text for text in failed), (sizes, wrong, failed)


def test_a_letter_in_a_long_listed_block_with_a_pointer_is_no_old_one(tmp_path, needs_cbmc):
    body = (
        "struct node *p = malloc(sizeof *p + 8 * (n > 1)); p->next = 0; p->name[0] = 'a'; char was = p->name[0]; p->name[0] = 'b'; "
        "__CPROVER_assert(WRONG ? p->name[0] == was : was == 'a' && p->name[0] == 'b', \"claim\"); free(p);"
    )
    for wrong, refuted in ((RIGHT, set()), (WRONG, {"claim"})):
        results = beside_the_listed_sizes(_results(tmp_path, body, {"malloc": (72, 80)}, wrong))
        assert results is not None and _failed(results) == refuted
    assert "union leanc_bytes_of_72 " in (tmp_path / "library.i").read_text()


NOTED = {
    "sizes of a byte": ("char *p = malloc(n); p[0] = 1; free(p);", {"malloc": (1, 2, 3, 4)}),
    "sizes of a number": ("int *p = calloc(n, sizeof *p); p[0] = 1; free(p);", {"calloc": (4, 8, 12, 16)}),
    "sizes of realloc only": ("char *p = malloc(8); p = realloc(p, n); free(p);", {"realloc": (1, 2, 3, 4)}),
    "sizes of a first block and of the blocks it moves to": (
        "char *p = realloc(0, n); p = realloc(p, n + 1); free(p);", {"realloc": (1, 2, 3, 4, 5)},
    ),
    "a known size after any size": ("char *p = malloc(n); p = realloc(p, 8); free(p);", {"malloc": (1, 2, 3, 4), "realloc": (8,)}),
    "known sizes beside any size": (
        "char *p = realloc(malloc(100), 200), *q = malloc(n); free(p); free(q);", {"malloc": (1, 2, 3, 4)},
    ),
    "a long known size after any size": ("char *p = malloc(n); p = realloc(p, 200); free(p);", None),
    "a size that depends on the content of a block": (
        "char *p = calloc(n, 1); p[k] = 1; char *q = malloc(p[0] + 1); free(p); free(q);", {"calloc": (1, 2, 3, 4), "malloc": (1, 2)},
    ),
    "a condition that no execution fulfils": ("char *p = malloc(n > 4 ? 9 : n); p[0] = 1; free(p);", {"malloc": (1, 2, 3, 4)}),
    "a size symex knows": ("char *p = malloc(7); p[k] = 1; free(p);", None),
    "a block too long for the list": ("char *p = malloc(40 * n); p[0] = 1; free(p);", None),
}


@pytest.mark.parametrize("name", sorted(NOTED))
def test_the_search_finds_every_size_and_no_other(tmp_path, needs_cbmc, name):
    body, sizes = NOTED[name]
    argv = block_sizes_argv([*_program(tmp_path, body, None), *selection_args(NOTED_SIZE_PROPERTIES), "--json-ui"])
    found = sizes_that_occur(run_tool(argv, tmp_path).stdout)
    assert (None if found is None else found.sizes) == sizes


def _listing(failed: dict[str, set[int]], conditions: int) -> str:
    lines = [f"Generated {conditions} VCC(s), {conditions} remaining after simplification"]
    for name in NOTED_SIZE_PROPERTIES:
        function, number = name.partition(".")[0], int(name.rpartition(".")[2])
        status = "FAILURE" if number - 1 in failed.get(function.rpartition("_")[2], set()) else "SUCCESS"
        lines.append(f"[{name}] line {number} {number - 1}: {status}")
    return "\n".join(lines)


def test_a_list_counts_only_where_it_is_complete_and_every_size_is_short():
    one_block = LONGEST_LISTED_BLOCK + 2
    whole = _listing({"malloc": {3, 125}, "realloc": {0}}, one_block)
    assert sizes_that_occur(whole) == FoundSizes({"malloc": (3, 125), "realloc": (0,)}, 2)
    assert sizes_that_occur(_listing({"malloc": {1, 2, 9}}, 7 * one_block)) == FoundSizes({"malloc": (1, 2, 9)}, 21)
    assert sizes_that_occur(_listing({"malloc": {3, 126}}, one_block)) is None
    assert sizes_that_occur(_listing({}, one_block)) is None
    assert sizes_that_occur(whole.rpartition("\n")[0]) is None and sizes_that_occur(whole.partition("\n")[2]) is None


def test_a_run_with_listed_blocks_counts_only_where_the_list_is_shown_to_be_complete():
    other = {"property": "main.assertion.1", "description": "assertion x > 0", "status": "SUCCESS"}
    check = {"property": "leanc_library_other_size.assertion.1", "description": OTHER_SIZE_CHECK, "status": "SUCCESS"}
    assert beside_the_listed_sizes([other, check]) == [other]
    for results in ([other], [other, check, check], *([other, {**check, "status": status}] for status in ("FAILURE", "UNKNOWN", "ERROR"))):
        assert beside_the_listed_sizes(results) is None


def test_a_size_that_is_not_listed_fails_the_check(tmp_path, needs_cbmc):
    results = _results(tmp_path, "char *p = malloc(n); p[0] = 1; free(p);", {"malloc": (1, 2, 4)}, RIGHT)
    assert _failed(results) == {OTHER_SIZE_CHECK} and beside_the_listed_sizes(results) is None


OF_ANY_SIZE = """#include "p.h"
#include <stdlib.h>
int twice(int value)
{{
    char *block = malloc({size});
    block[{last}] = (char)value;
    value = block[{last}];
    free(block);
    return value * 2;
}}
"""
CORRECT = OF_ANY_SIZE.format(size="(size_t)value + 1", last="value")
ONE_TOO_FAR = OF_ANY_SIZE.format(size="(size_t)value + (value < 6)", last="value")
MOVED_TO_A_KNOWN_SIZE = CORRECT.replace("    value = block", "    block = realloc(block, 16);\n    block[15] = 1;\n    value = block")
CONSTANT = OF_ANY_SIZE.format(size="9", last="value")


def _runs(result: StageResult) -> list[str]:
    verify = [run.timed_out for run in result.invocations if "--bounds-check" in run.argv]
    return ["stopped" if timed_out else "done" for timed_out in verify]


def _gate(tmp_path: Path, monkeypatch, source: str, first_try_s: float = 0.001) -> StageResult:
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", first_try_s)
    return run_cbmc(replay_project(tmp_path, SIMPLE, source))


@pytest.mark.parametrize(
    "source, outcome, sizes",
    [
        (CORRECT, Outcome.PASS, "malloc: 2, 3, 4, 5, 6, 7, 8, 9"),
        (ONE_TOO_FAR, Outcome.FAIL, "malloc: 2, 3, 4, 5, 6, 7, 8"),
        (MOVED_TO_A_KNOWN_SIZE, Outcome.PASS, "malloc: 2, 3, 4, 5, 6, 7, 8, 9; realloc: 16"),
    ],
    ids=["correct", "one too far", "moved to a known size"],
)
def test_the_gate_lists_the_sizes_after_a_first_try_that_takes_too_long(
    tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, source, outcome, sizes
):
    result = _gate(tmp_path, monkeypatch, source)
    assert result.outcome is outcome, result.summary
    assert result.details["notes"][:1] == [block_size_search.LISTED_SIZES.format(sizes=sizes)]
    assert _runs(result) == ["stopped", "done"] and "malloc" in result.details["library_models"]["own"]
    assert any("outside object bounds" in failure.description for failure in result.failures) == (outcome is Outcome.FAIL)


def test_the_gate_does_not_look_for_sizes_where_the_first_try_answers(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch):
    result = _gate(tmp_path, monkeypatch, CORRECT, first_try_s=60.0)
    assert result.outcome is Outcome.PASS and _runs(result) == ["done"] and result.details["notes"] == [], result.summary


def test_a_program_without_a_block_of_any_size_has_no_first_try(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch):
    result = _gate(tmp_path, monkeypatch, CONSTANT)
    assert result.outcome is Outcome.PASS and _runs(result) == ["done"] and result.details["notes"] == [], result.summary


INCOMPLETE = FoundSizes({"malloc": (2, 3, 4)}, 3)


@pytest.mark.parametrize("found, runs, notes", [
    (None, ["stopped", "done"], []),
    (INCOMPLETE, ["stopped", "done", "done"], ["heap blocks whose size", NO_LISTED_SIZES]),
], ids=["no list", "a list that is not complete"])
def test_blocks_of_any_size_decide_where_the_list_does_not(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, found, runs, notes):
    monkeypatch.setattr(block_size_search, "sizes_that_occur", lambda stdout: found)
    result = _gate(tmp_path, monkeypatch, CORRECT)
    assert result.outcome is Outcome.PASS and _runs(result) == runs, result.summary
    assert len(result.details["notes"]) == len(notes) and all(map(str.startswith, result.details["notes"], notes))


def _record_limits(monkeypatch, *, any_size_runs_out: bool) -> list[float]:
    given: list[float] = []
    monkeypatch.setattr(bounded_runs, "SHARE_OF_THE_TIME_LIMIT", 0)

    def execute(ctx, mode, limits, inputs, *rest):
        run = execute_cbmc(ctx, mode, limits, inputs, *rest)
        given.extend([limits.timeout_s] if mode == "verify" else [])
        if any_size_runs_out and mode == "verify" and OTHER_SIZE_CHECK not in Path(inputs[-1]).read_text():
            run.output.results, run.proc.stderr = None, "SAT checker ran out of memory"
        return run

    monkeypatch.setattr(gate_state, "execute_cbmc", execute)
    return given


SHORT, FULL = 20.0, 120.0
FIRST = ALREADY_OVER = 0.001
BY_SIZE, OF_ANY_SIZE_AGAIN = "heap blocks whose size", NO_LISTED_SIZES


@pytest.mark.parametrize(
    "changed, any_size_runs_out, limits, notes",
    [
        ({}, False, [FIRST, SHORT], [BY_SIZE]),
        ({"MOST_BLOCKS_AT_ONCE": 0}, False, [FIRST, FULL], []),
        ({"MOST_BLOCKS_AT_ONCE": 0}, True, [FIRST, FULL, FULL], [BY_SIZE]),
        ({"seconds_on_the_arrays": lambda output: 0.9}, False, [FIRST, FULL], []),
        ({"seconds_on_the_arrays": lambda output: 0.9}, True, [FIRST, FULL, FULL], [BY_SIZE]),
        ({"seconds_on_the_arrays": lambda output: 1.0}, False, [FIRST, SHORT], [BY_SIZE]),
        ({"LISTED_TRY_S": ALREADY_OVER}, False, [FIRST, ALREADY_OVER, FULL], [BY_SIZE, OF_ANY_SIZE_AGAIN]),
        ({"LISTED_TRY_S": ALREADY_OVER}, True, [FIRST, ALREADY_OVER, FULL, FULL], [BY_SIZE, OF_ANY_SIZE_AGAIN, BY_SIZE]),
    ],
    ids=[
        "a short list", "a long list", "a long list after any size ran out", "cheap arrays", "cheap arrays and any size ran out", "costly arrays",
        "the list takes too long", "the list takes too long and any size ran out",
    ],
)
def test_the_order_of_the_verify_runs(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, changed, any_size_runs_out, limits, notes):
    given = _record_limits(monkeypatch, any_size_runs_out=any_size_runs_out)
    for name, value in {"LISTED_TRY_S": SHORT, **changed}.items():
        monkeypatch.setattr(block_size_search, name, value)
    result = _gate(tmp_path, monkeypatch, CORRECT)
    assert result.outcome is Outcome.PASS and given == limits, result.summary
    assert len(result.details["notes"]) == len(notes) and all(map(str.startswith, result.details["notes"], notes))


@pytest.mark.parametrize("sizes_are_listed", [False, True])
def test_the_runs_after_the_verify_run_get_the_time_of_a_first_try_too(tmp_path, monkeypatch, sizes_are_listed):
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", 5.0)
    gate = CbmcGate.start(replay_project(tmp_path, SIMPLE))
    gate.models = LibraryModels((), "", of_any_size=LibraryModels((), "") if sizes_are_listed else None)
    verify_run = SimpleNamespace(proc=SimpleNamespace(cpu_s=4.0, earlier=()))
    assert cbmc_gate._extra_run_limits(gate, verify_run).timeout_s == (9.0 if sizes_are_listed else 4.0)


LIST_OF_POINTERS = """#include "p.h"
#include <stdlib.h>
#include <string.h>
struct cell {{ int mark; }};
int twice(int value)
{{
    struct cell one = {{0}}, two = {{0}};
    size_t count = value > 4 ? 2 : 1;
    struct cell **cells = malloc(count * sizeof *cells);
    {cleared}
    for (size_t i = 0; i < count; i++) {{
        cells[i] = i ? &two : &one;
    }}
    for (size_t i = 0; i < count; i++) {{
        cells[i]->mark = value{wrong};
    }}
    value = one.mark + (count > 1 ? two.mark : value);
    free(cells);
    return value;
}}
"""
IN_BYTES = "memset(cells, 0, count * sizeof *cells);"


@pytest.mark.parametrize("wrong, outcome", [("", Outcome.PASS), (" + (i > 0)", Outcome.FAIL)], ids=["correct", "wrong"])
def test_listed_blocks_keep_the_objects_behind_the_pointers_they_hold(tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, wrong, outcome):
    result = _gate(tmp_path, monkeypatch, LIST_OF_POINTERS.format(cleared=IN_BYTES, wrong=wrong))
    assert result.outcome is outcome, result.summary
    assert _runs(result) == ["stopped", "done"] and result.details["notes"][:1] == [block_size_search.LISTED_SIZES.format(sizes="malloc: 8, 16")]


@pytest.mark.parametrize("wrong, outcome", [("", Outcome.PASS), (" + (i > 0)", Outcome.FAIL)], ids=["correct", "wrong"])
@pytest.mark.parametrize("any_size_runs_out, limits, notes", [(False, [FULL], []), (True, [FULL, FULL], [BY_SIZE])], ids=["enough memory", "ran out"])
def test_typed_blocks_with_pointers_are_listed_only_where_they_ran_out(
    tmp_path, needs_cbmc, needs_dwarfdump, monkeypatch, wrong, outcome, any_size_runs_out, limits, notes
):
    given = _record_limits(monkeypatch, any_size_runs_out=any_size_runs_out)
    result = _gate(tmp_path, monkeypatch, LIST_OF_POINTERS.format(cleared="", wrong=wrong))
    assert result.outcome is outcome and given == limits, result.summary
    assert len(result.details["notes"]) == len(notes) and all(map(str.startswith, result.details["notes"], notes))


USE_OF_A_TYPE = "    struct record { char *name; int age; };\n    __CPROVER_size_t n;\n    void *block = malloc(%s);\n"
KINDS = {
    "7": BlocksOfAnySize.NONE,
    "3 * sizeof(char *)": BlocksOfAnySize.NONE,
    "n": BlocksOfAnySize.WITHOUT_POINTERS,
    "2 * n + 1": BlocksOfAnySize.WITHOUT_POINTERS,
    "n * sizeof(int[3])": BlocksOfAnySize.WITHOUT_POINTERS,
    "n * sizeof(char *)": BlocksOfAnySize.WITH_POINTERS,
    "n * sizeof(struct record)": BlocksOfAnySize.WITH_POINTERS,
}


@pytest.mark.parametrize("size", sorted(KINDS))
def test_blocks_of_any_size_are_known_from_the_calls(tmp_path, needs_cbmc, size):
    (tmp_path / "unit.c").write_text(f"#include <stdlib.h>\nint main(void)\n{{\n{USE_OF_A_TYPE % size}    return block == 0;\n}}\n")
    assert blocks_of_any_size([symbol_table(tmp_path, "unit.c")]) is KINDS[size]


def test_a_size_in_a_check_of_lean_c_says_nothing_about_the_blocks(tmp_path, needs_cbmc):
    check = "__CPROVER_assert(__VERIFIER_element_fits(block, block, 0, 0, sizeof(char *)), \"inside\");"
    declared = "_Bool __VERIFIER_element_fits(const char *, const char *, const char *, unsigned long, unsigned long);"
    (tmp_path / "unit.c").write_text(f"#include <stdlib.h>\n{declared}\nint main(void)\n{{\n{USE_OF_A_TYPE % 'n'}    {check}\n    return 0;\n}}\n")
    assert blocks_of_any_size([symbol_table(tmp_path, "unit.c")]) is BlocksOfAnySize.WITHOUT_POINTERS


@pytest.mark.parametrize("called, defined, offered", [
    ({"malloc"}, set(), True), ({"calloc"}, set(), True), ({"realloc"}, set(), True), ({"realloc"}, {"malloc"}, False), ({"memcpy"}, set(), False),
])
def test_blocks_by_size_need_an_own_allocator_behind_every_block(called, defined, offered):
    models = library_models(called, defined, malloc_may_fail=False, objects=lambda: NO_ARRAY)
    assert models is not None and (models.with_blocks_by_size is not None) == offered and not models.sizes_are_listed


NOTHING_IN_TIME = ProcResult([], "/", 152, None, True, False, 10.0, "", "", cpu_s=10.0)


@pytest.mark.parametrize("answers, asked", [
    ([NOTHING_IN_TIME, None], ["--unwind 20", "--unwind 20 --unwindset down:3,f.0:9,g.0:10"]),
    ([replace(NOTHING_IN_TIME, exit_code=0, timed_out=False)], ["--unwind 20"]),
], ids=["no answer at the present bounds", "an answer without a list"])
def test_sizes_are_looked_for_with_the_usual_rounds_where_the_present_bounds_give_no_answer(tmp_path, monkeypatch, answers, asked):
    gate, argvs = CbmcGate.start(replay_project(tmp_path, SIMPLE, unwind=20)), []
    gate.inputs = ProgramInputs(as_preprocessed=(), verify=("p.i",), vacuity=(), sites=())
    verification = gate.ctx.spec.verification
    gate.use_search(BoundsSearch(gate.ctx.command(["cbmc"], limits=gate.limits), verification, tried={"f.0": 2, "g.0": 10, "down": 2, "h.0": 20}))
    listed = "".join(f"[{name}] line 1 size: {'FAILURE' if name.endswith('malloc.assertion.5') else 'SUCCESS'}\n" for name in NOTED_SIZE_PROPERTIES)
    answered = replace(NOTHING_IN_TIME, exit_code=10, timed_out=False, stdout=f"{listed}Generated 127 VCC(s), 1 remaining\n")
    given = iter(answers)
    monkeypatch.setattr(gate.ctx, "run", lambda argv, **_: argvs.append(argv) or next(given) or answered)
    found = block_size_search.found_sizes(gate, LibraryModels(("malloc",), "", with_blocks_by_size=lambda _: ""))
    assert [bounds_of(argv) for argv in argvs] == asked and gate.used_s == 10.0 * len(asked)
    assert (found and found.sizes) == ({"malloc": (4,)} if len(asked) == 2 else None)
