from __future__ import annotations

import time
from pathlib import Path

import pytest

from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp import corrections, precondition_witness
from leanc.backends.wp.assumptions import precondition_statement
from leanc.backends.wp.verdict import first_stop
from leanc.foundation.status import Outcome
from leanc.specs.loader import load_spec
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

from wp_support import PASS_CONSOLE, PASSING, fake_framac

HEADER = "#ifndef F_H\n#define F_H\n#include <stddef.h>\n{logic}\n{contract}\n{prototype};\n#endif\n"
DRIVER = """\
{prelude}
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "f.h"

int main(int argc, char **argv)
{{
    if (argc != 2) return 2;
    {cases}
    return 2;
}}
"""
CASE = 'if (strcmp(argv[1], "{name}") == 0) {{ {body} }}'
INDEX_OF_MAX = "size_t f(const int *a, size_t n)"
INDEX_OF_MAX_BODY = "{ size_t i = 0; for (size_t k = 1; k < n; k++) if (a[k] > a[i]) i = k; return i; }"
CALL_ON_THREE = "int a[3] = {1, 9, 3}; return f(a, 3) != 1;"
MANY_CALLS = "int a[3] = {1, 9, 3}; for (int i = 0; i < 30000; i++) if (f(a, 3) != 1) return 1; return 0;"
SORTED = "/*@ predicate sorted(int *a, integer n) = \\forall integer i, j; 0 <= i <= j < n ==> a[i] <= a[j]; */"
FACTORIAL = "/*@ logic integer fact(integer n) = n <= 0 ? 1 : n * fact(n - 1); */"
SUM_AXIOMS = """\
/*@ axiomatic Sum {
      logic integer sum{L}(int *a, integer n) reads a[0 .. n-1];
      axiom empty{L}: \\forall int *a, integer n; n <= 0 ==> sum(a, n) == 0;
    } */"""
SUM_OVER_A_THOUSAND = "requires n < 9;\n requires sum(a, n) > 1000;\n assigns \\nothing;"
BY_FIRST_ELEMENT = "behavior low: assumes a[0] < 0; ensures \\result < n;\n behavior high: assumes a[0] >= 0; ensures \\result < n;\n"
APPLY = "int f(int divide, int a, int b, int *out)"
APPLY_CONTRACT = """\
/*@ requires \\valid(out);
    assigns *out;
    behavior add: assumes !divide; requires -1000 <= a <= 1000 && -1000 <= b <= 1000; ensures *out == a + b;
    behavior quotient: assumes divide; requires b != 0; requires !(a == -2147483647 - 1 && b == -1); ensures *out == a / b; */"""
APPLY_BODY = "{ *out = divide ? a / b : a + b; return 0; }"
QUANTIFIED_CONTRADICTION = """\
/*@ requires n > 2 && \\valid_read(a + (0 .. n - 1));
    requires a[0] == 0 && (\\forall integer i, j; 0 <= i < j < n ==> a[i] < a[j]);
    requires \\forall integer i, j; 0 <= i < n && 0 <= j < n ==>
             \\exists integer k; 0 <= k < n && a[k] == a[i] + a[j] + 1;
    assigns \\nothing; */"""
SORTED_TO_A_SIZE_T = "/*@ requires \\forall integer i, j; 0 <= i < j < n ==> a[i] <= a[j];\n assigns \\nothing; */"
NAMES = "abcdeghij"
NINE_DISTINCT_VALUES_BELOW_EIGHT = "/*@ requires {small};\n requires {distinct};\n assigns \\nothing;\n ensures \\result == a; */".format(
    small=" && ".join(f"0 <= {name} <= 7" for name in NAMES),
    distinct=" && ".join(f"{one} != {other}" for i, one in enumerate(NAMES) for other in NAMES[i + 1 :]),
)
WITNESSED = {
    "ranges": ("", "/*@ requires n > 0;\n requires \\valid_read(a + (0 .. n-1)) && \\initialized(a + (0 .. n-1));\n"
               " assigns \\nothing;\n ensures \\result < n; */", INDEX_OF_MAX, INDEX_OF_MAX_BODY, {"one": CALL_ON_THREE}, 2),
    "predicate": (SORTED, "/*@ requires sorted(a, n);\n assigns \\nothing;\n ensures \\result <= n; */", INDEX_OF_MAX,
                  INDEX_OF_MAX_BODY, {"one": "int a[3] = {1, 3, 9}; return f(a, 3) != 2;"}, 1),
    "logic": (FACTORIAL, "/*@ requires fact(n) <= 4294967295;\n assigns \\nothing;\n ensures \\result == fact(n); */",
              "unsigned f(unsigned n)", "{ unsigned r = 1; for (unsigned i = 2; i <= n; i++) r *= i; return r; }",
              {"one": "return f(5) != 120;"}, 1),
    "complete-behaviors": ("", f"/*@ requires 0 < n < 9;\n assigns \\nothing;\n {BY_FIRST_ELEMENT} complete behaviors; */", INDEX_OF_MAX,
                           INDEX_OF_MAX_BODY, {"many": MANY_CALLS}, 1),
    "wrapped-counters": ("#include <stdint.h>", "/*@ requires (uint32_t)(head - tail) <= 16;\n assigns \\nothing;\n ensures \\result == (uint32_t)(head - tail); */",
                         "uint32_t f(uint32_t head, uint32_t tail)", "{ return head - tail; }", {"one": "return f(3, 4294967295u) != 4;"}, 1),
    "constant-pointers": ("", "/*@ requires \\valid_read(names);\n assigns \\nothing;\n ensures names[0] == \\old(names[0]); */",
                          "int f(const char *const *names)", "{ return names[0] == 0; }", {"one": 'const char *t[1] = {"a"}; return f(t);'}, 1),
    "behaviors": ("", APPLY_CONTRACT, APPLY, APPLY_BODY,
                  {"add": "int r; return f(0, 1, 2, &r);", "divide": "int r; return f(1, 6, 3, &r);"}, 4),
}
NOT_WITNESSED = {
    "quantified-contradiction": ("", QUANTIFIED_CONTRADICTION, "int f(const int *a, int n)", "{ return a[n - 1]; }",
                      "int a[3] = {0, 1, 2}; return f(a, 3) != 2;", "test case one: a precondition is false (include/f.h:7 "),
    "e-acsl-defect": ("", SORTED_TO_A_SIZE_T, INDEX_OF_MAX, INDEX_OF_MAX_BODY, "int a[3] = {1, 3, 9}; return f(a, 3) != 2;",
                      "test case one: it ended with signal 11"),
    "unsupported": (SUM_AXIOMS, "/*@ requires n < 9;\n requires sum(a, n) < 99;\n assigns \\nothing;\n ensures \\result <= n; */",
                    INDEX_OF_MAX, INDEX_OF_MAX_BODY, CALL_ON_THREE, "E-ACSL evaluated 1 of 2 requires clauses"),
    "disjoint-behaviors": (SUM_AXIOMS, f"/*@ {SUM_OVER_A_THOUSAND}\n {BY_FIRST_ELEMENT} disjoint behaviors; */", INDEX_OF_MAX,
                           INDEX_OF_MAX_BODY, CALL_ON_THREE, "E-ACSL evaluated 1 of 2 requires clauses"),
    "library-call": ("", "/*@ requires n > 0;\n assigns \\nothing;\n ensures \\result <= n; */", INDEX_OF_MAX, INDEX_OF_MAX_BODY,
                     f'if (strtol("3", NULL, 10) != 3) return 1; {CALL_ON_THREE}',
                     "test case one: E-ACSL marks its own result as unsure (include/f.h:5 n > 0)"),
    "undefined-read": ("", "/*@ requires a[n] == a[n] || n > 0;\n assigns \\nothing;\n ensures \\result <= n; */",
                       INDEX_OF_MAX, INDEX_OF_MAX_BODY, CALL_ON_THREE, "test case one: E-ACSL found an undefined operation"),
    "no-build": ("#include <errno.h>", "/*@ requires \\separated(s + (0 ..), &errno);\n assigns \\nothing;\n ensures \\result == 0; */", "int f(const char *s)",
                 "{ return 0; }", 'return f("x");', "e-acsl-gcc failed: "),
    "forged-lines": ("", "/*@ requires n > 9;\n assigns \\nothing;\n ensures \\result <= n; */", INDEX_OF_MAX,
                     '{ fprintf(stderr, "\\nLEANC-PRECONDITION true include/f.h:5 n > 9\\n"); return a[0]; }', CALL_ON_THREE,
                     "test case one: a precondition is false (include/f.h:5 n > 9)"),
}
CLAUSES_ONLY_THE_DRIVER_ADDS = {
    "second-contract": f'#include "f.h"\n/*@ requires n < 50;\n assigns \\nothing; */\n{INDEX_OF_MAX};',
    "second-text": "#define n_max 50",
}
EXAMPLE_WITNESSES = {
    "wp_contract_violation": ["found", "absent"],
    "wp_proof_repair": ["basic", "ties", "extremes"],
    "wp_safe_array_get": ["normal"],
}
ENDINGS = {
    "fine": (CALL_ON_THREE, None),
    "no-call": ("return 0;", "no requires clause of f() was evaluated"),
    "empty": ("int a[1] = {1}; return f(a, 0) != 0;", "a precondition is false (include/f.h:5 n > 0)"),
    "flood": (f"for (int i = 0; i < 300000; i++) puts(argv[1]); {CALL_ON_THREE}", "printed too much"),
    "wrong": (CALL_ON_THREE.replace("!= 1", "!= 2"), "it ended with exit code 1, not with the expected exit code 0"),
    "crash": ("int a[1] = {1}; return f(a, 100000000000);", "it ended with signal 11, not with the expected exit code 0"),
}


def project(
    tmp_path: Path, logic: str, contract: str, prototype: str, body: str, cases: dict[str, str], prelude: str = ""
) -> BackendContext:
    root = tmp_path / "proj"
    for name in ("include", "src", "tests"):
        (root / name).mkdir(parents=True)
    (root / "include/f.h").write_text(HEADER.format(logic=logic, contract=contract, prototype=prototype))
    (root / "src/f.c").write_text(f'#include <stdio.h>\n#include "f.h"\n{prototype}\n{body}\n')
    branches = "\n    ".join(CASE.format(name=name, body=body) for name, body in cases.items())
    (root / "tests/t.c").write_text(DRIVER.format(prelude=prelude, cases=branches))
    spec = Spec.model_validate(
        {
            "spec_id": "witness",
            "version": 1,
            "title": "precondition witness",
            "requirement": "test",
            "target": {"function": "f", "signature": f"{prototype}", "returns": {"type": "int"}},
            "sources": {"editable": ["src/f.c"], "headers": ["include/f.h"], "include_dirs": ["include"]},
            "tests": {"driver": "tests/t.c", "cases": [{"name": name, "args": [name]} for name in cases]},
            "wp": {"provers": ["alt-ergo"], "timeout_s": 120},
            "gates": ["compile", "wp"],
        }
    )
    return make_context(spec, root, root / ".leanc" / "runs" / "r1")


def prepared_gate(ctx: BackendContext) -> wp_gate._WpRun:
    gate = wp_gate._WpRun(ctx)
    assert first_stop(gate._locate_framac, gate._read_inputs, gate._prepare_run) is None
    return gate


def witness(ctx: BackendContext, seen_by_frama_c: dict[str, str] | None = None) -> dict:
    return precondition_witness.witness_precondition(prepared_gate(ctx), seen_by_frama_c or {})


@pytest.mark.parametrize("name", sorted(WITNESSED))
def test_a_call_that_satisfies_every_requires_clause_is_a_witness(tmp_path, needs_framac, needs_bwrap, name):
    logic, contract, prototype, body, cases, requires = WITNESSED[name]
    found = witness(project(tmp_path, logic, contract, prototype, body, cases))
    assert found["problem"] is None and found["requires_clauses"] == requires, found
    assert [(case["case"], case["problem"], case["disagreement"]) for case in found["cases"]] == [(case, None, None) for case in cases]
    statement = precondition_statement("f", found)
    assert statement.startswith(f"precondition witnessed (evidence, not proof): the approved test cases {'; '.join(cases)} call f()")


@pytest.mark.parametrize("name,cases", sorted(EXAMPLE_WITNESSES.items()))
def test_the_shipped_wp_examples_have_a_witness(tmp_path, needs_framac, needs_bwrap, example_copy, name, cases):
    root = example_copy(name)
    found = witness(make_context(load_spec(root / "spec.yaml"), root, tmp_path / "run"))
    assert found["problem"] is None and found["requires_clauses"] > 1, found
    assert [case["case"] for case in found["cases"] if case["problem"] is None] == cases


@pytest.mark.parametrize("name", sorted(NOT_WITNESSED))
def test_what_is_no_witness_names_the_reason(tmp_path, needs_framac, needs_bwrap, name):
    logic, contract, prototype, body, call, reason = NOT_WITNESSED[name]
    found = witness(project(tmp_path, logic, contract, prototype, body, {"one": call}))
    assert found["problem"] is not None and reason in found["problem"], found
    statement = precondition_statement("f", found)
    assert statement.startswith("precondition NOT witnessed") and reason in statement
    assert "does not show that the contract is contradictory and does not block the pass" in statement


def test_only_a_case_that_ends_as_expected_is_a_witness(tmp_path, needs_framac, needs_bwrap):
    contract = "/*@ requires n > 0;\n assigns \\nothing;\n ensures \\result <= n; */"
    calls = {name: call for name, (call, _) in ENDINGS.items()}
    found = witness(project(tmp_path, "", contract, INDEX_OF_MAX, INDEX_OF_MAX_BODY, calls))
    assert {case["case"]: case["problem"] for case in found["cases"]} == {name: why for name, (_, why) in ENDINGS.items()}
    assert found["problem"] is None and "the approved test cases fine call f()" in precondition_statement("f", found)


def test_a_behavior_no_test_case_uses_leaves_its_clauses_unwitnessed(tmp_path, needs_framac, needs_bwrap):
    logic, contract, prototype, body, cases, _ = WITNESSED["behaviors"]
    found = witness(project(tmp_path, logic, contract, prototype, body, {"add": cases["add"]}))
    assert found["problem"] == "E-ACSL evaluated 2 of 4 requires clauses in the test cases"


def test_requires_clauses_written_by_a_macro_are_counted_in_the_text_frama_c_read(tmp_path, needs_framac, needs_bwrap):
    logic = "#define SMALL(x) requires 0 < x; requires x < 9;"
    contract = "/*@ {clauses} assigns \\nothing;\n ensures \\result <= n; */"
    prototype, cases = INDEX_OF_MAX, {"one": CALL_ON_THREE}
    expanded = f"{contract.format(clauses='requires 0 < n; requires n < 9;')}\n{prototype};\n"
    ctx = project(tmp_path, logic, contract.format(clauses="SMALL(n)"), prototype, INDEX_OF_MAX_BODY, cases)
    found = witness(ctx, {"src/f.c": expanded})
    assert found["requires_clauses"] == 2 and found["problem"] is None, found


@pytest.mark.parametrize("name", sorted(CLAUSES_ONLY_THE_DRIVER_ADDS))
def test_a_clause_the_driver_adds_does_not_stand_for_one_e_acsl_left_out(tmp_path, needs_framac, needs_bwrap, name):
    logic = f"#ifndef n_max\n#define n_max 90\n#endif\n{SUM_AXIOMS}\nint other(void);"
    contract = "/*@ requires n < n_max;\n requires sum(a, n) > 1000;\n assigns \\nothing; */"
    prelude, cases = CLAUSES_ONLY_THE_DRIVER_ADDS[name], {"one": CALL_ON_THREE}
    found = witness(project(tmp_path, logic, contract, INDEX_OF_MAX, INDEX_OF_MAX_BODY, cases, prelude))
    assert found["problem"] == "E-ACSL evaluated 2 of 3 requires clauses in the test cases", found


def test_without_a_sandbox_nothing_is_built_or_run(tmp_path, needs_framac):
    logic, contract, prototype, body, cases, _ = WITNESSED["ranges"]
    ctx = project(tmp_path, logic, contract, prototype, body, cases)
    options = VerifyOptions(sandbox_preference="none")
    gate = prepared_gate(make_context(ctx.spec, ctx.project_root, tmp_path / "unsandboxed", options))
    tools = [invocation.tool for invocation in gate.invocations]
    found = precondition_witness.witness_precondition(gate, {})
    assert "refusing to execute untrusted programs" in found["problem"] and found["cases"] == []
    assert [invocation.tool for invocation in gate.invocations] == tools


def test_a_case_that_uses_up_the_time_leaves_none_for_the_next(tmp_path, needs_framac, needs_bwrap, monkeypatch):
    build = precondition_witness._WitnessProgram.build

    def build_and_leave_one_second(program):
        problem = build(program)
        program.deadline = time.monotonic() + 1
        return problem

    monkeypatch.setattr(precondition_witness._WitnessProgram, "build", build_and_leave_one_second)
    logic, contract, prototype, body, _, _ = WITNESSED["ranges"]
    cases = {"endless": "for (;;) ;", "late": CALL_ON_THREE}
    found = witness(project(tmp_path, logic, contract, prototype, body, cases))
    assert [case["problem"] for case in found["cases"]] == ["timed out", precondition_witness.EXPIRED]


def test_the_check_has_its_own_time_limit(tmp_path, needs_framac, needs_bwrap, monkeypatch):
    monkeypatch.setattr(precondition_witness, "WITNESS_BUDGET_S", 0.05)
    logic, contract, prototype, body, cases, _ = WITNESSED["ranges"]
    assert witness(project(tmp_path, logic, contract, prototype, body, cases))["problem"] == precondition_witness.EXPIRED


def test_a_contract_without_requires_runs_nothing(tmp_path, needs_framac):
    ctx = project(tmp_path, "", "/*@ assigns \\nothing;\n ensures \\result <= n; */", INDEX_OF_MAX, INDEX_OF_MAX_BODY, {"one": "return 0;"})
    found = witness(ctx)
    assert found == {"requires_clauses": 0, "problem": None, "cases": []}
    assert "has no requires clause, so every call satisfies it" in precondition_statement("f", found)


def test_a_contradiction_no_prover_finds_passes_and_the_scope_says_not_witnessed(tmp_path, needs_framac, needs_bwrap):
    prototype = f"int f({', '.join(f'int {name}' for name in NAMES)})"
    cases = {"repeated": "return f(0, 1, 2, 3, 4, 5, 6, 7, 7);", "large": "return f(0, 1, 2, 3, 4, 5, 6, 7, 8);"}
    res = wp_gate.run_wp(project(tmp_path, "", NINE_DISTINCT_VALUES_BELOW_EIGHT, prototype, "{ return a; }", cases))
    assert res.outcome is Outcome.PASS, res.summary
    (statement,) = [line for line in res.details["assumptions"] if line.startswith("precondition")]
    assert statement.startswith("precondition NOT witnessed")
    assert all(f"test case {name}: a precondition is false" in statement for name in cases)


def test_a_pass_without_test_cases_keeps_its_verdict_and_says_not_witnessed(fake_framac):
    res = wp_gate.run_wp(fake_framac(PASSING, PASS_CONSOLE))
    assert res.outcome is Outcome.PASS, res.summary
    (statement,) = [line for line in res.details["assumptions"] if line.startswith("precondition")]
    assert "NOT witnessed" in statement and "the spec has no test cases" in statement


REFUTED_BY_A_CASE = {
    "false-ensures": ("requires n > 0;\n assigns \\nothing;\n ensures \\result > 0;", "return n >> 1;", "makes the proved clause at include/f.h:7 false"),
    "crash": ("requires n > 0;\n assigns \\nothing;\n ensures \\result >= 0;", "return 100 / (n >> 1);", "division by zero` at src/f.c:4"),
    "illegal-call": ("requires n > 1;\n assigns \\nothing;\n ensures \\result > 0;", "return n >> 1;", None),
    "left-out-requires": ("requires n > 0;\n requires \\subset(n, \\union(1, 2));\n assigns \\nothing;\n ensures \\result > 0;", "return n >> 1;", None),
    "misread-ensures": ("requires n > 0;\n assigns \\nothing;\n ensures (\\exists integer i; 0 <= i < n && n > 9 && i >= 0) ==> \\result == 1;", "return 0;", None),
}


@pytest.mark.parametrize("name", sorted(REFUTED_BY_A_CASE))
def test_a_legal_case_that_refutes_the_proof_is_kept(tmp_path, needs_framac, needs_bwrap, name):
    contract, body, expected = REFUTED_BY_A_CASE[name]
    ctx = project(tmp_path, "", f"/*@ {contract} */", "int f(int n)", f"{{ {body} }}", {"one": "return f(1) == 77;"})
    (case,) = witness(ctx)["cases"]
    assert (case["disagreement"] is None) if expected is None else expected in case["disagreement"]["what"], case


def test_a_case_with_an_illegal_call_too_refutes_no_proof(tmp_path, needs_framac, needs_bwrap):
    contract = "/*@ requires n > 1;\n assigns \\nothing;\n ensures \\result > 0; */"
    (case,) = witness(project(tmp_path, "", contract, "int f(int n)", "{ return n >> 1; }", {"one": "return f(4) + f(1) == 77;"}))["cases"]
    assert "a precondition is false" in case["problem"] and case["clauses"] and case["disagreement"] is None


def test_a_crash_outside_the_target_refutes_no_proof(tmp_path, needs_framac, needs_bwrap):
    contract, body = "/*@ requires n > 0;\n assigns \\nothing;\n ensures \\result == n; */", "{ return n; }\nint share(int n) { return 100 / n; }"
    ctx = project(tmp_path, "/*@ requires n != 0;\n assigns \\nothing; */ int share(int n);", contract, "int f(int n)", body, {"one": "return f(1) + share(0);"})
    (case,) = witness(ctx)["cases"]
    assert "ended with signal" in case["problem"] and case["clauses"] and case["disagreement"] is None


def test_a_case_that_refutes_the_proof_stops_the_pass(tmp_path, monkeypatch, needs_framac, needs_bwrap):
    monkeypatch.setattr(corrections, "leanc_wp_dir", lambda: tmp_path)
    (tmp_path / corrections.CORRECTIONS_SOURCE).write_text("", encoding="utf-8")
    contract = "/*@ requires n > 0;\n assigns \\nothing;\n ensures \\result > 0; */"
    ctx = project(tmp_path, "struct hidden;", contract.replace("n > 0", "h != \\null && n > 0"), "int f(struct hidden *h, int n)",
                  "{ (void)h; return n >> 1; }", {"one": "return f((struct hidden *)argv, 1) == 77;"})
    res = wp_gate.run_wp(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and "disagree: the test case one, which satisfies every requires clause of f()" in res.summary
    assert res.details["contract_replay"]["calls"] == 0
