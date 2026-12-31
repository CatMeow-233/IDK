from __future__ import annotations

import pytest
from array_length_support import START, is_misread_at
from enum_operand_support import converted, enum_context
from front_end_words_support import cbmc_agrees, cbmc_disagrees

from leanc.rules.reused_tags import DECLARED_AGAIN, DEFINED_BY_A_PARAMETER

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
    "a structure of a size": (f"{OUTER} {LOOK.format(parameters='int p[sizeof(struct s { int v; })]')}", CALLED),
    "a union": ("union s { unsigned v; }; static int look(union s { int v; } *p) { union s q = {-3}; return q.v < 0; }", CALLED),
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
    "a declaration without a body": (f"int other(struct s {{ int v; }} *); {OUTER}", "struct s o = {-3}; return o.v < 0;"),
    "the type of a result": ("static struct s { int v; } made(void) { struct s q = {-3}; return q; }", "return made().v;"),
}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", [*DECLARED, *(f"parameter: {name}" for name in DEFINED)])
def test_a_tag_that_cbmc_takes_from_outside_ends_the_gate(tmp_path, name):
    outside, body = DECLARED.get(name) or DEFINED[name.removeprefix("parameter: ")]
    text = PROBE.format(outside=outside, body=body)
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    declared_again = name in DECLARED
    why = DECLARED_AGAIN.format(tag="s") if declared_again else DEFINED_BY_A_PARAMETER.format(tag="s", function="look")
    assert is_misread_at(problem, 4 if declared_again else 3, why), problem
    assert cbmc_disagrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", READ_ALIKE)
def test_a_tag_that_cbmc_finds_as_clang_does_is_accepted(tmp_path, name):
    outside, body = READ_ALIKE[name]
    text = PROBE.format(outside=outside, body=body)
    result, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert result == f"{START}{text}"
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_stops_at_a_tag_that_only_the_parameters_define(tmp_path):
    text = PROBE.format(outside=LOOK.format(parameters="struct größe { int v; } *p").replace("struct s", "struct größe"), body=CALLED)
    problem, _ = converted(enum_context(tmp_path), f"{START}{text}")
    assert is_misread_at(problem, 3, DEFINED_BY_A_PARAMETER.format(tag="größe", function="look")), problem
    assert not cbmc_agrees(tmp_path, text) and not cbmc_disagrees(tmp_path, text)
