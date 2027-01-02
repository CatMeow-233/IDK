from __future__ import annotations

import pytest
from loop_contract_support import contracts_text, inductive_spec, loop_entry
from loop_site_support import REL, preprocessed

from leanc.backends.inductive.annotation import EditableUnit, match_contracts, vacuity_text, verify_text
from leanc.backends.inductive.harness_loops import with_loops_that_run_once_as_blocks
from leanc.rules.loop_contracts import parse_loop_contracts
from leanc.rules.loop_fronts import BEHIND_A_LOOP, IN_FRONT_OF_A_LOOP, places_of_do_loops, statement_end
from leanc.rules.loop_sites import Insertion, merged
from leanc.rules.preprocessor import Origin
from leanc.rules.unit_view import UnitView

CLAUSES = " __CPROVER_assigns(i) __CPROVER_loop_invariant(((i <= n))) __CPROVER_decreases((n - i)) "
ALL_OF_IT = "*(struct {{ __typeof__({0}) lean_c_all; }} *)&({0})"
PLACE = f"if (&({{0}})) {ALL_OF_IT} = {ALL_OF_IT}; "
STATEMENTS = {
    "while (a) b++; c": "while (a) b++;",
    "while (a) { b++; } c": "while (a) { b++; }",
    "for (a = 0; a < 3; a++) if (a) b++; else { b--; } c": "for (a = 0; a < 3; a++) if (a) b++; else { b--; }",
    "for (;;) for (;;) while (b) ; c": "for (;;) for (;;) while (b) ;",
    "while (a) if (b) while (c) d(); else e(); f": "while (a) if (b) while (c) d(); else e();",
    "do { a--; } while (a > 0); b": "do { a--; } while (a > 0);",
    "do do a--; while (a); while (b); c": "do do a--; while (a); while (b);",
    "while (a) switch (b) { case 1: c(); } d": "while (a) switch (b) { case 1: c(); }",
    "while (a) again: { b(); } d": "while (a) again: { b(); }",
    "for (;;) case 3: b(({ int x; x; })); d": "for (;;) case 3: b(({ int x; x; }));",
    'while (a) b("; {"); c': 'while (a) b("; {");',
    "while (a) b ? c : d; e": "while (a) b ? c : d;",
    "while (a) ({ b; }); c": "while (a) ({ b; });",
}


def contract(line: int, **fields: object) -> dict:
    return loop_entry(**{"file": REL, "line": line, "invariant": ["i <= n"], "assigns": ["i"], "decreases": "n - i", **fields})


def annotated(body: str, *entries: dict, run_by_loops: frozenset[str] = frozenset(), of=verify_text) -> str:
    contracts = parse_loop_contracts(inductive_spec([REL]), contracts_text(*entries))
    assert contracts.accepted, contracts.problems
    unit = EditableUnit(0, REL, preprocessed(body), body)
    match = match_contracts([unit], contracts.loops)
    assert not match.problems, match.problems
    given = {"run_by_loops": run_by_loops} if of is verify_text else {"entries": ()}
    return of(unit, match.matched, **given).split("\n", 1)[1]


@pytest.mark.parametrize("text", STATEMENTS)
def test_a_statement_ends_where_c_says(text):
    code = f"void f(void) {{ {text}; }}"
    begin = code.index("{") + 2
    assert code[begin : statement_end(UnitView(code), begin)] == STATEMENTS[text]


@pytest.mark.parametrize("text", ["while (a", "do a();", "do a(); until (b);", "while a;", "{ a();"])
def test_a_statement_without_an_end_has_none(text):
    assert statement_end(UnitView(text), 0) is None


def test_every_contracted_loop_stands_in_a_block_behind_a_declaration():
    body = "int f(int n, int i)\n{\n if (n > 3)\n  while (i < n) { i++; }\n else i = 0;\n return i; }\n"
    assert annotated(body, contract(4)) == body.replace("while (i < n) {", f"{IN_FRONT_OF_A_LOOP}while (i < n){CLAUSES} {{").replace("i++; }", f"i++; }}{BEHIND_A_LOOP}")
    assert annotated(body, contract(4), of=vacuity_text).count(IN_FRONT_OF_A_LOOP) == 1


def test_a_loop_inside_another_one_compares_its_entries_with_the_clause_around_it():
    body = "int f(int n, int i, int j)\n{\n for (i = 0; i < n; i++) {\n  for (j = 1; j < i; j++) { j++; } }\n return i; }\n"
    text = annotated(body, contract(3, assigns=["i", "j"]), contract(4, assigns=["j"]))
    outer, inner = text.split("\n")[2:4]
    assert outer.startswith(f" {IN_FRONT_OF_A_LOOP}for (i = 0;")
    assert inner.startswith(f"  {{ int lean_c_front; if (lean_c_front) {{ j = 1; {PLACE.format('j')}__CPROVER_assume(0); }} for (j = 1;")
    assert "lean_c_front" not in annotated(body, contract(3, assigns=["i", "j"]), contract(4, assigns=["j"]), of=vacuity_text)


STARTS = {"int j = 1": ["k"], "struct s *j = 0, *k = j": ["k"], "j = k = 1": ["j", "k"], "k = 2, j = 1": ["j", "k"], "": ["j", "k"], "int m = (j = 1)": ["j", "k"], "n * j == 1": ["j", "k"]}


@pytest.mark.parametrize("start", STARTS)
def test_a_variable_that_the_start_of_the_loop_declares_needs_no_place_in_the_clause_around_it(start):
    body = f"int f(int n, int i, int j, int k)\n{{\n while (i < n) {{\n  for ({start}; j < i; j++) {{ k = j; }} }}\n return i; }}\n"
    text = annotated(body, contract(3, assigns=["i", "j", "k"]), contract(4, assigns=["j", "k"]))
    assert f"if (lean_c_front) {{ {start}; {''.join(map(PLACE.format, STARTS[start]))}__CPROVER_assume(0); }} for (" in text


def test_a_loop_of_a_function_that_a_loop_may_run_compares_its_entries_too():
    body = "struct s { int a[3]; };\nint f(struct s *s, char *p, int n)\n{\n int i = 0;\n while (i < n) { i++; }\n return i; }\n"
    listed = contract(5, assigns=["i", "s->a", "__CPROVER_object_upto(p, n + 1)", "__CPROVER_object_whole(s)"])
    assert "lean_c_front" not in annotated(body, listed)
    text = annotated(body, listed, run_by_loops=frozenset({"f"}))
    assert PLACE.format("s->a") in text
    assert "{ char lean_c_any[(n + 1)]; if ((p) && ((n + 1))) __CPROVER_array_replace((char *)(p), lean_c_any); } " in text
    assert "if (s) __CPROVER_havoc_object((void *)(s)); __CPROVER_assume(0); } while (i < n)" in text


IN_A_CONDITION = "int f(int n, int i)\n{\n while (({\n  while (i < n) { i++; } i; }) < n) { n--; }\n return i; }\n"


def test_a_loop_in_the_condition_of_another_one_compares_its_entries():
    text = annotated(IN_A_CONDITION, contract(3, invariant=["n >= 0"], assigns=["n", "i"], decreases="n"), contract(4))
    assert PLACE.format("i") in text


def test_a_loop_of_a_function_whose_name_is_unknown_compares_its_entries():
    body = "int (*f(int n, int i))(int)\n{\n while (i < n) { i++; }\n return 0; }\n"
    assert PLACE.format("i") in annotated(body, contract(3))


def test_the_start_of_a_for_loop_is_copied_without_its_line_breaks_and_markers():
    body = f'int f(int n)\n{{\n while (n) {{\n for (int i = 0,\n# 4 "{REL}"\n  k = ({{ 1; }}); i < n; i++) {{ n = k; }} }}\n return 0; }}\n'
    text = annotated(body, contract(3, invariant=["n >= 0"], assigns=["n"], decreases="n"), contract(4))
    assert "if (lean_c_front) { int i = 0,   k = ({ 1; }); " in text and len(text.split("\n")) == len(body.split("\n"))


@pytest.mark.parametrize("head, written", [("for (;;)", "for (; 1;)"), ("for (i = 0;  ; i++)", "for (i = 0; 1  ; i++)"), ("for (; i < n;)", "for (; i < n;)")])
def test_a_condition_that_is_left_out_is_written(head, written):
    body = f"int f(int n, int i)\n{{\n {head} {{ if (i++ == n) break; }}\n return i; }}\n"
    for of in (verify_text, vacuity_text):
        assert f" {written}{CLAUSES} {{" in annotated(body, contract(3), of=of)


def test_a_member_in_an_assigns_clause_must_have_an_address():
    body = "int f(struct s *s, int n, int i)\n{\n while (i < n) { i++; }\n return i; }\n"
    text = annotated(body, contract(3, assigns=["i", "s->flag", "s->a[i].b", "*s"]))
    assert "{(void)sizeof(&(s->flag)); (void)sizeof(&(s->a[i].b));  i++; }" in text


def test_insertions_at_one_place_stand_in_the_order_of_the_layers():
    body = "int f(int n, int i)\n{ goto a;while (i < n) {while (i < n) { i++; }}while (i < n) { i--; }\na: return i; }\n".replace(";while", ";\nwhile").replace("{while", "{\nwhile").replace("}while", "}\nwhile")
    text = annotated(body, contract(3, assigns=["i"]), contract(4), contract(5))
    assert text.count(IN_FRONT_OF_A_LOOP) == 2 and text.count("{ int lean_c_front; ") == 1 and text.count("{") == text.count("}")
    assert merged([Insertion(3, "a"), Insertion(1, "b")], [Insertion(3, "c")]) == [Insertion(3, "ac"), Insertion(1, "b")]


ONCE = {
    "if (a) do { b(); } while (0); else c();": "if (a) { /*do*/ { b(); } /*while*/ /*(0)*/; } else c();",
    "do { if (0) break; { b(); } } while (0);": "{ /*do*/ {/* if (0) break; */{ b(); } } /*while*/ /*(0)*/; }",
    "do { if (a) break; b(); } while (0);": None,
    "do { while (a) { continue; } } while (0);": None,
    "do { b(); } while (a);": None,
    "do b(); while (0);": None,
}


@pytest.mark.parametrize("text", ONCE)
def test_a_do_loop_that_runs_once_is_a_block(text):
    assert with_loops_that_run_once_as_blocks(f"void f(void) {{ {text} }}") == f"void f(void) {{ {ONCE[text] or text} }}"


def test_nothing_outside_a_function_is_a_loop_that_runs_once():
    text = "#define ONCE do { b(); } while (0)\nstruct s { int a; };\n"
    assert with_loops_that_run_once_as_blocks(text) == text


def test_a_do_loop_is_known_at_both_of_its_words():
    text = '# 1 "a.c"\nvoid f(void)\n{\n    do {\n        while (a) b();\n    }\n    while (c);\n    for (;;) do b(); while (c);\n}\nstruct s { int a; };\n'
    assert places_of_do_loops(UnitView(text)) == {Origin("a.c", line) for line in (3, 6, 7)}
