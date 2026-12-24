from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from enum_operand_support import SOURCE, DirectRuns, enum_context
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from record_layout_support import HARNESS, layout_project, tally_source

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.operand_conversions import operands_converted
from leanc.backends.cbmc.output import PROPERTY_VIOLATED, interpret_output
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTER_RULE_ID, unknown_pointers
from leanc.backends.inductive import run_inductive
from leanc.foundation.status import Outcome

HEAD = f'# 1 "{SOURCE}"\n'
DECLARATIONS = """void *malloc(unsigned long); void *memcpy(void *, const void *, unsigned long); void __CPROVER_assume(_Bool);
int nondet_int(void); _Bool nondet_bool(void); int *nondet_pointer(void); unsigned long nondet_ulong(void);
struct view { int *cell; int count; }; struct view nondet_view(void); extern struct view shared;
static int first[2], second[2];
static _Bool is_valid(const struct view *view) { return view->cell == first && view->count == 2; }
static int opened(struct view *view, int **cell, int mode) { if (mode < 0) return -1; view->cell = first; *cell = first; return 0; }
"""
CLAIM = "the store is lost"
EITHER = "__CPROVER_assume({0} == first || {0} == second);"
STORE = "*({0}) = 9;"
CHOSEN_BY_A_CONDITION = {
    "struct view v; EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v = nondet_view(); EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v = nondet_view(); __CPROVER_assume(is_valid(&v)); STORE(v.cell)": "v.cell in main()",
    "struct view v; _Bool good = v.cell == first; if (!good) return 0; STORE(v.cell)": "v.cell in main()",
    "struct view v[2]; EITHER(v[1].cell) STORE(v[1].cell)": "v[1].cell in main()",
    "struct view *v = malloc(sizeof *v); if (!v) return 0; EITHER(v->cell) STORE(v->cell)": "dynamic_object.cell in symex_dynamic()",
    "int k = nondet_int(); struct view v; __CPROVER_assume(0 <= k && k < 1 && v.cell == &first[k]); STORE(v.cell)": "v.cell in main()",
    "int *p; EITHER(p) STORE(p)": "p in main()",
    "int *p = nondet_pointer(); EITHER(p) STORE(p)": "p in main()",
    "EITHER(shared.cell) STORE(shared.cell)": "shared.cell",
    "struct view v = nondet_view(); if (nondet_bool()) v.cell = second; EITHER(v.cell) STORE(v.cell)": "v.cell in main()",
    "struct view v; __CPROVER_assume(__CPROVER_same_object(v.cell, first) && __CPROVER_POINTER_OFFSET(v.cell) == 0); STORE(v.cell)": "v.cell in main()",
    "unsigned long a = nondet_ulong(); __CPROVER_assume(a == (unsigned long)first || a == (unsigned long)second); STORE((int *)a)": (
        "cast(a, signedbv[32]*) in main()"
    ),
}
KNOWN_OBJECTS = [
    "int *p = nondet_bool() ? first : second; EITHER(p) STORE(p)",
    "struct view v; v.cell = nondet_bool() ? first : second; EITHER(v.cell) STORE(v.cell)",
    "struct view v = nondet_view(); __CPROVER_assume(v.cell == first); STORE(v.cell)",
    "struct view v; int *p; if (opened(&v, &p, nondet_int()) != 0) return 0; STORE(v.cell) STORE(p)",
    "struct view *v = malloc(sizeof *v); int *p; if (!v || opened(v, &p, nondet_int()) != 0) return 0; STORE(v->cell) STORE(p)",
    "int *p = first; char bytes[8]; memcpy(bytes, &p, 8); int *q; memcpy(&q, bytes, 8); EITHER(q) STORE(q)",
    "int *p = nondet_bool() ? &first[0] : (int *)0; if (p) STORE(p)",
    "int n = nondet_int(); __CPROVER_assume(0 <= n && n < 2); int *p = nondet_bool() ? &first[0] : (int *)0; if (p) STORE(p + n)",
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
LOOPS = ["while (at != end) { at = &a[i + 1]; i++; }", "for (; at != end; at = &a[i]) { i++; }"]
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
    read = operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "unit", DirectRuns(ctx, []))
    assert isinstance(read.text, str), read.text
    unit = tmp_path / "unit.i"
    unit.write_text(read.text, encoding="utf-8")
    argv = ["cbmc", str(unit), "--unwind", "4", "--pointer-check", SHOW_POINTS_TO_SETS, "--json-ui"]
    output = interpret_output(subprocess.run(argv, capture_output=True, text=True, timeout=120, check=False).stdout)
    [claim] = [result for result in output.results or [] if result["description"] == CLAIM]
    return claim["status"] == PROPERTY_VIOLATED, unknown_pointers(output.messages, [read.tree])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", CHOSEN_BY_A_CONDITION)
def test_cbmc_loses_a_store_through_a_pointer_that_a_condition_chooses(tmp_path, statements):
    assert store_is_seen_and_pointers_reported(tmp_path, program(statements)) == (False, [CHOSEN_BY_A_CONDITION[statements]])


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", KNOWN_OBJECTS)
def test_a_store_through_an_assigned_pointer_is_seen(tmp_path, statements):
    assert store_is_seen_and_pointers_reported(tmp_path, program(statements)) == (True, [])


@pytest.mark.parametrize("targets", OF_THE_TARGETS)
def test_a_pointer_without_a_known_object_is_reported(targets):
    message = {"Pointer": "main::1::v!0@1..cell", "PointsToSet": list(targets)}
    assert unknown_pointers([message, {"messageText": "x"}], []) == (["v.cell in main()"] if OF_THE_TARGETS[targets] else [])


def test_an_unknown_target_beside_an_object_counts_only_where_a_condition_can_choose_it():
    mixed = {"Pointer": "f::p!0@1", "PointsToSet": ["unknown", "object_descriptor(first[0], 0)"]}
    any_object = {**mixed, "PointsToSet": [*mixed["PointsToSet"], "object_descriptor(NULL-object, unknown)"]}
    assert unknown_pointers([mixed], None) == ["p in f()"]
    assert unknown_pointers([mixed], [], from_arbitrary_states=True) == ["p in f()"]
    assert unknown_pointers([any_object], [], from_arbitrary_states=True) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(("choice", "outcome"), [
    ("const unsigned char *at; LEANC_ASSUME(at == table || at == spare);", Outcome.INCONCLUSIVE),
    ("const unsigned char *at = nondet_bool() ? table : spare;", Outcome.PASS),
])
def test_the_bounded_gate_names_the_pointer_the_harness_leaves_open(tmp_path, choice, outcome):
    harness = HARNESS.replace("    size_t count", "    unsigned char spare[4] = {0};\n    size_t count").replace(
        "    unsigned total = w_tally(table,", f"    {choice}\n    unsigned total = w_tally(at,"
    )
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=harness))
    found = [item for item in result.diagnostics if item.rule_id == UNKNOWN_POINTER_RULE_ID]
    assert result.outcome is outcome and len(found) == (outcome is Outcome.INCONCLUSIVE), result.summary
    assert result.details[APPROVED_FILE_PROBLEMS] == [item.message for item in found]


def inductive_outcome(tmp_path, source: str, contract: dict):
    tmp_path.mkdir(exist_ok=True)
    path = tmp_path / "tally.c"
    path.write_text(source, encoding="utf-8")
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    ctx = tally_context(
        tmp_path, data=tally_spec_data(("tally_below",)), source=path, contracts=json.dumps({"loops": [contract]}), extra={INDUCTIVE_HARNESS: harness}
    )
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    return run_inductive(ctx)


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("loop", LOOPS)
def test_the_inductive_gate_proves_a_loop_that_ends_at_the_end_pointer(tmp_path, loop):
    result = inductive_outcome(tmp_path, WALK.replace("LOOP", loop), WALK_CONTRACT)
    assert result.outcome is Outcome.PASS and result.details["unknown_pointers"] == [], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_refuses_a_pointer_that_only_an_invariant_knows(tmp_path):
    result = inductive_outcome(tmp_path, WHOLE_STRUCT, WHOLE_STRUCT_CONTRACT)
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["unknown_pointers"] == ["next.at in tally_below()"], result.summary
