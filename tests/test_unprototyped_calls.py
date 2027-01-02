from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import cbmc_agrees, cbmc_disagrees
from record_layout_support import SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.unprototyped_calls import CONVERTED_BY_CBMC, NARROWED_BY_THE_FUNCTION

HEAD = f'# 1 "{SOURCE}"\n'
OLD = "static int above(x)\n    double x;\n{\n    return x / 2 > 1;\n}\n"
OLD_MATCHING = "static int above(x)\n    int x;\n{\n    return x > 2;\n}\n"
NEW = "static int above(double x)\n{\n    return x / 2 > 1;\n}\n"
WIDE = "static int above();\nstatic int first(int level)\n{\n    return above(level);\n}\nstatic int above(x) long x; { return x < 0; }\n"
WIDE_PROBE = "static long probe(void)\n{\n    return first(-1);\n}\n"
PROBE = "static long probe(void)\n{{\n    int level = 9;\n    return {call};\n}}\n"
THROUGH_AN_EXPRESSION = ["((int (*)())above)(level)", "(*above)(level)", "(&above)(level)", "(level ? above : above)(level)", "(0, above)(level)"]
BY_NAME = ["above(level)", "(above)(level)", "above(2.5f)"]
BEFORE = "static int above();\nstatic int probe(void)\n{\n    int level = 9;\n    return above(level);\n}\n"
REFUSED = {
    "before a wider definition": (BEFORE + OLD, "above(level)", 5),
    "before a wider prototype": (BEFORE + NEW, "above(level)", 5),
    "defined elsewhere": (BEFORE.replace("static int above", "extern int above"), "above(level)", 5),
    "more arguments": ("int above();\nint f(void) { return above(1, 2); }\nint above(int x) { return x; }\n", "above(1, 2)", 2),
    "a pointer": ("int f(int (*test)(), int a)\n{\n    return test(a);\n}\n", "test(a)", 3),
    "a member": ("struct ops { int (*test)(); };\nint f(struct ops *o) { return o->test(2.0f); }\n", "o->test(2.0f)", 2),
    "a named function type": ("typedef int check();\nint f(check *test) { return test(1) + (*test)(); }\n", "test(1)", 2),
    "a type named by typeof": (f"{OLD_MATCHING}int f(void) {{ __typeof__(above) *p = above; return p(1); }}\n", "p(1)", 6),
    "a result named by typeof": ("static __typeof__(int) above(x) long x; { return x == -1; }\nint f(void) { return (*above)(-1); }\n", "(*above)(-1)", 2),
    "a result named by typeof, no list": ("__typeof__(int) above();\nint f(void) { return above(1); }\n", "above(1)", 2),
    "a result without a name": ("static struct { int v; } above(x) long x; { __typeof__(above(x)) r = {x == -1}; return r; }\nint f(void) { return (*above)(-1).v; }\n", "(*above)(-1)", 2),
    "a prototyped function cast to a type without a list": ("static int narrow(signed char x) { return x; }\nint f(int a) { return ((int (*)())narrow)(a); }\n", "((int (*)())narrow)(a)", 2),
    "a returned pointer": ("int (*get(void))();\nint f(void) { return get()(1); }\n", "get()(1)", 2),
    "a function with a pointer result": ("int (*get())(int);\nint f(void) { return get(1)(2); }\n", "get(1)", 2),
}
ACCEPTED = {
    "a built-in function of several types": OLD + "int f(double d, int a) { return __builtin_isnan(d) + __builtin_constant_p(a) + above(d); }\n",
    "a function of CBMC": OLD + "void f(int a) { __CPROVER_assume(a <= 4); __CPROVER_assert(above(a), \"above\"); }\n",
    "before a matching definition": BEFORE + OLD_MATCHING,
    "before a matching prototype": BEFORE + "static int above(int x)\n{\n    return x > 2;\n}\n",
    "no arguments": "int above();\nint (*test)();\nint f(void) { return above() + test() + (*test)(); }\n",
    "a parameter without a list": "int f(int (*test)(int (*)()), int (*other)()) { return test(other); }\n",
    "a named function type with a list": "typedef int check(int);\nint f(check *test) { return test(1) + (*test)(2); }\n",
    "a pointer result": "const char *(*pick)(int); struct s { int a; } (*make)(void (*)(int), ...);\nint f(void) { return *pick(1) + make(0, \"one\").a; }\n",
    "a result without a list": "int (*get(int a))();\nint f(void) { return get(1)(); }\n",
}
NARROWED = {
    "a truth value": ("static int seen(x)\n    _Bool x;\n{\n    return x;\n}\n", "seen(300)", "_Bool"),
    "a float": ("static long seen(level, x)\n    int level;\n    float x;\n{\n    return x;\n}\n", "seen(level, 0x1000001000000001l)", "float"),
}
KEPT = "static int seen(b, x, c)\n    _Bool b;\n    float x;\n    unsigned char c;\n{\n    return b + (x > 0.25) * 2 + c;\n}\n"
KEPT_CALL = "seen((_Bool)level, 0.25, 300) + seen((_Bool)(level > 3), 0.5f, level)"
W_ABOVE = "static size_t w_above(x)\n    double x;\n{\n    return x / 2 > 1 ? 0 : 9;\n}\n"


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("call", THROUGH_AN_EXPRESSION)
def test_a_call_through_an_expression_is_refused_at_its_line(tmp_path, call):
    problem, _ = converted(enum_context(tmp_path), HEAD + OLD + PROBE.format(call=call))
    assert is_refused_at(problem, 9, CONVERTED_BY_CBMC.format(code=call)), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("case", REFUSED)
def test_a_call_without_known_parameters_is_refused_at_its_line(tmp_path, case):
    text, call, line = REFUSED[case]
    problem, _ = converted(enum_context(tmp_path), HEAD + text)
    assert is_refused_at(problem, line, CONVERTED_BY_CBMC.format(code=call)), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("case", ACCEPTED)
def test_known_parameters_and_calls_without_arguments_are_accepted(tmp_path, case):
    assert converted(enum_context(tmp_path), HEAD + ACCEPTED[case])[0] == HEAD + ACCEPTED[case]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_converts_the_argument_and_the_build_does_not(tmp_path):
    assert cbmc_disagrees(tmp_path, OLD + PROBE.format(call="(*above)(level)"))
    assert cbmc_disagrees(tmp_path, WIDE + WIDE_PROBE)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("call", BY_NAME)
def test_a_call_by_name_after_the_definition_is_converted_by_both(tmp_path, call):
    text = OLD + PROBE.format(call=call)
    assert converted(enum_context(tmp_path), HEAD + text)[0] == HEAD + text
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("case", NARROWED)
def test_a_parameter_that_the_function_narrows_is_refused(tmp_path, case):
    definition, call, kind = NARROWED[case]
    text = definition + PROBE.format(call=call)
    assert cbmc_disagrees(tmp_path, text)
    problem, _ = converted(enum_context(tmp_path), HEAD + text)
    assert isinstance(problem, ToolProblem) and NARROWED_BY_THE_FUNCTION.format(code=call, type=kind) in problem.summary, problem


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_an_argument_that_keeps_its_value_is_accepted(tmp_path):
    text = KEPT + PROBE.format(call=KEPT_CALL)
    assert converted(enum_context(tmp_path), HEAD + text)[0] == HEAD + text
    assert cbmc_agrees(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_such_a_call(tmp_path, monkeypatch):
    source = tally_source(W_ABOVE, "(*w_above)((int)count)")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert refused.outcome is Outcome.ERROR and f"{SOURCE_FILE}:" in refused.summary, refused.summary
    assert run_cbmc(layout_project(tmp_path / "by-name", source=tally_source(W_ABOVE, "w_above((int)count)"))).outcome is Outcome.PASS
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS
