from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from call_shapes_support import failed_checks
from check_agreement_support import whole_program
from enum_operand_support import DirectRuns, enum_context
from front_end_words_support import run_in
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from native_replay_support import SIMPLE, replay_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.library_models import known_object_model
from leanc.backends.cbmc.operand_conversions import NAME_IN_USE, ReadUnit, operands_converted
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.rules.failing_ends import CALLED_THROUGH_A_POINTER
from leanc.rules.inserted_checks import CHECKED_VALUE, REPORTED_FAILURE
from leanc.toolchain.tools import find_clang

HARNESS = "harness/h.c"
INPUTS, CHOSEN = range(5), "987654321"
HEAD = f"""# 1 "{HARNESS}"
void abort(void) __attribute__((noreturn)); void exit(int) __attribute__((noreturn)); void _Exit(int) __attribute__((noreturn));
int nondet_int(void);
enum result {{ RIGHT, WRONG }};
struct seen {{ int failures; unsigned bad : 3; float share; int list[4]; }};
static _Noreturn void stop(int status) {{ exit(status); }}
static int check(int holds) {{ return holds ? 0 : -1; }}
static inline void require(int holds) {{ if (!holds) abort(); }}
"""
SHAPES = {
    "a return in a branch": "if (x == 3) return 1; return 0;",
    "the end without a return": "if (x == 3) return 1;",
    "a truth value": "return x == 2;",
    "a choice": "return x < 4 ? 0 : 2;",
    "an enumerator": "return x == 1 ? WRONG : RIGHT;",
    "a function that returns a status": "return check(x != 4);",
    "a count of failures": "int failures = 0; failures += x == 1; failures += x > 2; return failures;",
    "a sum without a failure for one input": "return x - 2;",
    "a return in a loop": "for (int i = 0; i < 3; i++) if (x == i + 2) return i + 1; return 0;",
    "a return in a statement expression": "int y = ({ if (x == 2) return 7; x; }); return y == 4;",
    "abort": "if (x == 1) abort(); return 0;",
    "abort after a comma": "(void)(x != 4 || (abort(), 0)); return 0;",
    "abort in a helper": "require(x != 2); return 0;",
    "exit with a constant": "if (x == 0) exit(1); return 0;",
    "exit with a value": "exit(x > 2);",
    "exit for an input that is left out": "if (x > 2) exit(0); return x == 2;",
    "exit in a helper": "if (x == 4) stop(3); if (x == 3) stop(0); return 0;",
    "exit without the handlers": "if (x == 3) _Exit(2); return 0;",
    "a success that is written as a sum": "return x * 0 + 0;",
    "a bit-field": "struct seen s = {0}; s.bad = (unsigned)x; return s.bad == 3;",
    "a bit-field itself": "struct seen s = {0}; s.bad = (unsigned)x + 5; return s.bad;",
    "a member behind a pointer": "struct seen s = {x == 2}, *p = &s; return p->failures;",
    "an element": "struct seen s = {.list = {0, 1, 0, 2}}; return x < 4 ? s.list[x] : 0;",
    "a quotient": "float share = (float)x; return (int)(share / 3.0f);",
    "a comparison of pointers": "int v[5], *p = v + x; return p == &v[2];",
    "an assignment": "int status; return status = x == 1;",
    "a step": "int status = x - 1; return status++;",
    "a sequence": "int status = 0; return status = 3, x == 4;",
    "a wide value": "long status = x; return status == 3 ? 1L << 32 | 1 : 0;",
}
OWN_FUNCTION = "static int stopped; static void exit(int status) { stopped = status; }\nint main(void) { exit(5); return stopped != 5; }\n"
WITH_A_RESULT = SIMPLE.replace("    assert(doubled == value + value);\n    return 0;", "    return doubled != value + value;")
WRONG_SOURCE = '#include "p.h"\nint twice(int value)\n{\n    return value == 7 ? 13 : value * 2;\n}\n'
SWITCHED_OFF = SIMPLE.replace("int main", "#undef assert\n#define assert(holds) ((void)0)\nint main").replace("return 0", "return doubled != value * 2")


def _read(directory: Path, text: str) -> ReadUnit:
    ctx = enum_context(directory)
    return operands_converted(ctx, cbmc_limits(ctx), HARNESS, text, ctx.build_dir / "checks", DirectRuns(ctx, []), ())


def _main(body: str, start: str) -> str:
    return f"{HEAD}int main(void) {{ {start} {body} }}\n"


def _fails_natively(directory: Path, body: str) -> set[int]:
    start = 'int atoi(const char *); char *getenv(const char *); int x = atoi(getenv("X"));'
    (directory / "native.c").write_text(_main(body, start), encoding="utf-8")
    built = run_in(directory, [str(find_clang()), "-w", "-std=gnu17", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    program = [str(directory / "native")]
    return {x for x in INPUTS if subprocess.run(program, env={"X": str(x)}, capture_output=True, check=False).returncode != 0}


def _fails_in_cbmc(directory: Path, body: str, pointers: PointerChecks = PointerChecks.NONE) -> set[int]:
    text = _main(body, f"int x = nondet_int(); __CPROVER_assume(x == {CHOSEN});")
    checked = whole_program(_read(directory / "project", text).with_pointer_checks(pointers))
    added = known_object_model(pointers, frozenset()) if pointers.are_made else ""
    found = {x: failed_checks(directory, checked.replace(CHOSEN, str(x)) + added) for x in INPUTS}
    assert set().union(*({text for _, text in failures} for failures in found.values())) <= {REPORTED_FAILURE}, found
    return {x for x, failures in found.items() if failures}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("body", SHAPES.values(), ids=SHAPES)
def test_the_inputs_whose_compiled_run_ends_with_a_failure_are_those_that_cbmc_reports(tmp_path, body):
    fails = _fails_natively(tmp_path, body)
    assert _fails_in_cbmc(tmp_path, body) == fails and (fails or body == SHAPES["a success that is written as a sum"])


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_checks_stand_together_with_those_of_the_pointers(tmp_path):
    for name in ("a member behind a pointer", "a comparison of pointers", "exit with a value"):
        (tmp_path / name).mkdir()
        assert _fails_in_cbmc(tmp_path / name, SHAPES[name], PointerChecks.COPIED_POINTERS) == _fails_natively(tmp_path / name, SHAPES[name])


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", [OWN_FUNCTION, "int main(void) { return (0); }\n", "void exit(int);\nint main(void) { exit(0); }\n"], ids=["own function", "success", "exit(0)"])
def test_a_success_and_a_function_of_the_harness_itself_get_no_check(tmp_path, text):
    text = f'# 1 "{HARNESS}"\n{text}'
    assert _read(tmp_path, text).text.count(REPORTED_FAILURE) == (text.count("stopped != 5"))


@pytest.mark.usefixtures("needs_clang")
def test_the_place_of_each_check_is_shown_to_clang(tmp_path):
    read = _read(tmp_path, _main("if (x == 1) abort(); if (x == 2) exit(x); return x;", "int x = nondet_int();"))
    places = {(check.begin, check.end) for check in read.inserted.ends}
    assert isinstance(read.text, str) and len(places) == 5
    assert places <= {(shown.begin, shown.end) for shown in read.inserted.for_clang.operands if (shown.opening, shown.closing) == ("(", ")")}


@pytest.mark.usefixtures("needs_clang")
def test_a_name_of_the_harness_that_the_check_would_hide_is_refused(tmp_path):
    problem = _read(tmp_path, f'# 1 "{HARNESS}"\nint main(void) {{ int {CHECKED_VALUE} = 1; return {CHECKED_VALUE}; }}\n').text
    assert problem.outcome is not Outcome.PASS and NAME_IN_USE.format(name=CHECKED_VALUE) in problem.summary


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("use", ["void (*volatile how)(int) = exit;", "static const struct { void (*stop)(int); } how = {_Exit};"])
def test_an_end_that_is_called_through_a_pointer_is_refused(tmp_path, use):
    declared = "void exit(int); void _Exit(int);"
    problem = _read(tmp_path, f'# 1 "{HARNESS}"\n{declared}\n{use}\nint main(void) {{ return 0; }}\n').text
    name = "exit" if "= exit" in use else "_Exit"
    assert problem.outcome is Outcome.INCONCLUSIVE and CALLED_THROUGH_A_POINTER.format(name=name) in problem.summary
    assert [found.location for found in problem.diagnostics] == [Location(file=HARNESS, line=2)]


@pytest.mark.usefixtures("needs_toolchain")
def test_the_bounded_gate_reports_the_status_of_the_harness(tmp_path):
    wrong = run_cbmc(replay_project(tmp_path / "wrong", WITH_A_RESULT, source=WRONG_SOURCE))
    [failure] = wrong.failures
    assert wrong.outcome is Outcome.FAIL and failure.description == REPORTED_FAILURE, wrong.summary
    assert "exit(0) or return 0" in failure.explanation and "The compiled program fails with these inputs too" in failure.explanation
    assert [(item.name, item.value) for item in failure.inputs if item.name == "value"] == [("value", "7")]
    right = run_cbmc(replay_project(tmp_path / "right", WITH_A_RESULT))
    assert right.outcome is Outcome.PASS and right.details["native_replay"]["inputs"] > 0, right.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("declared, end", [("char where[8];", "abort();"), ("int seen, more;", "exit(3);"), ("char where[8], more;", "abort();")])
def test_a_harness_that_ends_directly_behind_a_declaration_is_replayed(tmp_path, declared, end):
    harness = SIMPLE.replace("int main", "#include <stdlib.h>\nint main").replace("    assert(doubled == value + value);", f"    if (doubled != value + value) {{{declared}{end}}}")
    wrong = run_cbmc(replay_project(tmp_path / "wrong", harness, source=WRONG_SOURCE))
    [failure] = wrong.failures
    assert wrong.outcome is Outcome.FAIL and "The compiled program fails with these inputs too" in failure.explanation, failure.explanation
    right = run_cbmc(replay_project(tmp_path / "right", harness))
    assert right.outcome is Outcome.PASS and right.details["native_replay"]["inputs"] > 0, right.summary


@pytest.mark.usefixtures("needs_toolchain")
def test_the_inserted_checks_do_not_stand_for_assertions_that_the_harness_lost(tmp_path):
    result = run_cbmc(replay_project(tmp_path, SWITCHED_OFF))
    assert result.outcome is Outcome.ERROR and result.details["harness_assertions"] == {"in_source": 1, "cbmc_properties": 0}, result.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("status, outcome", [("n < 1", Outcome.PASS), ("n > 5", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_checks_the_status_of_its_harness_too(tmp_path, status, outcome):
    _, result = scanned_inductively(tmp_path, "\n" + SCANNED, RETURN_ONLY.replace("    return 0;", f"    return {status};"))
    assert result.outcome is outcome and (REPORTED_FAILURE in result.summary) == (outcome is not Outcome.PASS), result.summary
