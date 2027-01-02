from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
from clang_tree_support import syntax_tree
from enum_operand_support import SOURCE, DirectRuns, enum_context
from inductive_outcome_support import inductive_outcome
from library_model_support import models_text, symbol_table
from record_layout_support import HARNESS, PLAIN_HEADER, layout_project, tally_source

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.operand_conversions import operands_converted
from leanc.backends.cbmc.output import PROPERTY_VIOLATED, interpret_output
from leanc.backends.cbmc.unknown_pointers import (
    COMPUTED,
    THROUGH_NO_OBJECT,
    UNKNOWN_POINTER_RULE_ID,
    UNKNOWN_POINTERS_DETAIL,
    lost_store,
    unknown_pointer_diagnostic,
    unknown_pointers,
)
from leanc.backends.inductive.lost_accesses import LOST_WRITE
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit
from leanc.rules.inserted_checks import NOT_NULL
from leanc.rules.library_models import LOST_STORE

HEAD = f'# 1 "{SOURCE}"\n'
DECLARATIONS = """void *malloc(unsigned long); void *memcpy(void *, const void *, unsigned long); void __CPROVER_assume(_Bool);
void *realloc(void *, unsigned long); void *memset(void *, int, unsigned long); int memcmp(const void *, const void *, unsigned long);
int nondet_int(void); _Bool nondet_bool(void); int *nondet_pointer(void); unsigned long nondet_ulong(void);
struct view { int *cell; int count; }; struct view nondet_view(void); extern struct view shared;
static int first[2], second[2];
static void put(unsigned char *bytes, int at) { bytes[at] = 9; }
static _Bool is_valid(const struct view *view) { return view->cell == first && view->count == 2; }
static int opened(struct view *view, int **cell, int mode) { if (mode < 0) return -1; view->cell = first; *cell = first; return 0; }
"""
COMPARISON = "return view->cell == first &&"
CLAIM = "the store is lost"
ANY_COUNT = "unsigned long n = nondet_ulong(); __CPROVER_assume(1 <= n && n <= 2); int nines[2] = {9, 9};"
ROWS = f"{ANY_COUNT} int **row = malloc(n * sizeof *row); if (!row) return 0; for (int i = 0; i < 2 && i < n; i++) row[i] = first;"
GROWN = f"{ANY_COUNT} int **old = malloc(sizeof *old); if (!old) return 0; old[0] = first; int **p = realloc(old, (n + 1) * sizeof *p); if (!p) return 0;"
WRITTEN = f"the pointer that {{}} gets in {SOURCE}:{DECLARATIONS.count(chr(10)) + 1} in main()"
OPEN_ON_ONE_PATH = f"{ANY_COUNT} int *p; if (nondet_bool()) p = second;"
EITHER = "__CPROVER_assume({0} == first || {0} == second);"
STORE = "*({0}) = 9;"
CHOSEN_BY_A_CONDITION = {
    "struct view v; EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v = nondet_view(); EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v = nondet_view(); __CPROVER_assume(is_valid(&v)); STORE(v.cell)": "v.cell in main()",
    "struct view v; _Bool good = v.cell == first; if (!good) return 0; STORE(v.cell)": "v.cell in main()",
    "struct view v[2]; EITHER(v[1].cell) STORE(v[1].cell)": "v[1].cell in main()",
    "struct view *v = malloc(sizeof *v); if (!v) return 0; EITHER(v->cell) STORE(v->cell)": "a pointer in a block of the heap (dynamic_object.cell)",
    "int k = nondet_int(); struct view v; __CPROVER_assume(0 <= k && k < 1 && v.cell == &first[k]); STORE(v.cell)": "v.cell in main()",
    "int *p; EITHER(p) STORE(p)": "p in main()",
    "int *p = nondet_pointer(); EITHER(p) STORE(p)": "p in main()",
    "EITHER(shared.cell) STORE(shared.cell)": "shared.cell",
    "struct view v = nondet_view(); if (nondet_bool()) v.cell = second; EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v; __CPROVER_assume(__CPROVER_same_object(v.cell, first) && __CPROVER_POINTER_OFFSET(v.cell) == 0); STORE(v.cell)": "v.cell in main()",
    "int *p; if (nondet_bool()) p = second; EITHER(p) STORE(p)": "p in main()",
    "int *p; EITHER(p) int before = *p; first[0] = second[0] = 9; first[0] = *p != before;": "p in main()",
    "struct view v; if (nondet_bool()) v.cell = second; EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v; if (nondet_bool()) v.cell = second; __CPROVER_assume(is_valid(&v)); STORE(v.cell)": "v.cell in main()",
    "struct view v[2]; if (nondet_bool()) v[1].cell = second; EITHER(v[1].cell) STORE(v[1].cell)": "v[1].cell in main()",
    f"{ANY_COUNT} int *p; EITHER(p) memcpy(p, nines, n * sizeof *p);": WRITTEN.format("memcpy()"),
    f"{ANY_COUNT} int *p; EITHER(p) memset(p, 9, n * sizeof *p);": WRITTEN.format("memset()"),
    f"{ANY_COUNT} int *p; if (nondet_bool()) p = second; EITHER(p) memcpy(p, nines, sizeof *p);": WRITTEN.format("memcpy()"),
    f"{OPEN_ON_ONE_PATH} int *wanted = first; if (memcmp(&p, &wanted, sizeof p) != 0) return 0; memcpy(p, nines, n * sizeof *p);": WRITTEN.format("memcpy()"),
    f"{OPEN_ON_ONE_PATH} if (p != &first[1]) return 0; memset(p - 1, 9, sizeof *p);": WRITTEN.format("memset()"),
    f"{OPEN_ON_ONE_PATH} else {{ int *wanted = first; double bytes; memcpy(&bytes, &wanted, 8); *(double *)&p = bytes; }} memset(p, 9, n * sizeof *p);": WRITTEN.format("memset()"),
    f"{OPEN_ON_ONE_PATH} if (!__CPROVER_same_object(p, first) || __CPROVER_POINTER_OFFSET(p) != 0) return 0; memcpy(p, nines, sizeof *p);": WRITTEN.format("memcpy()"),
    f"{OPEN_ON_ONE_PATH} int *wanted = first; __CPROVER_assume(memcmp(&p, &wanted, sizeof p) == 0); STORE(p)": "p in main()",
}
FLAGS = "static _Bool on[2], off[2]; unsigned char *byte = (unsigned char *)on; (void)byte; _Bool *p; __CPROVER_assume(p == on || p == off); "
ACCESSES_OF_FLAGS = {
    "first[0] = p[0] + p[1] + 2;": ["p + 1 in main()", "p in main()"],
    "first[0] = 1; p[1] |= 1;": [f"{COMPUTED} in main()"],
    "int k = nondet_int(); __CPROVER_assume(k == 0 || k == 1); struct { int used, last[2]; } own; int *q; EITHER(q) q[k] = 9;": [f"{COMPUTED} in main()"],
}
MADE_FROM_AN_INTEGER = "a pointer made from an integer in main()"
AN_ADDRESS = "unsigned long a = nondet_ulong(); __CPROVER_assume(a == (unsigned long)first || a == (unsigned long)second);"
INTEGERS = {
    f"{AN_ADDRESS} int i = nondet_int(); __CPROVER_assume(i == 0 || i == 1); put((unsigned char *)a, i);": [MADE_FROM_AN_INTEGER],
    f"{AN_ADDRESS} int *p = second; if (nondet_bool()) p = (int *)a; STORE(p)": [MADE_FROM_AN_INTEGER, "p in main()"],
    f"{AN_ADDRESS} int *p = (int *)(a + sizeof(int) - sizeof(int)); STORE(p)": [MADE_FROM_AN_INTEGER, "p in main()"],
}
KNOWN_OBJECTS = [
    "int *p = nondet_bool() ? first : second; EITHER(p) STORE(p)",
    "int *p = nondet_bool() ? first : second; if (p == (int *)-1) return 0; EITHER(p) STORE(p)",
    "struct view v; v.cell = nondet_bool() ? first : second; EITHER(v.cell) STORE(v.cell)",
    "struct view v = nondet_view(); __CPROVER_assume(v.cell == first); STORE(v.cell)",
    "struct view v; int *p; if (opened(&v, &p, nondet_int()) != 0) return 0; STORE(v.cell) STORE(p)",
    "struct view *v = malloc(sizeof *v); int *p; if (!v || opened(v, &p, nondet_int()) != 0) return 0; STORE(v->cell) STORE(p)",
    "unsigned long a = nondet_ulong(); int *p = (int *)a; p = first; STORE(p)",
    "int *p; if (nondet_bool()) p = first; else p = second; EITHER(p) STORE(p)",
    "struct view v; v.count = nondet_int(); __CPROVER_assume(v.count > 0 && v.cell == first); STORE(v.cell)",
    "int *p = first; char bytes[8]; memcpy(bytes, &p, 8); int *q; memcpy(&q, bytes, 8); EITHER(q) STORE(q)",
    "int *p = nondet_bool() ? &first[0] : (int *)0; if (p) STORE(p)",
    "int n = nondet_int(); __CPROVER_assume(0 <= n && n < 2); int *p = nondet_bool() ? &first[0] : (int *)0; if (p) STORE(p + n)",
    f"{ANY_COUNT} struct view v; int *p; if (opened(&v, &p, nondet_int()) != 0) return 0; memcpy(p, nines, n * sizeof *p);",
    f"{ANY_COUNT} int *p = malloc(n * sizeof *p); if (!p) return 0; memcpy(p, nines, n * sizeof *p); first[0] = p[n - 1];",
    f"{ANY_COUNT} struct view v; int *p, *wanted = first; if (opened(&v, &p, nondet_int()) != 0 || memcmp(&p, &wanted, sizeof p) != 0) return 0; memcpy(p, nines, n * sizeof *p);",
    f"{OPEN_ON_ONE_PATH} else p = first; int *wanted = first; __CPROVER_assume(memcmp(&p, &wanted, sizeof p) == 0); memcpy(p, nines, n * sizeof *p);",
    f"{ROWS} memcpy(row[n - 1], nines, n * sizeof *nines);",
    f"{ROWS} memset(row[0], 9, n * sizeof *nines);",
    f"{GROWN} *p[0] = 9;",
    f"{GROWN} memcpy(p[0], nines, n * sizeof *nines);",
]
OF_THE_TARGETS = {
    ("unknown",): True,
    (): True,
    ("object_descriptor(integer_address, unknown)",): True,
    ("object_descriptor(main::1::p$object, 0)",): True,
    ("object_descriptor(main::1::p$object!0@1, 0)", "object_descriptor(NULL-object, 0)"): True,
    ("object_descriptor(NULL-object, 0)",): False,
    ("object_descriptor(NULL-object, unknown)",): False,
    ("object_descriptor(first[0], 0)",): False,
    ("object_descriptor(first[0], 0)", "unknown"): False,
}
WALK = """#include "tally.h"

int tally_below(const int *a, int n, int x)
{
    int i = 0;
    const int *at = a, *end = a + n;
    LOOP
    return x == 7 ? 0 : n;
}
"""
LOOPS = ["while (at != end) { if (a[i] < 0) break; at = &a[i + 1]; i++; }", "for (; at != end; at = &a[i]) { i++; }"]
MOVING_POINTER = "while (at != end) { if (*at < 0) break; at++; i++; }"
WALK_CONTRACT = {
    "file": "src/tally.c", "line": 7, "invariant": ["0 <= i", "i <= n", "at == a + i"], "assigns": ["i", "at"], "decreases": "n - i",
}
WHOLE_STRUCT = """#include "tally.h"
static int marks[2];
struct cursor { int *at; int left; };
int tally_below(const int *a, int n, int x)
{
    struct cursor next = {marks, n};
    marks[0] = 0;
    while (next.left > 0) {
        *next.at = 1;
        next.left--;
    }
    return a && x == 7 ? marks[0] : 0;
}
"""
WHOLE_STRUCT_CONTRACT = {
    "file": "src/tally.c", "line": 8, "invariant": ["0 <= next.left", "next.left <= n", "next.at == marks || next.at == marks + 1", "marks[0] == 0"],
    "assigns": ["next", "__CPROVER_object_whole(marks)"], "decreases": "next.left",
}
NULL_WITH_AN_OFFSET = WHOLE_STRUCT.replace("        *next.at = 1;", (
    "        int *cell = spare; if (next.left > n) cell = 0; cell += next.left & 1; if (next.left <= n) cell = next.at; *cell = 1;"
)).replace("marks[2];", "marks[2], spare[2];")
FROM_A_LATER_TURN = """#include "tally.h"
static int marks[2], other[2];
int tally_below(const int *a, int n, int x)
{
    int left = n, again = 0, *at = marks;
    other[1] = 0;
    while (left > 0) { if (again) at = other; again = 1; left--; }
    at[1] = 1;
    return a && x == 7 && other[1] == 1 ? -1 : 0;
}
"""
COUNTDOWN_CONTRACT = {"file": "src/tally.c", "line": 7, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}
FROM_A_LATER_TURN_CONTRACT = {
    **COUNTDOWN_CONTRACT, "invariant": [*COUNTDOWN_CONTRACT["invariant"], "at == marks || at == other"], "assigns": ["left", "at", "again"],
}
OUT_PARAMETER = """#include "tally.h"
static int marks[2];
static int opened(int n, int **at) { if (n > 100) return -1; *at = marks; return 0; }
int tally_below(const int *a, int n, int x)
{
    int left = n, *at; if (opened(n, &at) != 0) return 0;
    while (left > 0) { left--; }
    *at = 0;
    return a && x == 7 ? *at : 0;
}
"""
NULLABLE = """#include "tally.h"
static int marks[4];
struct cursor { int *at; int used; };
static int marked(struct cursor *to, int n)
{
    if (!to || (n < 0 || !to->at)) return -1;
    for (int i = 0; i < n; i++) {
        to->at[to->used] = 1;
        to->used = (to->used + 1) & 3;
    }
    return 0;
}
int tally_below(const int *a, int n, int x)
{
    struct cursor own = {marks, 0};
    return marked(a && x == 7 ? &own : 0, n) < 0 ? 0 : n;
}
"""
NULLABLE_CONTRACT = {
    "file": "src/tally.c", "line": 7, "invariant": ["0 <= i", "i <= n", "0 <= to->used", "to->used < 4"],
    "assigns": ["i", "to->used", "__CPROVER_object_whole(to->at)"], "decreases": "n - i",
}
OPEN_NULLABLE = NULLABLE.replace("struct cursor own = {marks, 0};", "struct cursor own; own.used = 0; if (n < 9) own.at = marks; else own.at = other(n);").replace(
    "int tally_below(", "static int *other(int n) { int *open; if (n < 99) open = marks; return open; }\nint tally_below("
)
NO_KNOWN_OBJECT = {
    "whole struct": (WHOLE_STRUCT, WHOLE_STRUCT_CONTRACT),
    "null with an offset": (NULL_WITH_AN_OFFSET, WHOLE_STRUCT_CONTRACT),
    "from a later turn": (FROM_A_LATER_TURN, FROM_A_LATER_TURN_CONTRACT),
    "out parameter": (OUT_PARAMETER, COUNTDOWN_CONTRACT),
    "open pointer in a struct that may be missing": (OPEN_NULLABLE, NULLABLE_CONTRACT),
}
PROVED = {
    **{loop: (WALK.replace("LOOP", loop), WALK_CONTRACT) for loop in (*LOOPS, MOVING_POINTER)},
    "out parameter with a value": (OUT_PARAMETER.replace("*at;", "*at = 0;"), COUNTDOWN_CONTRACT),
    "struct that may be missing": (NULLABLE, NULLABLE_CONTRACT),
}


MADE = "const char *made = (const char *)(unsigned long)x; (void)made;"


def program(statements: str) -> str:
    for word, meaning in (("EITHER", EITHER), ("STORE", STORE)):
        while f"{word}(" in statements:
            before, _, rest = statements.partition(f"{word}(")
            depth, length = 1, 0
            while depth:
                depth += {"(": 1, ")": -1}.get(rest[length], 0)
                length += 1
            statements = before + meaning.format(rest[: length - 1]) + rest[length:]
    return f'{HEAD}{DECLARATIONS}int main(void) {{ {statements} __CPROVER_assert(first[0] == 0, "{CLAIM}"); return 0; }}\n'


def store_is_seen_and_pointers_reported(tmp_path: Path, text: str) -> tuple[bool, list[str]]:
    ctx = enum_context(tmp_path)
    read = operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "unit", DirectRuns(ctx, []), ())
    assert isinstance(read.text, str), read.text
    unit = tmp_path / "unit.i"
    unit.write_text(read.text, encoding="utf-8")
    library = tmp_path / "+library_models.i"
    library.write_text(models_text(symbol_table(tmp_path, str(unit))))
    argv = ["cbmc", str(unit), str(library), "--unwind", "9", "--pointer-check", SHOW_POINTS_TO_SETS, "--trace", "--json-ui"]
    output = interpret_output(subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False).stdout)
    [claim] = [result for result in output.results or [] if result["description"] == CLAIM]
    lost = [lost_store(result) for result in output.results if result["description"] == LOST_STORE and result["status"] == PROPERTY_VIOLATED]
    return claim["status"] == PROPERTY_VIOLATED, [*lost, *unknown_pointers(output.messages, [read.tree])]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", CHOSEN_BY_A_CONDITION)
def test_cbmc_loses_a_store_through_a_pointer_that_a_condition_chooses(tmp_path, statements):
    assert store_is_seen_and_pointers_reported(tmp_path, program(statements)) == (False, [CHOSEN_BY_A_CONDITION[statements]])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", ACCESSES_OF_FLAGS)
def test_a_pointer_is_named_as_written_or_as_computed_but_never_by_an_inserted_name(tmp_path, statements):
    flags = FLAGS if "p[" in statements else ""
    assert store_is_seen_and_pointers_reported(tmp_path, program(flags + statements))[1] == ACCESSES_OF_FLAGS[statements]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", INTEGERS)
def test_a_pointer_made_from_an_address_in_an_integer_is_reported(tmp_path, statements):
    assert store_is_seen_and_pointers_reported(tmp_path, program(statements)) == (False, INTEGERS[statements])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", KNOWN_OBJECTS)
def test_a_store_through_an_assigned_pointer_is_seen(tmp_path, statements):
    without_a_comparison = program(statements).replace(COMPARISON, "return")
    assert COMPARISON in DECLARATIONS and store_is_seen_and_pointers_reported(tmp_path, without_a_comparison) == (True, [])


@pytest.mark.parametrize("targets", OF_THE_TARGETS)
def test_a_pointer_without_a_known_object_is_reported(targets):
    message = {"Pointer": "main::1::v!0@1..cell", "PointsToSet": list(targets)}
    assert unknown_pointers([message, {"messageText": "x"}], []) == (["v.cell in main()"] if OF_THE_TARGETS[targets] else [])


@pytest.mark.parametrize("targets", OF_THE_TARGETS)
@pytest.mark.parametrize("pointer, is_judged", [("load::src", True), ("store::dst", None), ("store_unknown_size::dst", False), ("way::dst", False)])
def test_the_pointer_a_memory_function_gets_is_judged_and_not_its_branches(targets, pointer, is_judged):
    message = {"Pointer": f"cast(__VERIFIER_leanc_{pointer}!0@2 + 1, empty*)", "PointsToSet": list(targets)}
    if is_judged is None:
        is_judged = bool(targets) and "unknown" not in targets
    assert bool(unknown_pointers([message], [])) == (OF_THE_TARGETS[targets] and is_judged)


READ_FROM_THE_HEAP = {
    "byte_extract_little_endian({ symex_dynamic::dynamic_object$0..key, symex_dynamic::dynamic_object$0..next }, pointer_offset(put::1::link!0@3), struct tag-n*)": (
        "a pointer that is read through link in put()"
    ),
    "symex_dynamic::dynamic_object$1#2..next": "a pointer in a block of the heap (dynamic_object$1.next)",
    "put::1::link$object#1": "link in put()",
    "byte_extract_little_endian(put::1::value!0@2#3..as, 0, signedbv[8]*)": "a pointer in value.as in put()",
    "byte_extract_little_endian(put::1::value!0@2#3..as, 8, struct tag-n*)": "a pointer in value.as in put()",
    "symex::invalid_object$122!0#1..card": THROUGH_NO_OBJECT,
}


@pytest.mark.parametrize("pointer", READ_FROM_THE_HEAP)
def test_a_pointer_of_the_heap_is_named_by_what_the_program_says(pointer):
    assert unknown_pointers([{"Pointer": pointer, "PointsToSet": ["unknown"]}], []) == [READ_FROM_THE_HEAP[pointer]]


REPORTED_TEXTS = """int snprintf(char *, unsigned long, const char *, ...); int puts(const char *);
struct loan { const char *title; };
int report(const struct loan *l, char *out) { return snprintf(out, 9, "%s;", l->title); }
int shown(const struct loan *l) {
    return puts(l->title); }
"""


@pytest.mark.parametrize("pointer, shown", [
    ("(byte_extract_little_endian(l#2..loans, 16, struct tag-book*) + 2)", None),
    ("snprintf::$tmp::tmp_if!0@1", "snprintf() in report.c"),
    ("leanc_text_length::text!0@1 + 2", "puts() in report.c or snprintf() in report.c"),
    ("puts::s!0@1", "puts() in report.c"),
])
def test_a_text_that_a_library_function_reads_is_named_by_the_calls_of_the_program(tmp_path, needs_clang, pointer, shown):
    units = [Unit("report.c", syntax_tree(tmp_path, REPORTED_TEXTS, "report.c"))]
    [found] = unknown_pointers([{"Pointer": pointer, "PointsToSet": ["unknown"]}], units)
    without_places = re.sub(r"(?<=\.c):\d+", "", found)
    assert without_places == f"a text that a library function reads: {shown}" if shown else "library" not in found


@pytest.mark.parametrize("pointer, is_read_through_no_object", [
    ("main::1::p$object!0@1#2..next", True),
    ("main::1::p$object..parts[[0]]..bytes", True),
    ("symex::invalid_object$1657!0", True),
    ("symex::invalid_object$1657!0 + 1", True),
    ("main::1::p!0@1..next", False),
    ("symex_dynamic::dynamic_object$1#2..next", False),
    ("(main::1::c!0@1 ? symex::invalid_object$1657!0 : main::1::p!0@1)", False),
    ("cast(main::1::p$object!0@1..next, empty*)", False),
])
def test_a_pointer_read_through_no_object_can_be_left_out_only_where_no_condition_chooses_a_pointer(pointer, is_read_through_no_object):
    message = {"Pointer": pointer, "PointsToSet": ["unknown"]}
    assert len(unknown_pointers([message], [])) == len(unknown_pointers([message], None, through_no_object=False)) == 1
    assert len(unknown_pointers([message], [], through_no_object=False)) == (0 if is_read_through_no_object else 1)


def test_an_unknown_target_beside_an_object_counts_only_where_a_condition_can_choose_it():
    mixed = {"Pointer": "f::p!0@1", "PointsToSet": ["unknown", "object_descriptor(first[0], 0)"]}
    assert unknown_pointers([mixed], None) == ["p in f()"]
    assert unknown_pointers([mixed], []) == []


PREDICATE = "static bool is_table(const unsigned char *at, const unsigned char *table) { return at == table; }"


def harness_that_chooses(choice: str) -> str:
    return HARNESS.replace("    size_t count", "    unsigned char spare[4] = {0};\n    size_t count").replace(
        "    unsigned total = w_tally(table,", f"    {choice}\n    unsigned total = w_tally(at,"
    ).replace("int main(", f"{PREDICATE}\nint main(")


KNOWN_CHOICE = "const unsigned char *at = nondet_bool() ? table : spare;"


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(("choice", "outcome"), [
    ("const unsigned char *at; LEANC_ASSUME(at == table || at == spare);", Outcome.INCONCLUSIVE),
    ("const unsigned char *at; LEANC_ASSUME(is_table(at, table));", Outcome.INCONCLUSIVE),
    (KNOWN_CHOICE, Outcome.PASS),
])
def test_the_bounded_gate_names_the_pointer_the_harness_leaves_open(tmp_path, choice, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=harness_that_chooses(choice)))
    found = [item for item in result.diagnostics if item.rule_id == UNKNOWN_POINTER_RULE_ID]
    in_the_harness = [unknown_pointer_diagnostic(["at in main()"]).message] if outcome is Outcome.INCONCLUSIVE else []
    assert result.outcome is outcome and len(found) == len(in_the_harness), result.summary
    assert result.details[APPROVED_FILE_PROBLEMS] == in_the_harness


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("choice", [KNOWN_CHOICE, f"{KNOWN_CHOICE} LEANC_ASSUME(at == table || at == spare);"])
def test_a_pointer_that_only_the_code_leaves_open_is_no_problem_of_the_harness(tmp_path, choice):
    source = tally_source("").replace("    if (count > 4) {\n", "    if (count > 4) {\n        unsigned char *unset;\n        *unset = 1;\n")
    result = run_cbmc(layout_project(tmp_path, source=source, harness=harness_that_chooses(choice)))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[UNKNOWN_POINTERS_DETAIL] == ["unset in w_tally()"], result.summary
    assert result.details[APPROVED_FILE_PROBLEMS] == []


COUNTED_WORDS = """#include "w.h"
unsigned w_tally(const unsigned char *table, size_t count)
{
    static const unsigned char *found[2];
    const unsigned char **words = {start};
    size_t used = 0;
    if (count > 1) {
        words = found;
        words[used++] = table;
    }
    unsigned total = 0;
    for (size_t i = 0; i < used + {more}; i++)
        total += words[i][0] == 0;
    return total * 0 + (count ? table[0] : 0u);
}
"""


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("start, more, outcome", [("NULL", 0, Outcome.PASS), ("NULL", 1, Outcome.FAIL), ("found", 1, Outcome.FAIL)])
def test_a_list_without_words_is_no_unknown_pointer(tmp_path, start, more, outcome):
    source = COUNTED_WORDS.replace("{start}", start).replace("{more}", str(more))
    result = run_cbmc(layout_project(tmp_path, source=source))
    assert result.outcome is outcome and result.details[UNKNOWN_POINTERS_DETAIL] == [], result.summary
    assert "pointers" not in result.details["argv"]


LINKED = "struct w_node { unsigned char value; const struct w_node *next; };"
VALUE_OF_THE_NEXT = """#include "w.h"
unsigned w_tally(const unsigned char *table, size_t count)
{
    const struct w_node *at = (const struct w_node *)table;
    return count > 0 && at->next ? at->next->value : 0u;
}
"""
TWO_NODES = "    struct w_node last = {1, NULL}, first = {2, &last};\n    {choice}\n    unsigned total = w_tally((const unsigned char *)at,"


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(("choice", "outcome", "named"), [
    ("const struct w_node *at; LEANC_ASSUME(at == &first || at == &last);", Outcome.FAIL, ["at in main()"]),
    ("const struct w_node *at = nondet_bool() ? &first : &last;", Outcome.PASS, []),
])
def test_a_pointer_check_that_fails_only_through_the_harness_is_a_problem_of_the_harness(tmp_path, choice, outcome, named):
    harness = HARNESS.replace("    unsigned total = w_tally(table,", TWO_NODES.replace("{choice}", choice))
    header = PLAIN_HEADER.replace("unsigned w_tally(", f"{LINKED}\nunsigned w_tally(")
    result = run_cbmc(layout_project(tmp_path, source=VALUE_OF_THE_NEXT, header=header, harness=harness))
    assert result.outcome is outcome and any("pointer_dereference" in item.id for item in result.failures) == bool(named), result.summary
    assert result.details[APPROVED_FILE_PROBLEMS] == [unknown_pointer_diagnostic([name]).message for name in named]


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("name", PROVED)
def test_the_inductive_gate_proves_loops_that_use_known_pointers(tmp_path, name):
    result = inductive_outcome(tmp_path, *PROVED[name])
    assert result.outcome is Outcome.PASS and result.details["unknown_pointers"] == [], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("name", NO_KNOWN_OBJECT)
def test_the_inductive_gate_refuses_a_pointer_that_may_have_an_unknown_object(tmp_path, name):
    result = inductive_outcome(tmp_path, *NO_KNOWN_OBJECT[name])
    assert result.outcome is Outcome.INCONCLUSIVE and LOST_WRITE in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_refuses_a_pointer_made_from_an_integer(tmp_path):
    source = WALK.replace("LOOP", LOOPS[0]).replace("int i = 0;", f"{MADE} int i = 0;")
    result = inductive_outcome(tmp_path, source, WALK_CONTRACT)
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["unknown_pointers"] == ["a pointer made from an integer in tally_below()"], result.summary
    assert result.details[APPROVED_FILE_PROBLEMS] == []


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_pointer_that_the_inductive_harness_makes_from_an_integer_holds_for_every_candidate(tmp_path):
    result = inductive_outcome(tmp_path, WALK.replace("LOOP", LOOPS[0]), WALK_CONTRACT, f"int x = nondet_int(); {MADE}")
    (named,) = result.details[APPROVED_FILE_PROBLEMS]
    assert result.outcome is Outcome.INCONCLUSIVE and "a pointer made from an integer in main()" in named and named in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_reports_a_missing_struct_that_the_code_uses(tmp_path):
    result = inductive_outcome(tmp_path, NULLABLE.replace("!to || (n < 0 || !to->at)", "n < 0"), NULLABLE_CONTRACT)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{NOT_NULL} at src/tally.c:7" in result.summary, result.summary
