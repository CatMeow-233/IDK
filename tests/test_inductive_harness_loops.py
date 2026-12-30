from __future__ import annotations

from pathlib import Path

import pytest
from inductive_build_support import INDUCTIVE_HARNESS, TALLY_SOURCE, tally_context, tally_spec_data
from inductive_gate_support import codes
from inductive_replay_support import cbmc_checked
from inductive_soundness_support import BELOW, below_contract, only_codes

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive.harness_calls import harness_layout, instrumented_harness
from leanc.backends.inductive.loops import RUN_BY_A_CONTRACTED_LOOP
from leanc.foundation.models import StageResult
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

UNWIND = 6
HARNESS = """#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "tally.h"
#define EACH(i, n) for (int i = 0; i < (n); i++)
struct cell {{ int value; _Bool marked; }};
static unsigned calls;
static void fill(int *at, int n) {{ for (int i = 0; i < n; i++) at[i] = 7; }}
static int less(int left, int right) {{ calls++; return left < right; }}
{helper}
int main(void)
{{
    int a[4] = {{0}}, n = nondet_int(), k = 0;
    {before}
    LEANC_ASSUME(1 <= n && n <= 4);
    {call}
    {after}
    LEANC_REACH("end");
    return 0;
}}
"""
RUN = """static void run(int *a, int n, int times)
{
    for (int i = 0; i < times; i++) { a[i] = i; int c = tally_below(a, n, 7); assert(0 <= c); }
}"""
CALL = "int c = tally_below(a, n, 7); assert(0 <= c && c <= n);"
BEFORE = {
    "an index": "for (int i = 0; i < 4; i++) a[i] = i;",
    "braces": "for (int i = 0; i < 4; i++) { a[i] = 7; k++; }",
    "while": "while (k < 4) { a[k] = 97; k++; }",
    "a write in the condition": "k = 4; while (k-- > 0) a[k] = 7;",
    "a write in the condition of a for loop": "for (k = 0; k++ < 4;) a[k - 1] = 7;",
    "a call in the condition": "for (k = 0; less(k, 4); k++) a[k] = 7;",
    "do": "do a[k] = 7; while (++k < 4);",
    "do behind an if without braces": "if (n > 2) do { a[k] = 7; } while (++k < 4); else a[0] = 7;",
    "no condition": "for (;;) { if (k == 4) break; a[k++] = 7; }",
    "no body": "for (; k < 4; a[k++] = 7);",
    "two loops": "for (int i = 0; i < 2; i++) for (int j = 0; j < 2; j++) a[2 * i + j] = 7;",
    "a loop of a macro": "EACH(i, 4) { if (i == 2) continue; a[i] = 7; }",
    "a helper": "fill(a, 4); fill(a, 2);",
    "a semicolon in the header": "for (int i = ({ int z = 0; z; }); i < \";\"[0] - 55; i++) a[i] = 7;",
    "a member": "struct cell cells[4]; for (int i = 0; i < 4; i++) cells[i].marked = 1; a[0] = cells[3].marked;",
}
AFTER = {
    "a copy": "int copy[4]; for (int i = 0; i < 4; i++) copy[i] = a[i]; assert(copy[1] == a[1]);",
    "a count": "int seen = 0; for (int i = 0; i < n; i++) seen += a[i] == 0; assert(seen == n);",
    "marks": "char sent[4] = {0}; for (int i = 0; i < n; i++) if (a[i] == 0) sent[i] = 1; assert(sent[0] == 1);",
    "assertions only": "for (int i = 0; i < 4; i++) assert(a[i] == 0);",
}
WRONG = {
    "a wrong value": (BEFORE["an index"], "assert(a[2] == 3);"),
    "a loop that writes too far": ("for (int i = 0; i <= 4; i++) a[i] = 7;", ""),
    "a wrong copy": ("", "int copy[4]; for (int i = 0; i < 3; i++) copy[i] = a[i]; assert(copy[3] == a[3]);"),
}


def _checked(tmp_path: Path, contracts: str, texts: dict[str, str]) -> StageResult:
    return run_inductive(cbmc_checked(tally_context(tmp_path, data=tally_spec_data(BELOW, unwind=UNWIND), contracts=contracts, extra=texts)))


def _gate(tmp_path: Path, *, before: str = "", call: str = CALL, after: str = "", helper: str = "") -> StageResult:
    return _checked(tmp_path, below_contract(6), {INDUCTIVE_HARNESS: HARNESS.format(before=before, call=call, after=after, helper=helper)})


@pytest.mark.parametrize("name", BEFORE)
def test_a_loop_of_the_harness_may_write_before_the_claimed_call(tmp_path, needs_cbmc, name):
    result = _gate(tmp_path, before=BEFORE[name])
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("name", AFTER)
def test_a_loop_of_the_harness_may_write_after_the_claimed_call(tmp_path, needs_cbmc, name):
    result = _gate(tmp_path, after=AFTER[name])
    assert result.outcome is Outcome.PASS, result.summary


def test_a_loop_of_the_harness_may_hold_the_claimed_call_and_only_one(tmp_path, needs_cbmc):
    once, twice = (_gate(tmp_path / str(times), call=f"run(a, n, {times});", helper=RUN) for times in (1, 2))
    assert once.outcome is Outcome.PASS, once.summary
    assert twice.outcome is Outcome.ERROR and "leanc_claimed_call:tally_below" in twice.summary


@pytest.mark.parametrize("name", WRONG)
def test_what_a_loop_of_the_harness_really_does_is_still_checked(tmp_path, needs_cbmc, name):
    before, after = WRONG[name]
    result = _gate(tmp_path, before=before, after=after)
    assert result.outcome is Outcome.INCONCLUSIVE and only_codes(result) == {Reason.PROPERTY_UNPROVED}, result.summary


STUB = """#include "tally.h"
int tally_below(const int *a, int n, int x)
{
    int c = 0;
    for (int i = 0; i < n; i++) {
        if (a[i] < x) {
            c++;
        }
        CALL;
    }
    return c;
}
"""
STUB_HEADER = "#ifndef TALLY_H\n#define TALLY_H\nvoid send(int count);\nint tally_below(const int *a, int n, int x);\n#endif\n"
STUB_HARNESS = """#include <assert.h>
#include "leanc.h"
#include "tally.h"
static int sent;
{stub}
int main(void)
{{
    int a[4] = {{0}}, n = nondet_int();
    sent = 0;
    LEANC_ASSUME(1 <= n && n <= 4);
    int c = tally_below(a, n, 7);
    assert(sent <= 1);
    LEANC_REACH("end");
    return c < 0;
}}
"""
STUBS = {
    "a first write to a variable of the loop": "void send(int count) { for (int i = 0; i < count; i++) { int one = 1; sent += one; } }",
    "a plain write": "void send(int count) { for (int i = 0; i < count; i++) sent++; }",
    "a loop of goto": "void send(int count) { int i = 0; more: { int one = 1; sent += one; } if (++i < count) goto more; }",
    "a loop behind another call": "static void add(int k) { do { int one = 1; sent += one; } while (--k > 0); } void send(int count) { add(count); }",
    "a macro that is left early": "static void add(int k) { do { if (k == 0) break; int one = 1; sent += one; } while (0); } void send(int count) { add(count); }",
}
RUN_ONCE = "#define CHECK(c) do { if (!(c)) { assert(0); } } while (0)\n#define ADD(k) do { int one = k; CHECK(one > 0); sent += one; } while (0)\n"


def _stub_gate(tmp_path: Path, stub: str) -> StageResult:
    texts = {TALLY_SOURCE: STUB.replace("CALL", "send(1)"), "include/tally.h": STUB_HEADER, INDUCTIVE_HARNESS: STUB_HARNESS.format(stub=stub)}
    return _checked(tmp_path, below_contract(5), texts)


@pytest.mark.parametrize("name", STUBS)
def test_a_loop_of_the_harness_that_a_contracted_loop_runs_gives_no_verdict(tmp_path, needs_cbmc, name):
    result = _stub_gate(tmp_path, STUBS[name])
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.LOOP_WITHOUT_CONTRACT]
    assert f"{INDUCTIVE_HARNESS}:5 (CBMC loop " in result.summary and RUN_BY_A_CONTRACTED_LOOP in result.summary
    [problem] = result.details[APPROVED_FILE_PROBLEMS]
    assert problem in result.summary and problem.endswith(RUN_BY_A_CONTRACTED_LOOP)


def test_a_macro_of_the_harness_that_runs_once_is_no_loop(tmp_path, needs_cbmc):
    result = _stub_gate(tmp_path, f"{RUN_ONCE}void send(int count) {{ if (count != 1) ADD(count); else CHECK(count > 0); }}")
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.parametrize("body", ["sent += count;", "ADD(count);"])
def test_a_function_of_the_harness_without_a_loop_is_compared_with_the_assigns_clause(tmp_path, needs_cbmc, body):
    result = _stub_gate(tmp_path, f"{RUN_ONCE}void send(int count) {{ {body} }}")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.INDUCTIVE_STEP_FAILED]
    assert "Check that sent is assignable" in result.summary


@pytest.mark.parametrize("call", ["strcpy(sent, x)", "strncpy(sent, x, 1)", "strcat(sent, x)", "strncat(sent, x, 1)"])
def test_a_contracted_loop_that_writes_a_text_past_its_assigns_clause_gives_no_verdict(tmp_path, needs_cbmc, call):
    header = STUB_HEADER.replace("void send(int count);", "#include <string.h>\nextern char sent[4];")
    texts = {
        TALLY_SOURCE: STUB.replace("CALL", call.replace("x", '""')), "include/tally.h": header,
        INDUCTIVE_HARNESS: STUB_HARNESS.format(stub="char sent[4];").replace("static int sent;", "").replace("sent = 0", "sent[0] = 0").replace("sent <=", "sent[0] <="),
    }
    result = _checked(tmp_path, below_contract(5), texts)
    assert result.outcome is Outcome.INCONCLUSIVE and Reason.INDUCTIVE_STEP_FAILED in codes(result), result.summary


WRITTEN = {
    "do a[k] = 7; while (++k < 4);": "do if (({ int lean_c_first = 0; }), 0) ; else  a[k] = 7; while (({ int lean_c_first = 0; }), ++k < 4);",
    "for (;;) k++;": "for (; ({ int lean_c_first = 0; }), 1;) k++;",
    "for (k = ({ 1; });f(k); k++) ;": "for (k = ({ 1; }); ({ int lean_c_first = 0; }), (__CPROVER_assert(leanc_claimed_calls == 0, "
    '"leanc_claimed_call:f"), leanc_claimed_calls = 1, f(k)); k++) ;',
    "if (k) do { k--; } while (0); else k++;": "if (k) { /*do*/ { k--; } /*while*/ /*(({ int lean_c_first = 0; }), 0)*/; } else k++;",
    "do { if (0) break; { do { if (0) break; k--; } while (0); } } while (0);": "{ /*do*/ {/* if (0) break; */{ { /*do*/ {/* if (0) break; */k--; } "
    "/*while*/ /*(({ int lean_c_first = 0; }), 0)*/; } } } /*while*/ /*(({ int lean_c_first = 0; }), 0)*/; }",
    "do { if (k) break; } while (0);": "do if (({ int lean_c_first = 0; }), 0) ; else  { if (k) break; } while (({ int lean_c_first = 0; }), 0);",
    "do { k++; } while (0 && k);": "do if (({ int lean_c_first = 0; }), 0) ; else  { k++; } while (({ int lean_c_first = 0; }), 0 && k);",
    "while (\nk) {}": "while (({ int lean_c_first = 0; }), \nk) {}",
}


@pytest.mark.parametrize("loop", WRITTEN)
def test_the_first_write_of_a_loop_goes_to_a_variable_of_the_loop(loop):
    text = f'# 1 "{INDUCTIVE_HARNESS}"\nint main(void) {{ {loop} f(1); }}\n# 1 "include/tally.h"\nstatic void g(void) {{ for (;;) ; }}\n'
    layout = harness_layout(text, ["f"], INDUCTIVE_HARNESS, as_written=False)
    assert layout.problems == ()
    written = instrumented_harness(text, layout, INDUCTIVE_HARNESS)
    assert WRITTEN[loop] in written and "static void g(void) { for (;;) ; }" in written


FIRST, FRONT, BACK = "({ int lean_c_first = 0; }), ", "{ __CPROVER_assume(1); ", " __CPROVER_assume(1); }"
STANDING = {
    "if (k) while (k) k--; else k++;": f"if (k) {FRONT}while ({FIRST}k) k--;{BACK} else k++;",
    "do k--; while (k); k++;": f"{FRONT}do if (({{ int lean_c_first = 0; }}), 0) ; else  k--; while ({FIRST}k);{BACK} k++;",
    "for (;;) while (k) { k--; }": f"{FRONT}for (; {FIRST}1;) {FRONT}while ({FIRST}k) {{ k--; }}{BACK}{BACK}",
    "if (k) do { k--; } while (0); else k++;": f"if (k) {{ /*do*/ {{ k--; }} /*while*/ /*({FIRST}0)*/; }} else k++;",
}


@pytest.mark.parametrize("loop", STANDING)
def test_each_loop_of_the_harness_stands_between_two_instructions(loop):
    text = f'# 1 "{INDUCTIVE_HARNESS}"\nint main(void) {{ {loop} f(1); }}\n'
    layout = harness_layout(text, ["f"], INDUCTIVE_HARNESS, as_written=False)
    assert layout.problems == () and STANDING[loop] in instrumented_harness(text, layout, INDUCTIVE_HARNESS)
