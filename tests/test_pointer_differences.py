from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.backends.cbmc.library_models import known_object_model
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.backends.counterexample.names import POINTER_DIFFERENCE, without_inserted_names
from leanc.toolchain.tools import find_cbmc, find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

OVERFLOW = "arithmetic overflow on signed -"
REPORTED_AS_WRITTEN = {
    "two objects": ("int s[5], t[5], *p = s + i, *q = t + j;", "p - q"), "the other way round": ("int s[5], t[5], *p = s + i, *q = t + j;", "q - p"),
    "a block that is freed": ("char *t = malloc(5), *p = t + i, *q = t + j; if (!t) return; free(t);", "p - q"),
    "two in one line": ("int s[5], t[5], *p = s + i, *q = t + j;", "((void)(p - q), q - p)"),
}
CHECKS = ("--signed-overflow-check", "--pointer-check", "--bounds-check", "--pointer-overflow-check")
START = f"""# 1 "{SOURCE}"
struct record {{ int a, b, c; }}; struct holder {{ int head; short parts[6]; }};
unsigned nondet_uint(void); void *malloc(unsigned long); void free(void *);
"""
DECLARED = "unsigned i = nondet_uint(), j = nondet_uint(); __CPROVER_assume(i <= 5 && j <= 5);"
DIFFERENCES = {
    "elements": ("int t[5];", "&t[i] - &t[j]"), "variables": ("int t[5], *p = t + i; const int *const q = t + j;", "p - q"),
    "bytes": ("char t[5], *p = t + i; volatile char *q = t + j;", "p - q"), "records": ("struct record t[5], *p = t + i, *q = t + j;", "p - q"),
    "rows": ("int t[5][3], (*p)[3] = t + i, (*q)[3] = &t[j];", "p - q"), "a member": ("struct holder h, *p = &h; __CPROVER_assume(i + j < 11);", "&p->parts[i] - (h.parts + j)"),
    "places without a type": ("char t[5]; void *p = t + i, *q = t + j;", "p - q"), "pointers to pointers": ("int *t[5], **p = t + i, **q = t + j;", "p - q"),
    "a heap block": ("double *t = malloc(5 * sizeof *t), *p = t + i, *q = t + j; if (!t) return;", "p - q"),
    "two in one line": ("char t[5], *p = t + i, *q = t + j;", "(p - q) + (q - t) - (int)j + (q - q)"),
    "one inside another": ("char t[5], *p = t + i, *q = t + j;", "(t + (p - t)) - (t + (q - t))"),
}
USES = {
    "int t[4], *p = t, *q = t + 3; if (p - q < 0) { seen = 1; }": 1, "char t[4], *p = t; seen = p++ - &t[3]; seen += (int)(p - t);": -2,
    "char t[4], *p = t; for (; p - t < 3; p++) seen++; seen += t - p;": 0, "int t[4]; long d = &t[0]\n - &t[2]; seen = d;": -2,
    "int t[4]; int *p = t; seen = (p += 2) - (p += 0) + sizeof(p - t);": 8, "short t[4]; switch (t - &t[2]) { case -2: seen = 5; }": 5,
    "float t[9] = {0, 6}; char c[5], *p = c + 1, *q = c + 4; t[(p - q) + 4] /= 0.25f; seen = t[4 + (p - q)];": 24,
    "int t[4], n = 0; int *at[2] = {t, t + 3}; seen = at[n++] - at[n++]; seen += n;": -1,
}
WRONG = {
    "two objects": ("int s[5], t[5], *p = s + i, *q = t + j;", "p - q", "same object violation"),
    "a signed difference of numbers": ("int a = -2147483647 - (i > 4), b = j;", "a - b", OVERFLOW),
}


def _function(declared: str, statement: str, *, inputs: str = DECLARED) -> str:
    return f"static void compare(void) {{ {inputs} {declared} {statement} }}\nint main(void) {{ compare(); return 0; }}\n"


def _failures(directory: Path, text: str) -> list[str]:
    (directory / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "unit.i", "--unwind", "6", "--unwinding-assertions", *CHECKS])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return re.findall(r"^\[.*\] line \d+ (.*): FAILURE$", done.stdout, re.MULTILINE)


def _native(directory: Path, text: str) -> str:
    head = "#include <stdio.h>\n#include <stdlib.h>\n#define __CPROVER_assert(holds, text) if (!(holds)) puts(text)\n#define __CPROVER_assume(holds) if (!(holds)) return\n"
    text = text.replace("void *malloc(unsigned long); void free(void *);", "static unsigned next; unsigned nondet_uint(void) { return next++ & 1 ? next / 2 % 6 : next / 12; }")
    text = text.replace("{ compare(); return 0; }", "{ for (int n = 0; n < 36; n++) compare(); return 0; }")
    (directory / "native.c").write_text(head + text, encoding="utf-8")
    built = run_in(directory, [str(find_clang()), "-std=gnu17", "-w", "-fsanitize=undefined,address", "-fno-sanitize-recover=all", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr[-800:]
    ran = run_in(directory, ["env", "ASAN_OPTIONS=detect_leaks=0", str(directory / "native")])
    return ran.stdout + ran.stderr


@pytest.mark.parametrize("name", DIFFERENCES)
def test_every_difference_has_the_value_of_the_build_and_no_report(tmp_path, name):
    declared, difference = DIFFERENCES[name]
    text = START + _function(declared, f'long d = {difference}; __CPROVER_assert(d == (long)i - (long)j, "difference");')
    assert _native(tmp_path, text) == ""
    assert _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ()))) == []
    as_written = _failures(tmp_path, text)
    assert "difference" not in as_written and any(failure.startswith(OVERFLOW) for failure in as_written)


@pytest.mark.parametrize("name", ["variables", "a heap block", "a member"])
@pytest.mark.parametrize("checks", [PointerChecks.EVERY_ACCESS, PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS])
def test_the_text_with_pointer_checks_computes_the_same_difference(tmp_path, name, checks):
    declared, difference = DIFFERENCES[name]
    text = START + _function(declared, f'long d = {difference}; __CPROVER_assert(d == (long)i - (long)j, "difference");')
    read = checked_text(tmp_path / "project", text, ()).with_pointer_checks(checks)
    assert _failures(tmp_path, whole_program(read) + known_object_model(checks, read.tells.literals)) == []


@pytest.mark.parametrize("code", USES)
def test_each_operand_is_evaluated_once(tmp_path, code):
    text = START + f'int main(void) {{ int seen = 0; {code} __CPROVER_assert(seen == {USES[code]}, "seen"); return 0; }}\n'
    assert _native(tmp_path, text) == ""
    assert _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ()))) == []


@pytest.mark.parametrize("name", WRONG)
def test_a_wrong_difference_is_still_reported(tmp_path, name):
    declared, difference, failure = WRONG[name]
    text = START + _function(declared, f"long d = {difference}; (void)d;")
    assert any(failure in found for found in _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ()))))


@pytest.mark.parametrize("name", REPORTED_AS_WRITTEN)
def test_an_error_is_reported_as_often_as_in_the_code_as_written(tmp_path, name):
    declared, difference = REPORTED_AS_WRITTEN[name]
    text = START + _function(declared, f"long d = {difference}; (void)d;")
    as_written = _failures(tmp_path, text)
    of_pointers = [f"{found.split(' in ')[0]} in {POINTER_DIFFERENCE}" for found in as_written if OVERFLOW not in found]
    reported = [without_inserted_names(found) for found in _failures(tmp_path, whole_program(checked_text(tmp_path / "project", text, ())))]
    assert of_pointers and [found for found in reported if OVERFLOW not in found] == of_pointers and len(reported) <= len(as_written), reported


def test_a_difference_outside_a_function_and_beside_a_literal_is_left_as_it_is(tmp_path):
    text = START + "static int t[4]; static long d = &t[1] - &t[3]; int f(int *p) { return sizeof(p - t) + (p - (int[]){1, 2}); }\nint main(void) { __CPROVER_assert(d == -2, \"d\"); return 0; }\n"
    read = checked_text(tmp_path / "project", text, ())
    assert "lean_c_minuend" not in read.text and _failures(tmp_path, whole_program(read)) == []
