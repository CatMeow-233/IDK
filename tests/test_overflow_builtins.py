from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import cbmc_agrees, cbmc_disagrees
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem
from leanc.foundation.status import Outcome
from leanc.rules.overflow_builtins import INEXACT, NOT_SHOWN, UNKNOWN_TYPES

OPERATIONS = ("add", "sub", "mul")
BITS_OF_SIGNED = {"signed char": 8, "short": 16, "int": 32, "long": 64, "__int128": 128}
BITS_OF_UNSIGNED = {"unsigned char": 8, "unsigned short": 16, "unsigned int": 32, "unsigned long": 64, "unsigned __int128": 128}
LIMITS = {
    **{name: (-(1 << bits - 1), (1 << bits - 1) - 1) for name, bits in BITS_OF_SIGNED.items()},
    **{name: (0, (1 << bits) - 1) for name, bits in BITS_OF_UNSIGNED.items()},
}
TYPES = """
typedef unsigned char byte; typedef byte *bytes; typedef unsigned long size_t; enum { FOUR = 4 }; enum mode { OFF, ON };
struct frame { unsigned flags : 3; size_t length; };
"""
PARAMETERS = "int v, unsigned u, long l, size_t n, byte b, struct frame *s, byte *p, bytes q, size_t *t, enum mode m, volatile int *vi"
EXACT_CALLS = [
    "__builtin_add_overflow(n, 1, t)", "__builtin_mul_overflow(n, sizeof(int), &s->length)", "__builtin_add_overflow(b, 'a', p)",
    "__builtin_sub_overflow(v, b, vi)", "__builtin_add_overflow((size_t)v, (size_t)-1, t)", "__builtin_add_overflow(s->flags, u, t)",
    "__builtin_mul_overflow((size_t)FOUR, (n), (t))", "__builtin_sub_overflow(l, v, &(long){0})", "__builtin_add_overflow(b, (byte)v, q)",
    "sizeof(__builtin_add_overflow(b, b, p))", "__builtin_add_overflow(__builtin_add_overflow(b, b, p), 1, vi)",
    "__builtin_sadd_overflow(l, 1, &v)", "__builtin_add_overflow(u, 1, (long *)&n)", "__builtin_add_overflow(u, 1, ((&u)))",
]
INEXACT_CALLS = {
    "__builtin_add_overflow(v, 0, p)": ("v", "int", "unsigned char"),
    "__builtin_add_overflow(n, -1, t)": ("-1", "int", "unsigned long"),
    "__builtin_sub_overflow(b, 256, q)": ("256", "int", "unsigned char"),
    "__builtin_mul_overflow(u, v, vi)": ("u", "unsigned int", "int"),
    "__builtin_mul_overflow(FOUR, n, &s->length)": ("FOUR", "int", "unsigned long"),
    "__builtin_add_overflow(b ? b : b, (long)n, vi)": ("(long)n", "long", "int"),
    "__builtin_add_overflow(l, 0, (int *)&l)": ("l", "long", "int"),
    "__builtin_add_overflow(v, 0, ((unsigned *)&v))": ("v", "int", "unsigned int"),
}
DIFFERENT_RESULTS = {
    "add": ("int", "300", "int", "0", "unsigned char"),
    "sub": ("int", "-1", "unsigned", "0", "unsigned"),
    "mul": ("unsigned", "4294967295u", "int", "1", "int"),
}
TWO_TYPES = "void g(void) { typedef int byte; }"
CLAMP = "static size_t w_clamp(size_t value)\n{{\n    unsigned char byte;\n    return __builtin_add_overflow({value}, 0, &byte) ? 9 : 1;\n}}\n"


def constant(value: int, name: str) -> str:
    magnitude = f"(((unsigned __int128){abs(value) >> 64}ull << 64) | {abs(value) % (1 << 64)}ull)"
    return f"({name})({'-' if value < 0 else ''}{magnitude})"


def fits(name: str, result: str) -> bool:
    return LIMITS[result][0] <= LIMITS[name][0] and LIMITS[name][1] <= LIMITS[result][1]


def boundary_values(name: str) -> str:
    low, high = LIMITS[name]
    return ", ".join(constant(value, name) for value in (low, low + 1, 0, 3, high // 2 + 1, high))


def exact_program(result: str) -> str:
    operands = [name for name in LIMITS if fits(name, result)]
    arrays = "".join(f"static const {name} of_{index}[] = {{{boundary_values(name)}}};\n" for index, name in enumerate(operands))
    checks = "".join(
        f"for (int i = 0; i < 6; i++) for (int j = 0; j < 6; j++) {{ {result} r; int o = __builtin_{operation}_overflow(of_{index}[i], of_{other}[j], &r);"
        " sum = sum * 31 + o * 7 + (unsigned long)r + (unsigned long)((unsigned __int128)r >> 64); }\n"
        for operation in OPERATIONS
        for index in range(len(operands))
        for other in {0, len(operands) - 1, index}
    )
    return f"{arrays}static long probe(void) {{ unsigned long sum = 0;\n{checks}return (long)(sum % 1000000007); }}\n"


def judged(tmp_path, call: str, more: str = "") -> str | ToolProblem:
    returned = f"\n    return {call};\n}}\n"
    result, _ = converted(enum_context(tmp_path), f'# 1 "{SOURCE}"{TYPES}{more}\nint f({PARAMETERS})\n{{{returned}')
    return "accepted" if isinstance(result, str) and result.endswith(returned) else result


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("result", LIMITS)
def test_cbmc_checks_operands_that_fit_the_result_as_the_build_does(tmp_path, result):
    assert cbmc_agrees(tmp_path, exact_program(result))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("operation", OPERATIONS)
def test_cbmc_misses_the_overflow_of_an_operand_that_does_not_fit(tmp_path, operation):
    first, value, second, other, result = DIFFERENT_RESULTS[operation]
    body = f"{first} a = {value}; {second} b = {other}; {result} r; return __builtin_{operation}_overflow(a, b, &r);"
    assert cbmc_disagrees(tmp_path, f"static long probe(void) {{ {body} }}\n")


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("call", EXACT_CALLS)
def test_a_call_whose_operands_fit_the_result_is_accepted(tmp_path, call):
    assert judged(tmp_path, call) == "accepted"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("call", INEXACT_CALLS)
def test_a_call_with_an_operand_outside_the_result_is_refused_at_its_line(tmp_path, call):
    problem = judged(tmp_path, call)
    operand, kind, result = INEXACT_CALLS[call]
    assert is_refused_at(problem, 6, INEXACT.format(call=call, operand=operand, type=kind, result=result)), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("flag, exact, inexact", [("-funsigned-char", "(unsigned char){0}", "s"), ("-Wall", "s", "(unsigned char){0}")])
def test_the_range_of_char_follows_the_flag(tmp_path, flag, exact, inexact):
    line = f'# 1 "{SOURCE}"\nint f(char c, signed char s) {{ return __builtin_add_overflow(c, 0, &'
    accepted, refused = (
        converted(enum_context(tmp_path, (flag,)), f"{line}{result}); }}\n")[0]
        for result in (exact, inexact)
    )
    assert isinstance(accepted, str) and isinstance(refused, ToolProblem) and "does not hold every value of `c`" in refused.summary


@pytest.mark.usefixtures("needs_clang")
def test_types_that_are_not_known_are_refused(tmp_path):
    for call, more in (("__builtin_add_overflow(m, 1u, t)", ""), ("__builtin_add_overflow(b, 1, q)", TWO_TYPES)):
        assert UNKNOWN_TYPES.format(call=call) in judged(tmp_path, call, more).summary


@pytest.mark.usefixtures("needs_clang")
def test_a_use_the_syntax_tree_does_not_show_is_refused(tmp_path):
    problem = judged(tmp_path, "({ __typeof__(__builtin_add_overflow(b, b, p)) x = 1; x; })")
    assert NOT_SHOWN.format(name="__builtin_add_overflow") in problem.summary


@pytest.mark.usefixtures("needs_clang")
def test_a_function_of_the_project_with_a_similar_name_is_accepted(tmp_path):
    assert judged(tmp_path, "my__builtin_add_overflow(v)", "int my__builtin_add_overflow(int);") == "accepted"


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_narrowing_check(tmp_path, monkeypatch):
    source = tally_source(CLAMP.format(value="(int)value"), "w_clamp(count + 256)")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert refused.outcome is Outcome.ERROR and f"{SOURCE_FILE}:5: " in refused.summary, refused.summary
    exact = tally_source(CLAMP.format(value="(unsigned char)value"), "w_clamp(count + 256)")
    assert run_cbmc(layout_project(tmp_path / "exact", source=exact)).outcome is Outcome.PASS
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_narrowing_check_of_the_harness_is_refused_too(tmp_path):
    harness = HARNESS.replace("int main(void)", f"{CLAMP.format(value='(int)value')}\nint main(void)")
    refused = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=harness))
    assert refused.outcome is Outcome.ERROR and f"{HARNESS_FILE}:" in refused.summary, refused.summary
