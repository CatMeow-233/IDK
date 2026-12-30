from __future__ import annotations

import subprocess

import pytest
from call_shapes_support import CHOICE, converted, failed_checks, named, one_of
from front_end_words_support import run_in
from native_replay_support import SIMPLE, replay_project

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.findings import WAYS_OUT
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import MISSING_RETURN
from leanc.toolchain.tools import find_clang

ARGUMENTS = range(5)
EMPTY_MAIN = "int main(void) { return 0; }\n"
TYPES = """typedef void nothing; typedef nothing no_value; typedef int number; typedef int (*step)(int); struct pair { int one, two; };
static int noted;
static void note(int x) { noted = x; }
static int next(int x) { return x + 1; }
"""
SHAPES = {
    "sign": "int F(int x) { if (x > 2) return 1; if (x < 2) return -1; }",
    "switch_over_some": "int F(int x) { switch (x) { case 0: return 5; case 1: return 6; default: break; case 3: return 7; } }",
    "switch_over_all": "int F(int x) { switch (x) { case 0: return 5; case 1: return 6; case 2: case 3: case 4: return 7; } }",
    "both_arms": "int F(int x) { if (x & 1) { return x; } else { return -x; } }",
    "one_arm_falls_through": "int F(int x) { if (x & 1) { return x; } else { note(x); } }",
    "a_loop_that_finds": "int F(int x) { for (int i = 0; i < 9; i++) if (i == x) return i; }",
    "a_loop_that_may_not_find": "int F(int x) { for (int i = 0; i < 3; i++) if (i == x) return i; }",
    "no_return": "int F(int x) { note(x); }",
    "an_empty_body": "int F(int x) { }",
    "a_label_at_the_end": "int F(int x) { if (x == 2) goto end; return x; end:; note(x); }",
    "a_jump_out_of_a_block": "int F(int x) { int r = x; { int kept = x, *at = &kept; if (*at == 1) goto end; r = *at; } return r; end: note(r); }",
    "a_static_function": "static int F_of(int x) { if (x == 3) return 4; } int F(int x) { return x == 4 ? 0 : F_of(x) == 9; }",
    "a_struct": "static struct pair F_of(int x) { struct pair p = {x, 1}; if (x != 1) return p; } int F(int x) { return F_of(x).two; }",
    "a_pointer": "static int *F_of(int *p) { if (*p) return p; } int F(int x) { return F_of(&x) == &x; }",
    "a_pointer_to_a_function": "static void (*F_of(int x))(int) { if (x != 4) return note; } int F(int x) { F_of(x); return 0; }",
    "a_named_pointer_to_a_function": "static step F_of(int x) { if (x != 3) return next; } int F(int x) { F_of(x); return 0; }",
    "a_named_type": "static number F_of(int x) { if (x != 3) return x; } int F(int x) { return F_of(x); }",
    "nothing": "static void F_of(int x) { if (x) return; note(x); } static nothing F_named(int x) { note(x); } static no_value F_twice(int x) { note(x); } "
    "int F(int x) { F_of(x); F_named(x); F_twice(x); return 0; }",
    "a_recursion": "unsigned F(int x) { if (x == 0) return 0; if (x != 3) return F(x - 1) + 1; }",
}
WITHOUT_A_VALUE = {
    "in_a_branch": "int F(int x) { if (x == 2) NOTHING else x++; return x; LAST }",
    "before_the_other_arm": "int F(int x) { if (x > 1) if (x == 3) NOTHING else return 1; return x; LAST }",
    "at_the_end": "int F(int x) { if (x < 3) return x; NOTHING LAST }",
    "in_a_loop": "int F(int x) { for (int i = 0; i < 3; i++) if (i == x) NOTHING return x; LAST }",
    "in_a_switch": "int F(int x) { switch (x) { case 1: NOTHING case 2: return 5; default: break; } return x; LAST }",
    "behind_a_label": "int F(int x) { if (x == 1) goto out; return x; out: NOTHING LAST }",
    "in_a_statement_expression": "int F(int x) { int y = ({ if (x == 2) NOTHING x; }); return y; LAST }",
    "beside_a_pointer_to_a_block": "int F(int x) { { int kept = x, *at = &kept; if (*at == 1) NOTHING } return x; LAST }",
    "with_a_named_type": "static number F_of(int x) { if (x == 4) NOTHING return x; LAST } int F(int x) { return F_of(x); }",
}
IN_MAIN = "int main(void) { int x = nondet_int(); if (x == 3) return; return 0; }\n"
HARNESS_HELPER = """static int kind(int value)
{
    if (value < 5) return 1;
    if (value LIMIT 5) return 2;
}
int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value > 0 && value < 9);
    int twofold = twice(value);
    (void)kind(value);
    LEANC_REACH("called");
    assert(twofold == value + value);
    return 0;
}
"""
UNFINISHED = '#include "p.h"\nint twice(int value)\n{\n    if (value < LIMIT) return value * 2;\n}\n'


def _ends_without_a_return(directory, code: str) -> set[int]:
    main = 'int main(int count, char **arguments) { (void)f_shape(arguments[1][0] - 48); return 0; }\n'
    (directory / "native.cpp").write_text(TYPES + named({"shape": code}) + main, encoding="utf-8")
    argv = [str(find_clang()), "-w", "-x", "c++", "-fsanitize=return", "-fno-sanitize-recover=all", "-o", "native", "native.cpp"]
    built = run_in(directory, argv)
    assert built.returncode == 0, built.stderr
    runs = {x: subprocess.run([str(directory / "native"), str(x)], capture_output=True, text=True, check=False) for x in ARGUMENTS}
    assert all(run.returncode == 0 or "without returning a value" in run.stderr for run in runs.values())
    return {x for x, run in runs.items() if run.returncode != 0}


def _written_with(nothing: str, last: str) -> dict[str, str]:
    return {name: code.replace("NOTHING", nothing).replace("LAST", last) for name, code in WITHOUT_A_VALUE.items()}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("pointers", [PointerChecks.NONE, PointerChecks.COPIED_POINTERS])
def test_the_end_without_a_return_is_reported_exactly_where_the_compiled_program_comes_to_it(tmp_path, pointers):
    shapes = {**SHAPES, **_written_with("return;", "")}
    checked = converted(tmp_path, TYPES + named(shapes) + EMPTY_MAIN, pointers)
    found: dict[str, set[int]] = {name: set() for name in shapes}
    for x in ARGUMENTS:
        calls = one_of(f"(void)f_{name}({x});" for name in shapes)
        for function, failure in failed_checks(tmp_path, checked.replace(EMPTY_MAIN, calls)):
            assert failure == MISSING_RETURN
            found[max((name for name in shapes if function.startswith(f"f_{name}")), key=len)].add(x)
    expected = {}
    for name, code in {**SHAPES, **_written_with("goto last;", "last:;")}.items():
        (tmp_path / name).mkdir()
        expected[name] = _ends_without_a_return(tmp_path / name, code)
    assert found == expected and sum(map(bool, expected.values())) == 15 + len(WITHOUT_A_VALUE)


@pytest.mark.usefixtures("needs_clang")
def test_a_function_whose_last_statement_returns_or_that_returns_nothing_gets_no_check(tmp_path):
    endings = ("return x;", "if (x == 1) goto end; x++; end: return x;", "if (x) return 1; else { note(x); return 2; }", "{ x++; { return x; } }")
    functions = "".join(f"int f_{at}(int x) {{ {ending} }}\n" for at, ending in enumerate(endings))
    assert MISSING_RETURN not in converted(tmp_path / "none", f"{TYPES}{functions}{EMPTY_MAIN}")
    others = ("if (x) return 1;", "if (x) return 1; else note(x);", "for (;;) return x;", "end: note(x); if (x < 0) goto end;")
    functions = "".join(f"int f_{at}(int x) {{ {ending} }}\n" for at, ending in enumerate(others))
    assert converted(tmp_path / "all", f"{TYPES}{functions}{EMPTY_MAIN}").count(MISSING_RETURN) == len(others)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_return_without_a_value_in_main_is_reported_and_one_in_a_function_without_a_result_is_not(tmp_path):
    assert failed_checks(tmp_path, converted(tmp_path, f"{CHOICE}{IN_MAIN}")) == {("main", MISSING_RETURN)}
    nothing = converted(tmp_path / "nothing", f"{TYPES}static nothing f(int x) {{ if (x) return; note(x); }}\n{EMPTY_MAIN}")
    assert MISSING_RETURN not in nothing


@pytest.mark.usefixtures("needs_toolchain")
def test_the_bounded_gate_does_not_pass_a_function_that_may_end_without_a_return(tmp_path):
    harness = HARNESS_HELPER.replace("LIMIT", ">=").replace("assert(twofold == value + value);", "assert(value > 4 || twofold == value + value);")
    reached = run_cbmc(replay_project(tmp_path / "reached", harness, source=UNFINISHED.replace("LIMIT", "5")))
    assert reached.outcome is Outcome.INCONCLUSIVE and reached.failures == [], reached.summary
    [found] = [item for item in reached.diagnostics if item.rule_id == "missing-return"]
    assert found.location == Location(file="src/p.c", line=5, function="twice") and found.message.endswith(f"{MISSING_RETURN}; {WAYS_OUT[MISSING_RETURN]}")
    assert found.message in reached.summary and reached.details[APPROVED_FILE_PROBLEMS] == [] and reached.details["cbmc_limits"] == []
    assert run_cbmc(replay_project(tmp_path / "left-out", harness, source=UNFINISHED.replace("LIMIT", "9"))).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("value, outcome", [(7, Outcome.INCONCLUSIVE), (77, Outcome.PASS)])
def test_the_bounded_gate_does_not_pass_a_return_without_the_value(tmp_path, value, outcome):
    source = f'#include "p.h"\nint twice(int value)\n{{\n    if (value == {value})\n        return;\n    return value * 2;\n}}\n'
    harness = SIMPLE.replace("assert(doubled == value + value)", "assert(value == 7 || doubled == value + value)")
    result = run_cbmc(replay_project(tmp_path, harness, source=source, flags=("-Wno-return-type",)))
    assert result.outcome is outcome and (MISSING_RETURN in result.summary) == (outcome is not Outcome.PASS), result.summary


@pytest.mark.usefixtures("needs_toolchain")
def test_a_helper_of_the_harness_that_may_end_without_a_return_is_no_reason_to_give_up_the_repair(tmp_path):
    result = run_cbmc(replay_project(tmp_path, HARNESS_HELPER.replace("LIMIT", ">")))
    [found] = [item for item in result.diagnostics if item.rule_id == "missing-return"]
    assert result.outcome is Outcome.INCONCLUSIVE and found.location.file == "harness/h.c" and result.details[APPROVED_FILE_PROBLEMS] == []
