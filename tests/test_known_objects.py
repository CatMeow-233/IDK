from __future__ import annotations

import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from enum_operand_support import SOURCE, DirectRuns, enum_context
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import exact_stores, run_cbmc
from leanc.backends.cbmc.argv import SHOW_POINTS_TO_SETS
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.library_models import KNOWN_OBJECT_FILE
from leanc.backends.cbmc.operand_conversions import ReadUnit, operands_converted
from leanc.backends.cbmc.output import PROPERTY_HOLDS, CbmcOutput, interpret_output
from leanc.backends.cbmc.program_inputs import MANDATORY_CHECKS_DIR, _inductive_texts
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_OBJECT, unknown_pointers
from leanc.backends.inductive import harness_operands
from leanc.backends.inductive.annotation import EditableUnit, match_contracts, with_clause_pointers_checked
from leanc.foundation.status import Outcome
from leanc.lang.c_expr import ClauseKind, parse_clause, used_pointers
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.pointer_stores import LostStore
from leanc.rules.pointer_uses import KNOWN_OBJECT_CHECK, not_null
from leanc.toolchain.context import leanc_runtime_dir

DECLARATIONS = f"""# 1 "{SOURCE}"
void *malloc(unsigned long); void free(void *); int memcmp(const void *, const void *, unsigned long); void __CPROVER_assume(_Bool);
void *memcpy(void *, const void *, unsigned long);
int nondet_int(void); _Bool nondet_bool(void); int *nondet_pointer(void);
struct node {{ struct node *left, *right; int key; }}; struct list {{ struct node *first, *last; }};
struct ops {{ int (*read)(int); int *cell; }}; struct device {{ const struct ops *ops; int level; }};
static int first[2], second[2]; static struct node one, two, three;
union word {{ int *p; double d; unsigned long n; unsigned char bytes[8]; }};
static int appended(struct list *l, struct node *n) {{ if (l == 0 || n == 0) return -1; n->right = 0; l->last->right = n; l->last = n; return 0; }}
static int used(const struct device *d) {{ if (!d || !d->ops || !d->ops->cell) return -1; *d->ops->cell = 9; return d->level; }}
struct part {{ float share; struct part *next; }};
static int scaled(struct part *p, const float *by) {{ if (!p || !by) return -1; p->next->share /= *by; return 0; }}
static int peek(const struct node *n) {{ return n && n->left && n->left->right ? n->left->right->key : -1; }}
static struct node *inserted(struct node *root, struct node *n) {{
    struct node **link = &root;
    while (*link) link = n->key < (*link)->key ? &(*link)->left : &(*link)->right;
    *link = n;
    return root;
}}
static _Bool starts_at(const struct list *l, int key) {{ return l && l->first && l->first->key == key; }}
static _Bool written(int *at, int i) {{ at[i] = 9; return 1; }}
static int *rebuilt(int *from) {{ int *to = 0; for (int i = 0; i < 8; i++) ((char *)&to)[i] = ((char *)&from)[i]; return to; }}
"""
MAYBE = "nondet_bool() ? &{0} : ({1} *)0"
BEHIND_A_NULL_POINTER = {
    "list": f"struct list l = {{&one, &one}}; struct list *to = {MAYBE.format('l', 'struct list')}; int e = appended(to, &two);"
    " __CPROVER_assert(e == (to ? 0 : -1) && one.right == (to ? &two : 0), CLAIM);",
    "field of a field": f"struct ops o = {{0, {MAYBE.format('first[0]', 'int')}}}; struct device d = {{{MAYBE.format('o', 'struct ops')}, 1}};"
    f" int e = used({MAYBE.format('d', 'struct device')}); __CPROVER_assert(first[0] == (e < 0 ? 0 : 9), CLAIM);",
    "tree": f"one.left = {MAYBE.format('two', 'struct node')}; two.right = {MAYBE.format('three', 'struct node')}; three.key = 5;"
    f" int k = peek({MAYBE.format('one', 'struct node')}); __CPROVER_assert(k == -1 || k == 5, CLAIM);",
    "insertion": "one.key = nondet_int(); two.key = nondet_int(); three.key = nondet_int(); struct node *root = 0;"
    " root = inserted(root, &one); root = inserted(root, &two); root = inserted(root, &three);"
    " __CPROVER_assert(root == &one && (two.key < one.key ? one.left == &two : one.right == &two), CLAIM);",
    "assumption": f"struct list l = {{&one, &one}}; one.key = nondet_int(); __CPROVER_assume(starts_at({MAYBE.format('l', 'struct list')}, 5));"
    " __CPROVER_assert(one.key == 5, CLAIM);",
    "quotient in place": f"float by = 2; struct part last = {{8, 0}}, own = {{0, &last}}; struct part *to = {MAYBE.format('own', 'struct part')};"
    " int e = scaled(to, &by); __CPROVER_assert(last.share == (e ? 8 : 4), CLAIM);",
}
WRONG = {
    "list": ("l->last = n; return 0;", "return 0;", "l.last == (to ? &two : &one)"),
    "field of a field": ("*d->ops->cell = 9;", "if (d->level) *d->ops->cell = 8;", None),
    "tree": ("n->left->right->key : -1", "n->left->key : -1", None),
    "insertion": ("? &(*link)->left : &(*link)->right", "? &(*link)->right : &(*link)->left", None),
    "assumption": ("l->first->key == key;", "l->first->key >= key;", None),
}
KEPT = '__CPROVER_assert(first[0] == 0, "the store is lost");'
STORE = f"*p = 9; {KEPT}"
SAME_BYTES = "int *p, *q = first; if (memcmp(&p, &q, sizeof p) != 0) return 0;"
IN_A_DOUBLE = "union word from, to; from.p = {0}; to.d = from.d; int *p = to.p;"
COPIED = "union word from, copy; from.p = first; if (nondet_bool()) copy.p = {0}; else copy.d = from.d;"
AT_AN_ELEMENT = f"{COPIED} int *p = copy.p, *q; __CPROVER_assume(q == second);"
LIST = BEHIND_A_NULL_POINTER["list"].partition(" __CPROVER_assert")[0]
A_NUMBER = f"{LIST} {COPIED.format('0')} if (copy.n == 0) return 0; int i = nondet_bool();"
AT_ANOTHER_ELEMENT = f"{LIST} first[1] = 1; int *at[2] = {{&first[1], rebuilt(first)}}, *p = at[nondet_bool()], nine = 9;"
LOST = [
    f"{SAME_BYTES} {STORE}",
    f"int *p, *q = first; if (*(unsigned long *)&p != *(unsigned long *)&q) return 0; {STORE}",
    f"int *p; if (!__CPROVER_same_object(p, first) || __CPROVER_POINTER_OFFSET(p) != 0) return 0; {STORE}",
    f"int *p = nondet_pointer(), *q = first; if (memcmp(&p, &q, sizeof p) != 0) return 0; {STORE}",
    f"{IN_A_DOUBLE.format('first')} {STORE}",
    f"int *p; __CPROVER_assume(p == first || p == second); {STORE}",
    f"struct ops o; __CPROVER_assume(o.cell == first || o.cell == second); int *p = o.cell; {STORE}",
    f"{AT_AN_ELEMENT.format('second')} {STORE}",
    f"{AT_AN_ELEMENT.format('&first[1]')} {STORE}",
    f"{LIST} {COPIED.format('&first[1]')} int *p = copy.p; {STORE}",
    f"{LIST} {COPIED.format('second')} int nine = 9; memcpy(copy.p, &nine, sizeof nine); {KEPT}",
    f"{A_NUMBER} ((int *)copy.n)[i] = 9; {KEPT}",
    f"{A_NUMBER} ((int *)(copy.n += 0))[i] = 9; {KEPT}",
    f"int *p, i = nondet_bool(); __CPROVER_assume(p == first || p == second); __CPROVER_assume(written(p, i)); {KEPT}",
    f"{AT_ANOTHER_ELEMENT} {STORE}",
    f"{AT_ANOTHER_ELEMENT} memcpy(p, &nine, sizeof nine); {KEPT}",
    f"{AT_ANOTHER_ELEMENT} if (__builtin_add_overflow(4, 5, p)) return 0; {KEPT}",
    f"{AT_ANOTHER_ELEMENT} __atomic_store_n(p, 9, 5); {KEPT}",
]
LOST_ELEMENT = (
    "union word from, to; from.p = &first[1]; if (nondet_bool()) to.p = first; else to.d = from.d; int *p = to.p, *q; __CPROVER_assume(q == second);"
    ' *p = 9; __CPROVER_assert(first[1] == 0, "the store is lost");'
)
CHECKED, HELPER = "f::$tmp::tmp_statement_expression$2!0@1", f"{KNOWN_OBJECT_CHECK}::1::first!0@3"
AN_OBJECT, INSIDE_AN_OBJECT = "object_descriptor(w, 0)", "object_descriptor(w, 8)"
TARGETS = {
    (CHECKED, "unknown"): True,
    (f"{CHECKED} + cast(f::1::i!0@1#2, signedbv[64])", "unknown"): True,
    (f"cast({CHECKED}, signedbv[8]*)", "unknown", AN_OBJECT): True,
    (CHECKED, "unknown", INSIDE_AN_OBJECT): True,
    (HELPER, "unknown", AN_OBJECT): True,
    (HELPER, "unknown", "object_descriptor(w[0], unknown)"): True,
    (HELPER, INSIDE_AN_OBJECT): True,
    (HELPER, "unknown", INSIDE_AN_OBJECT): True,
    (HELPER, "unknown", "object_descriptor(integer_address, unknown)"): True,
    (HELPER, "object_descriptor(integer_address, unknown)"): False,
    (HELPER, "object_descriptor(integer_address, unknown)", "object_descriptor(NULL-object, unknown)", AN_OBJECT): True,
    (CHECKED, "unknown", "object_descriptor(f::1::p$object, 0)"): True,
    (CHECKED, "object_descriptor(f::1::p$object, 0)"): False,
    (CHECKED.replace("f::", "strlen::"), "unknown"): False,
    ("f::1::p!0@1", "unknown"): False,
    (f"{CHECKED}..next", "unknown"): False,
}
HIDDEN_ACCESSES = [
    "static int at(int (*f)(int)) { return (*({ int (*g)(int) = f; g; }))(1); }",
    "static void clear(int *p) { __CPROVER_havoc_object(({ int *q = p; q; })); }",
    "static void clear(unsigned long n) { __CPROVER_havoc_object((int *)(n += 4)); }",
    "static void clear(unsigned long n) { *(int *)({ n += 4; }) = 0; }",
]
CHECK_RE = re.compile(r"\(\{ __auto_type lean_c_pointer_used = \(([^(){}]*)\);")
PLACES = """typedef int lanes __attribute__((vector_size(16))); int fflush(struct _IO_FILE *); long __isoc23_strtol(const char *, char **, int);
static int places(struct node *n, struct node nodes[], int i, int table[2][3], int **rows, const char *text, int (*call)(int), lanes *four, lanes two, void (**hooks)(int (*)(int)), struct _IO_FILE *log)
{
    struct node own = {0, 0, 1}, *moved = &own; int cells[2] = {0, 0}; const int size = sizeof n->key; const char *digits = text;
    n->key = own.key + moved->key + cells[i] + table[i][1] + rows[i][2]; *(n + 1) = nodes[i]; *text++; (&own)->key = (*call)(size) + (two + two)[i] + two[1] + four[1][2]; *(hooks + i) = 0;
    memcmp(text + i, "text", 4); places(n, nodes, i, table, rows, text, call, four, two, hooks, log); free(n ? n : &own); __sync_fetch_and_add(&n->key, 1); fflush(log);
    __isoc23_strtol(digits + i, 0, size);
    return "text"[i] + __extension__ ({ struct node *inner = n; inner; })->key;
}
"""
USED_POINTERS = {
    "a->b->c[i] == *p": ["a", "a->b", "a->b->c", "p"],
    "s.b[i] < n && !q[*r]": ["s.b", "r", "q"],
    "(*pp)->size - i": ["pp", "(*pp)"],
    "i <= n": [],
}
TWO_LOOPS = """void fill(struct box *b, int n)
{
    if (n > 0)
        while (b->left > 0) { b->left--; }
    for (int i = 0; i < n; i++) { b->cells[i] = 0; }
    for (n = 0; n < 4; n++) { b[n].left = 0; }
}
"""
CHECKED_BEFORE = {"while (b->left": ["b"], "for (int i": ["b", "rows"], "for (n = 0": ["b", "row"]}
BOX = """#include "w.h"
struct box { const unsigned char *cells; size_t count; };
static unsigned last_of(const struct box *b, const size_t *n)
{
    if (!b || (!n || !*n))
        return 0;
    return *b->cells;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct box own = {table, count};
    return last_of(count & 1 ? &own : 0, count > 1 ? &count : 0);
}
"""
CHOSEN_TABLE = "const unsigned char *at; LEANC_ASSUME(at == table || at == spare);"
CALL_WITH_THE_TABLE = "    unsigned total = w_tally({},"
FROM_STATEMENTS = "({ const unsigned char *at = table; at; })"


def with_a_chosen_table(call: str) -> str:
    declared = HARNESS.replace("    size_t count", "    unsigned char spare[4] = {0};\n    size_t count")
    return declared.replace(CALL_WITH_THE_TABLE.format("table"), f"    {CHOSEN_TABLE}\n{call}")


def read_unit(tmp_path: Path, text: str) -> ReadUnit:
    ctx = enum_context(tmp_path)
    return operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "unit", DirectRuns(ctx, []), ())


def program(statements: str, declarations: str = DECLARATIONS) -> str:
    return f"{declarations}int main(void) {{ {statements.replace('CLAIM', chr(34) + 'claim' + chr(34))} return 0; }}\n"


def cbmc(tmp_path: Path, text: str, *files: Path) -> CbmcOutput:
    unit = tmp_path / "unit.i"
    unit.write_text(text, encoding="utf-8")
    argv = ["cbmc", str(unit), *map(str, files), "--unwind", "9", "--unwinding-assertions", "--pointer-check", SHOW_POINTS_TO_SETS, "--json-ui"]
    return interpret_output(subprocess.run(argv, capture_output=True, text=True, timeout=240, check=False).stdout)


def failed(output: CbmcOutput) -> set[str]:
    assert output.results, output.errors
    return {result["description"] for result in output.results if result["status"] != PROPERTY_HOLDS}


def both_runs(tmp_path: Path, text: str) -> tuple[set[str], list[str], set[str], list[str]]:
    read = read_unit(tmp_path, text)
    plain = cbmc(tmp_path, read.text)
    checked = cbmc(tmp_path, read.with_pointer_checks.text, leanc_runtime_dir() / KNOWN_OBJECT_FILE)
    trees = [read.tree]
    return failed(plain), unknown_pointers(plain.messages, trees), failed(checked), unknown_pointers(checked.messages, trees, has_checks=True)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", BEHIND_A_NULL_POINTER)
def test_a_pointer_read_behind_a_null_pointer_is_proved_to_have_a_known_object(tmp_path, name):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(BEHIND_A_NULL_POINTER[name]))
    assert plain == checked == set() and unknown and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", WRONG)
def test_the_run_with_the_checks_still_finds_the_wrong_neighbour(tmp_path, name):
    correct, wrong, claim = WRONG[name]
    statements = BEHIND_A_NULL_POINTER[name] + (f' __CPROVER_assert({claim}, "claim");' if claim else "")
    text = program(statements)
    assert text.count(correct) == 1
    _, _, checked, _ = both_runs(tmp_path, text.replace(correct, wrong))
    assert checked == {"claim"}


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("statements", [*LOST, LOST_ELEMENT])
def test_a_lost_store_that_no_pointer_check_reports_is_not_proved(tmp_path, statements):
    plain, unknown, checked, unproved = both_runs(tmp_path, program(statements))
    assert plain == set() and unknown and (KNOWN_OBJECT in checked or unproved)


@pytest.mark.parametrize("message", TARGETS)
def test_an_unknown_target_counts_as_checked_only_behind_an_inserted_check(message):
    pointer, *targets = message
    unit = SimpleNamespace(functions={"f": {"kind": "FunctionDecl"}})
    assert (unknown_pointers([{"Pointer": pointer, "PointsToSet": targets}], [unit], has_checks=True) == []) == TARGETS[message]


@pytest.mark.usefixtures("needs_clang")
def test_every_access_through_a_pointer_variable_gets_a_check(tmp_path):
    read = read_unit(tmp_path, program("lanes none = {0}; return places(0, 0, 0, 0, 0, 0, 0, 0, none, 0, 0);", DECLARATIONS + PLACES))
    _, start, text = read.with_pointer_checks.text.partition("static int places")
    checked = CHECK_RE.findall(text)
    assert checked == ["n", "moved", "table", "rows", "n", "nodes", "text++", "four", "hooks", "text", "n ? n : &own", "n", "digits"]
    inserted = [check for check in read.inserted.pointers if check.begin > read.checked.index(start)]
    assert text.count(KNOWN_OBJECT) == len(inserted) == text.count(NOT_NULL) + 3


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("declarations", [*HIDDEN_ACCESSES, "static int lean_c_pointer_used;", f"_Bool {KNOWN_OBJECT_CHECK}(const void *);"])
def test_a_unit_that_cannot_take_the_checks_keeps_its_refusal(tmp_path, declarations):
    assert read_unit(tmp_path, program("", f"{DECLARATIONS}{declarations}\n")).with_pointer_checks is None


@pytest.mark.usefixtures("needs_clang")
def test_the_inductive_gate_builds_no_second_program_around_such_a_unit(tmp_path, monkeypatch):
    read = read_unit(tmp_path, program("", f"{DECLARATIONS}{HIDDEN_ACCESSES[0]}\n"))
    ctx = SimpleNamespace(spec=SimpleNamespace(inductive=True))
    assert list(_inductive_texts(ctx, read)) == [MANDATORY_CHECKS_DIR]
    monkeypatch.setattr(harness_operands, "operands_converted", lambda *_: read)
    monkeypatch.setattr(harness_operands, "checked_program", lambda _: read.tells)
    steps = SimpleNamespace(ctx=ctx, limits=None)
    assert isinstance(harness_operands.converted_harness(steps, tmp_path, SOURCE, read.checked), harness_operands.ConvertedHarness)
    refused = harness_operands.converted_harness(steps, tmp_path, SOURCE, read.checked, pointer_checks=True)
    assert refused.summary == f"{SOURCE} {harness_operands.NO_POINTER_CHECKS}"


@pytest.mark.parametrize("clause", USED_POINTERS)
def test_the_pointers_that_a_clause_reads_through_are_found(clause):
    kind = ClauseKind.DECREASES if "-" in clause.replace("->", "") else ClauseKind.INVARIANT
    assert [pointer.render() for pointer in used_pointers(parse_clause(clause, kind))] == USED_POINTERS[clause]


def contract(line: int, invariant: str, assigns: str, decreases: str) -> LoopContract:
    invariants, targets = (parse_clause(invariant, ClauseKind.INVARIANT),), (parse_clause(assigns, ClauseKind.ASSIGNS),)
    return LoopContract("src/box.c", line, invariants, targets, parse_clause(decreases, ClauseKind.DECREASES))


def test_a_loop_starts_behind_a_check_of_the_pointers_in_its_contract():
    marked = f'# 1 "src/box.c"\n{TWO_LOOPS}'
    contracts = [
        contract(4, "0 <= b->left", "b->left", "b->left"),
        contract(5, "rows[i][0] == 0", "__CPROVER_object_whole(b->cells)", "n - i"),
        contract(6, "row[n][0] == 0", "b->left", "4 - n"),
    ]
    unit = EditableUnit(0, "src/box.c", marked, TWO_LOOPS)
    match = match_contracts([unit], contracts)
    expected = marked.replace("}\n    ", "} }\n    ").replace("= 0; }\n}", "= 0; } }\n}")
    for start, pointers in CHECKED_BEFORE.items():
        expected = expected.replace(start, "{ " + "".join(map(not_null, pointers)) + start)
    assert match.problems == () and with_clause_pointers_checked(unit, match.matched).pp == expected


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_accepts_a_field_behind_a_null_check(tmp_path):
    result = run_cbmc(layout_project(tmp_path, source=BOX))
    assert result.outcome is Outcome.PASS and result.details["unknown_pointers"] == [], result.summary
    assert result.details["raw"]["pointers"] != result.details["raw"]["verify"]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_store_that_only_the_second_run_loses_keeps_the_gate_from_passing(tmp_path, monkeypatch):
    lost = frozenset({LostStore("src/w.c", 9, "w_tally")})
    monkeypatch.setattr(exact_stores, "may_lose_bytes", lambda *_: True)
    monkeypatch.setattr(exact_stores, "lost_stores", lambda argv, *_: lost if any("verify_pointers" in argument for argument in argv) else frozenset())
    result = run_cbmc(layout_project(tmp_path, source=BOX))
    assert result.outcome is Outcome.INCONCLUSIVE and "src/w.c:9" in result.details["store_problem"], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_coverage_of_a_program_that_was_verified_twice_counts_no_inserted_check(tmp_path):
    ctx = layout_project(tmp_path, source=BOX)
    ctx.spec.verification.coverage = True
    result = run_cbmc(ctx)
    [covered] = result.details["coverage"].values()
    assert result.outcome is Outcome.PASS and "pointers" in result.details["raw"], result.summary
    assert covered["covered"] == covered["goals"] > 0 and result.details["unreached_code"] == {"files": {}}


STOPPED = {
    "time": (Outcome.TIMEOUT, "timed out"),
    "memory": (Outcome.ERROR, "ran out of memory (verification.memory_mb="),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("limit", STOPPED)
def test_a_second_run_that_reaches_a_limit_is_no_refusal_of_a_pointer(tmp_path, monkeypatch, limit):
    outcome, why = STOPPED[limit]
    finished = CbmcGate.execute_checked

    def stopped(gate, mode, *arguments):
        run, problem = finished(gate, mode, *arguments)
        if mode != "pointers":
            return run, problem
        if limit == "time":
            return run, ToolProblem(outcome, why)
        run.proc.stderr = "SAT checker ran out of memory"
        return run, problem

    monkeypatch.setattr(CbmcGate, "execute_checked", stopped)
    result = run_cbmc(layout_project(tmp_path, source=BOX))
    assert result.outcome is outcome and why in result.summary and "first run found nothing wrong" in result.summary, result.summary
    assert result.details["unknown_pointers"] and UNKNOWN_OBJECT not in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_names_the_line_that_uses_a_pointer_without_a_known_object(tmp_path):
    result = run_cbmc(layout_project(tmp_path, source=BOX, harness=with_a_chosen_table(CALL_WITH_THE_TABLE.format("at"))))
    assert result.outcome is Outcome.INCONCLUSIVE and "used at src/w.c:7 in last_of()" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_second_run_judges_a_pointer_that_has_no_check(tmp_path):
    harness = with_a_chosen_table(f"    __CPROVER_havoc_object((void *)at);\n{CALL_WITH_THE_TABLE.format('spare')}")
    result = run_cbmc(layout_project(tmp_path, source=BOX, harness=harness))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["unknown_pointers"], result.summary
    assert "pointers" in result.details["raw"] and "used at" not in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_one_unit_that_cannot_take_the_checks_keeps_the_refusal(tmp_path):
    harness = HARNESS.replace(CALL_WITH_THE_TABLE.format("table"), CALL_WITH_THE_TABLE.format(FROM_STATEMENTS))
    result = run_cbmc(layout_project(tmp_path, source=BOX, harness=harness))
    assert result.outcome is Outcome.INCONCLUSIVE and result.details["unknown_pointers"], result.summary
    assert FROM_STATEMENTS in harness and "pointers" not in result.details["raw"]


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_reports_the_counterexample_behind_the_null_check(tmp_path):
    result = run_cbmc(layout_project(tmp_path, source=BOX.replace("*b->cells", "b->cells[*n + 3]")))
    assert result.outcome is Outcome.FAIL, result.summary
