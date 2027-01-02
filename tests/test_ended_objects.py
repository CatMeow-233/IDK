from __future__ import annotations

import pytest
from call_shapes_support import HEAD, failed_checks
from check_agreement_support import checked_text

from leanc.backends.cbmc.argv import CHECK_FLAGS, RETAIN_TRIVIAL_CHECKS
from leanc.rules.object_lifetimes import COMPOUND_LITERAL
from leanc.specs.model import MANDATORY_CHECKS

DECLARED = (
    "void *malloc(unsigned long); void __CPROVER_assume(_Bool);\n"
    "struct pair { int a, b; }; static int g; static int sum(const int *p, int n) { return p[0] + n; } static int kept(struct pair p) { return p.a; }\n"
)
CHANGE_UNSEEN = {
    "a variable of a block": ("const int *p; { int own[2] = {n, 1}; p = own; g = p[1]; } return p[1];", {"own"}),
    "a variable of a loop": ("const int *p = &g; for (int own = 0; own < 1; own++) p = &own; return *p;", {"own"}),
    "a variable of a branch": ("const int *p = &g; if (n) { struct pair own = {n, 1}; p = &own.b; g = *p; } return *p;", {"own"}),
    "a variable behind a label": ("again: ; { int own = n; g = sum(&own, 1); if (n-- > 0) goto again; } return g;", {"own"}),
    "a variable of a statement expression": ("const int *p = ({ int own = n; &own; }); return *p;", {"own"}),
    "a kept literal": ("const int *p; { p = (int[]){n, 1}; g = p[1]; } return p[1];", {COMPOUND_LITERAL}),
    "an index that CBMC sets": ("void __CPROVER_havoc_object(void *); int t[3] = {0}, i[1] = {1}; g = t[i[0]]; __CPROVER_havoc_object(i); return t[i[0]];", {"__CPROVER_havoc_object"}),
    "indexes that CBMC sets": ("void __CPROVER_array_set(const void *, ...); int t[3] = {0}, i[1] = {1}; g = t[i[0]]; __CPROVER_array_set(i, 7); return t[i[0]];", {"__CPROVER_array_set"}),
}
STAY = {
    "a variable of the function": "int own[2] = {n, 1}; const int *p = own; g = p[1]; { g += p[1]; } return p[1];",
    "a variable that no pointer reaches": "for (int i = 0; i < n; i++) { int own[2] = {i, 1}; g += own[1]; } return g;",
    "a static variable of a block": "const int *p; { static int own; p = &own; g = *p; } return *p;",
    "a literal that is read at once": "{ struct pair p = (struct pair){n, 1}; g = kept((struct pair){p.b, 2}); } return g;",
    "an assumption": "__CPROVER_assume(n < 9); { int own = n; g = own; } return g;",
    "a member of a block of the heap": "struct pair *p = malloc(sizeof *p); { int *b = &p->b; g = sum(b, 0); } return p->b;",
}
MISSED = {name: CHANGE_UNSEEN[name][0] for name in ("a variable of a block", "a kept literal", "an index that CBMC sets", "indexes that CBMC sets")}
CHECKS = (*(CHECK_FLAGS[check] for check in MANDATORY_CHECKS), "--unwind", "4")


def _function(code: str) -> str:
    return f"{HEAD}{DECLARED}int f(int n) {{ {code} }}\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", [*CHANGE_UNSEEN, *STAY])
def test_an_object_that_ends_or_changes_inside_a_function_is_named(tmp_path, name):
    code, named = CHANGE_UNSEEN[name] if name in CHANGE_UNSEEN else (STAY[name], set())
    read = checked_text(tmp_path, _function(code), ())
    assert isinstance(read.text, str), read.text.summary
    assert read.tells.objects_that_change_unseen == named


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", MISSED)
def test_cbmc_drops_the_second_check_of_such_an_object(tmp_path, name):
    main = "int nondet_int(void); int main(void) { int n = nondet_int(); if (n >= 0 && n < 9) f(n); return 0; }\n"
    text = _function(MISSED[name]) + main
    assert failed_checks(tmp_path, text, *CHECKS) == set()
    assert {function for function, _ in failed_checks(tmp_path, text, *CHECKS, RETAIN_TRIVIAL_CHECKS)} == {"f"}


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", STAY)
def test_cbmc_judges_other_code_alike_with_and_without_the_repeated_checks(tmp_path, name):
    main = "int nondet_int(void); int main(void) { int n = nondet_int(); if (n >= 0 && n < 3) f(n); return 0; }\n"
    text = _function(STAY[name]) + main
    assert failed_checks(tmp_path, text, *CHECKS) == failed_checks(tmp_path, text, *CHECKS, RETAIN_TRIVIAL_CHECKS)
