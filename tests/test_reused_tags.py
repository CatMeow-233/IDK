from __future__ import annotations

import pytest
from array_length_support import START, is_misread_at
from enum_operand_support import converted, enum_context
from front_end_words_support import cbmc_agrees, cbmc_disagrees

from leanc.backends.cbmc import operand_conversions
from leanc.rules.reused_tags import DECLARED_AGAIN, DEFINED_IN_PASSING

OUTER = "struct s { unsigned v; };"
USED = "struct s { int v; }; struct s o = {-3}; struct t w = {&o}; return w.p->v < 0;"
PROBE = "{outside}\nstatic long probe(void) {{ {body} }}\n"
AGAIN = f"struct s; struct t {{ struct s *p; }}; {USED}"
DECLARED = {
    "in a function": (OUTER, AGAIN),
    "in a block": ("", f"{OUTER} {{ {AGAIN} }}"),
    "in a statement expression": (OUTER, f"return ({{ struct s; struct t {{ struct s *p; }}; {USED.replace('return ', '')} }});"),
    "under a type name": (OUTER, "struct s; typedef struct s S; struct s { int v; }; S o = {-3}; return o.v < 0;"),
    "a union": ("union s { unsigned v; };", AGAIN.replace("struct s", "union s")),
    "a tag of a member": ("struct r { struct s { unsigned v; } in; };", AGAIN),
    "a tag of an expression": ("static int size = sizeof(struct __attribute__((packed)) s { unsigned v; });", AGAIN),
}
LOOK = "static int look({parameters}) {{ struct s q = {{-3}}; return q.v < 0; }}"
CALLED = "return look(0);"
DEFINED = {
    "a structure": (f"{OUTER} {LOOK.format(parameters='struct s { int v; } *p')}", CALLED),
    "a packed structure": (f"{OUTER} {LOOK.format(parameters='struct __attribute__((packed)) s <% int v; %> *p')}", CALLED),
    "an attribute with a shift": (f"{OUTER} {LOOK.format(parameters='struct __attribute__((aligned(1 << 2))) s { int v; } *p')}", CALLED),
    "an attribute with a brace": (f"{OUTER} {LOOK.format(parameters='struct __attribute__((annotate("in {v}"))) s { int v; } *p')}", CALLED),
    "an attribute with a type": (f"{OUTER} {LOOK.format(parameters='struct __attribute__((aligned(sizeof(struct { int a; })))) s { int v; } *p')}", CALLED),
    "a structure of a size": (f"{OUTER} {LOOK.format(parameters='int p[sizeof(struct s { int v; })]')}", CALLED),
    "a union": ("union s { unsigned v; }; static int look(union s { int v; } *p) { union s q = {-3}; return q.v < 0; }", CALLED),
}
INNER = "((struct s { int v; } *)&n)->v < 0"
LATER = "struct s last = {-1}; return r * 10 + (last.v < 0);"
IN_AN_EXPRESSION = {
    "a size above a new type": f"r = sizeof(struct __attribute__((aligned(1 << 2))) s {{ unsigned v; }}); {{ {AGAIN} }}",
    "a condition": f"if ({INNER}) {{ r = 1; }} {LATER}",
    "a body without braces": f"if (r) r = {INNER}; {LATER}",
    "an else without braces": f"if (!r) {{ r = 3; }} else r = {INNER}; {LATER}",
    "the else of a body without braces": f"if (r == 4) r = {INNER}; else r = ((struct s *)(void *)&n)->v < 0; return r;",
    "a loop": f"while ({INNER}) {{ n = 1; }} {LATER}",
    "the body of a loop": f"while (n < 0) n = 1 + ({INNER}); {LATER}",
    "the end of a loop": f"do {{ r = 1; n++; }} while ({INNER}); {LATER}",
    "a switch": f"switch ({INNER}) {{ case 1: r = 1; }} {LATER}",
    "a case without a block": f"switch (r) case 5: r = {INNER}; {LATER}",
    "a condition in a condition": f"if (r) while ({INNER}) {{ n = 1; }} {LATER}",
    "a statement expression": f"return ({{ if ({INNER}) {{ r = 2; }} struct s last = {{-1}}; r * 10 + (last.v < 0); }});",
    "an attribute in front of the name": f"if ({INNER}) {{ r = 1; }} struct __attribute__((unused)) s *last = (void *)&n; return r * 10 + (last->v < 0);",
    "a directive in front of the name": f"if ({INNER}) {{ r = 1; }} struct\n#pragma GCC diagnostic push\ns last = {{-1}}; return r * 10 + (last.v < 0);",
    "an attribute in front of the type": f"if ({INNER}) {{ r = 1; }} __attribute__((unused)) {LATER}",
    "a type that names itself": f"if ({INNER.replace('int v;', 'int v; struct s *next;')}) {{ r = 1; }} {LATER}",
    "a brace in an attribute": f"if ({INNER.replace('int v;', 'int v __attribute__((annotate("??{")));')}) {{ r = 1; }} {LATER}",
    "a declaration behind it": f"if ({INNER}) {{ r = 1; }} struct s *last = (void *)&n; return r * 10 + (last->v < 0);",
}
LINES = "struct a; struct b { struct a *p; }; struct a { int v; }; struct a o = {-3}; struct b w = {&o};"
READ_ALIKE = {
    "a definition at once": (OUTER, "struct s { int v; }; struct s; struct t { struct s *p; }; struct s o = {-3}; struct t w = {&o}; return w.p->v < 0;"),
    "no type of that name outside": ("struct s *known;", f"{LINES} return w.p->v < 0;"),
    "blocks side by side": ("", f"{{ {LINES} if (w.p->v > 0) return 7; }} {{ {LINES} return w.p->v < 0; }}"),
    "a type of a function above": (f"static int above(void) {{ {LINES} return w.p->v; }}", f"{LINES} return w.p->v + above();"),
    "a type that an expression defines further down": (
        "static int above(void) { return sizeof(struct s { unsigned v; }); }", "struct s *p = (void *)0; int n = sizeof(struct s { int v; }); return (p != 0) + n + above();",
    ),
    "declared again outside": (f"{OUTER} struct s; struct s;", "struct t { struct s *p; }; struct s o = {3}; struct t w = {&o}; return w.p->v;"),
    "a parameter alone": (f"{OUTER} static int look(struct s {{ int v; }} *p) {{ return p->v < 0; }}", "int o = -3; return look((void *)&o);"),
    "a parameter with the name of its type": (f"{OUTER} static int look(struct s {{ int v; }} *s) {{ return s->v < 0; }}", "int o = -3; return look((void *)&o);"),
    "a later parameter": (f"{OUTER} static int look(struct s {{ int v; }} *p, struct s *q) {{ return q->v < 0; }}", "int o = -3; return look(0, (void *)&o);"),
    "a declaration without a body": (f"int other(struct s {{ int v; }} *); {OUTER}", "struct s o = {-3}; return o.v < 0;"),
    "a condition alone": (OUTER, f"int n = -3; struct s first = {{1}}; if ({INNER}) {{ return first.v; }} struct sign {{ int v; }} last = {{2}}; return last.v;"),
    "a type that only its own list names again": (OUTER, "long n[2] = {-3}; return ((struct s { int v; struct s *next; } *)(void *)n)->v < 0;"),
    "a variable with the name of the type": (OUTER, f"int n = -3, s = 0; if ({INNER}) s = 1; return s;"),
    "a variable with the name of the type behind an attribute": (OUTER, f"int n = -3, r = {INNER}; int __attribute__((unused)) s = 2; return r + s;"),
    "an enumeration in a block": (OUTER, "enum e { A = 3 }; enum e *last = 0; return A + (last == 0);"),
    "a statement expression in a condition": (OUTER, f"long r = 5; if (({{ struct s {{ int v; }} n = {{-3}}; n.v < 0; }})) {{ r = 1; }} {LATER}"),
    "words in a text": (OUTER, f"long r = 5; if (*\"s {{\" == 's') r = 1; {LATER}"),
    "a type of the parameters of another function": (f"static int above(struct s {{ unsigned v; }} *p) {{ return p == 0; }}", f"{AGAIN[:-1]} && above(0);"),
    "the type of a result": ("static struct s { int v; } made(void) { struct s q = {-3}; return q; }", "return made().v;"),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", [*DECLARED, *(f"parameter: {name}" for name in DEFINED)])
def test_a_tag_that_cbmc_takes_from_outside_ends_the_gate(tmp_path, name):
    outside, body = DECLARED.get(name) or DEFINED[name.removeprefix("parameter: ")]
    text = PROBE.format(outside=outside, body=body)
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    declared_again = name in DECLARED
    why = DECLARED_AGAIN.format(tag="s") if declared_again else DEFINED_IN_PASSING.format(tag="s", function="look")
    assert is_misread_at(problem, 4 if declared_again else 3, why), problem
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", IN_AN_EXPRESSION)
def test_a_type_of_an_expression_that_is_named_again_ends_the_gate(tmp_path, name):
    text = PROBE.format(outside=OUTER, body=f"int n = -3; long r = 5; {IN_AN_EXPRESSION[name]}")
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert is_misread_at(problem, 4, DEFINED_IN_PASSING.format(tag="s", function="probe")), problem
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_type_that_an_inserted_check_would_hide_ends_the_gate(tmp_path, monkeypatch):
    text = PROBE.format(outside=OUTER, body=f"int n = -3; switch ({INNER}) default: return ((struct s *)(void *)&n)->v < 0;")
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert is_misread_at(problem, 4, DEFINED_IN_PASSING.format(tag="s", function="probe")), problem
    monkeypatch.setattr(operand_conversions, "refuse_reused_tags", lambda root, text: None)
    checked, _ = converted(enum_context(tmp_path), text)
    assert "({ int lean_c_value = (((struct s {" in checked and cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", READ_ALIKE)
def test_a_tag_that_cbmc_finds_as_clang_does_is_accepted(tmp_path, name):
    outside, body = READ_ALIKE[name]
    text = PROBE.format(outside=outside, body=body)
    result, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert result == f"{START}{text}"
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("defined, named", [("ö", "\\u00f6"), ("\\u00f6", "ö"), ("\\u00f6", "\\U000000f6")])
def test_two_spellings_of_a_tag_are_one_tag(tmp_path, defined, named):
    looks = LOOK.format(parameters=f"struct {defined} {{ int v; }} *p").replace("struct s", f"struct {named}")
    of_a_parameter = PROBE.format(outside=f"struct ö {{ unsigned v; }}; {looks}", body=CALLED)
    declared_again = PROBE.format(outside=f"static int size = sizeof(struct {defined} {{ unsigned v; }});", body=AGAIN.replace("struct s", f"struct {named}"))
    for line, text, why in (
        (3, of_a_parameter, DEFINED_IN_PASSING.format(tag=defined, function="look")),
        (4, declared_again, DECLARED_AGAIN.format(tag="ö")),
    ):
        problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
        assert is_misread_at(problem, line, why), problem
        assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("tag", ["größe", "gr\\u00f6\\u00dfe", "do$"])
def test_cbmc_stops_at_a_tag_that_only_the_parameters_define(tmp_path, tag):
    text = PROBE.format(outside=LOOK.format(parameters="struct s { int v; } *p").replace("struct s", f"struct {tag}"), body=CALLED)
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert is_misread_at(problem, 3, DEFINED_IN_PASSING.format(tag=tag, function="look")), problem
    assert not cbmc_agrees(tmp_path, text) and not cbmc_disagrees(tmp_path, text)
