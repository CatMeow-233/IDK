from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in

from leanc.rules.unprototyped_calls import MAYBE_A_FUNCTION, OF_ANOTHER_TYPE
from leanc.toolchain.tools import find_cbmc, find_clang

pytestmark = pytest.mark.usefixtures("needs_clang")

HEAD = f'# 1 "{SOURCE}"\n'
DECLARATIONS = "typedef unsigned char byte; typedef int (*step)(int); typedef int plain(int); struct steps { step first; int (*second)(byte); };\n"
DECLARATIONS += "static int narrow(byte n) { return n; } static int wide(int n) { return n; }"
DECLARATIONS += " typedef void ends(int) __attribute__((noreturn)); typedef int takes(struct { int a; } *); typedef plain other; typedef step pair[2]; typedef struct { step run; } holder;\n"
STEP, PLAIN = "step", "plain *"
REFUSED = {
    "step s = (step)narrow;": ("(step)narrow", STEP), "static const step all[2] = {wide, (step)narrow};": ("(step)narrow", STEP),
    "void (*s)(void) = (void (*)(void))wide;": ("(void (*)(void))wide", "void (*)(void)"),
    "int f(void *p) { return ((plain *)p)(1); }": ("(plain *)p", PLAIN), "step s = (step)(void *)narrow;": ("(step)(void *)narrow", STEP),
    "step s = (step)(int (*)())narrow;": ("(step)(int (*)())narrow", STEP), "int f(struct steps s) { s.first = (step)s.second; return s.first(1); }": ("(step)s.second", STEP),
    "ends *f(void *p) { return (ends *)p; }": ("(ends *)p", "ends *"), "takes *f(void *p) { return (takes *)p; }": ("(takes *)p", "takes *"), "other *f(void *p) { return (other *)p; }": ("(other *)p", "other *"),
    "struct steps (*s)(void) = (struct steps (*)(void))wide;": ("(struct steps (*)(void))wide", "struct steps (*)(void)"),
    "int (*(*f(void *p))(void))(int) { return p; }": ("p", "int (*(*)(void))(int)"),
}
MAYBE_REFUSED = {
    "step s = (__typeof__(wide) *)narrow;": ("(__typeof__(wide) *)narrow", "typeof (wide) *"),
    "int f(void *p) { __typeof__(int (int)) *s = p; return s != 0; }": ("p", "typeof(int (int)) *"),
}
ACCEPTED = [
    "step s = wide;", "int (*s)(unsigned char) = narrow;", "step s = (int (*)(int))wide;", "step s = 0, t = (step)0, u = (step)(void *)0;", "struct steps s = {wide, narrow};",
    "void *p = (void *)wide;", "int (*s)() = wide;", "int f(plain *s, int n) { return (n ? s : wide)(n) + (*s)(1); }", "int *f(void *p) { return (int *)p; }",
    "int f(int (*rows)[3], void *p) { return rows[0][1] + ((int (*)[3])p)[0][0]; }", "int f(void *p) { const step *chosen = p; return (*chosen)(1); }",
    "int f(void *p) { step *all = p; return all[0](1); }", "int f(void *p) { int (**all)(int) = p; return all[0](1); }", "int f(void *p) { pair *all = p; return (*all)[1](1); }",
    "int f(void *p) { step (*all)[2] = p; return (*all)[1](1); }", "int f(void *p) { holder *h = p; struct steps *s = p; return h->run(1) + s->first(1); }",
    "int f(int *p) { return *(const __typeof__(*p) *)p; }",
]
CALLED = DECLARATIONS + "int main(void) { step s = (step)narrow; return s(1) - 1; }\n"


@pytest.mark.parametrize("text", REFUSED)
def test_a_pointer_to_a_function_of_another_type_is_refused(tmp_path, text):
    code, made = REFUSED[text]
    problem, _ = converted(enum_context(tmp_path), f"{HEAD}{DECLARATIONS}{text}\n")
    assert is_refused_at(problem, 3, OF_ANOTHER_TYPE.format(code=code, type=made)), problem


@pytest.mark.parametrize("text", MAYBE_REFUSED)
def test_a_pointer_whose_type_is_written_with_typeof_may_point_to_a_function(tmp_path, text):
    code, made = MAYBE_REFUSED[text]
    problem, _ = converted(enum_context(tmp_path), f"{HEAD}{DECLARATIONS}{text}\n")
    assert is_refused_at(problem, 3, MAYBE_A_FUNCTION.format(code=code, type=made)), problem


@pytest.mark.parametrize("text", ACCEPTED)
def test_a_pointer_to_a_function_of_its_own_type_is_accepted(tmp_path, text):
    assert converted(enum_context(tmp_path), f"{HEAD}{DECLARATIONS}{text}\n")[0] == f"{HEAD}{DECLARATIONS}{text}\n"


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_accepts_a_call_that_clang_reports(tmp_path):
    (tmp_path / "unit.c").write_text(CALLED, encoding="utf-8")
    assert "VERIFICATION SUCCESSFUL" in run_in(tmp_path, [str(find_cbmc()), "unit.c", "--pointer-check", "--bounds-check"]).stdout
    built = run_in(tmp_path, [str(find_clang()), "-fsanitize=function", "-o", "unit", "unit.c"])
    assert built.returncode == 0, built.stderr
    assert "through pointer to incorrect function type" in run_in(tmp_path, [str(tmp_path / "unit")]).stderr
