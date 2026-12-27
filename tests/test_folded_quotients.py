from __future__ import annotations

import random
import re
from ctypes import c_float
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE
from front_end_words_support import run_in

from leanc.rules.float_quotients import is_folded_wrongly
from leanc.toolchain.tools import find_cbmc, find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_clang")

SUFFIX = {"float": "f", "double": ""}
ROUNDS = 400


def _single(value: float) -> float:
    return c_float(value).value


def _tie_of_doubles(seed: int) -> tuple[float, float]:
    numbers = random.Random(seed)
    while True:
        divisor = numbers.randrange(2**52, 2**53) | 1
        dividend = pow(2**54, -1, divisor)
        quotient = (dividend * 2**54 - 1) // divisor
        if dividend >= 2**52 and quotient % 4 == 1:
            return float(dividend), float(divisor)


WRONG = {
    "float": [(_single(1.29), _single(0.33)), (_single(2.58), -_single(0.66)), (float.fromhex("0x1.8p-148"), float.fromhex("0x1.9d52p-95")), (-(2.0**-146), float.fromhex("0x1.13b45ap-24"))],
    "double": [_tie_of_doubles(seed) for seed in range(3)],
}
RIGHT = {"float": [(1.0, 3.0), (_single(0.1), _single(0.7)), (6.0, 2.0)], "double": [(1.0, 3.0), (0.1, 0.7), (1e300, 0.3)]}
WAYS = {
    "literals": "return {a} / {b};", "variables": "{t} a = {a}, b = {b}; return a / b;", "a constant table": "static const {t} t[2] = {{1, {b}}}; {t} r = 0; for (int n = 0; n < 2; n++) r = {a} / t[n]; return r;",
    "in place": "{t} t[2] = {{{a}, 0}}, *p = t; p[one - 1] /= {b}; return t[0];",
    "an argument": "return divided({a}, {b});", "a static initialiser": "static const {t} r = {a} / {b}; return r;",
    "a member": "struct {{ {t} a, b; }} s = {{.a = {a}}}; s.b = {b}; return s.a / s.b;", "a quotient of a quotient": "return {a} / ({b} / 1) / 1;", "a file constant": "return kept;",
    "behind a branch": "{t} a = {a}; if (one > 5) a = 7; return a / {b};", "an initialiser with a size": "static {t} r = {a} / ({b} * sizeof(char)); return r;",
    "an unknown dividend": "{t} a = {a}; if (one > 1) a = 2 * a; return a / {b};",
}
FAILED_RE = re.compile(r"^\[.*\] line \d+ case (\d+): FAILURE$", re.MULTILINE)
Case = tuple[str, str, float, float]


def _number(value: float, kind: str) -> str:
    return value.hex() + SUFFIX[kind]


def _cases(pairs: dict[str, list[tuple[float, float]]]) -> list[Case]:
    return [(way, kind, *pair) for kind, chosen in pairs.items() for pair in chosen for way in WAYS]


def _program(cases: list[Case], use: str, prologue: str) -> str:
    functions = "".join(
        f"static {kind} divided_{index}({kind} x, {kind} y) {{ return x / y; }}\nstatic const {kind} kept_{index} = {_number(a, kind)} / {_number(b, kind)};\n"
        f"static {kind} quotient_{index}(int one) {{ {WAYS[way].format(t=kind, a=_number(a, kind), b=_number(b, kind)).replace('divided', f'divided_{index}').replace('kept', f'kept_{index}')} }}\n"
        for index, (way, kind, a, b) in enumerate(cases)
    )
    calls = " ".join(use.format(index=index) for index in range(len(cases)))
    return f"{prologue}{functions}int main(void) {{ int one = first(); {calls} return 0; }}\n"


def _built_values(directory: Path, cases: list[Case]) -> list[str]:
    text = _program(cases, 'printf("%a\\n", (double)quotient_{index}(one));', "#include <stdio.h>\nstatic int first(void) { return 1; }\n")
    (directory / "native.c").write_text(text, encoding="utf-8")
    built = run_in(directory, [str(find_clang()), "-std=gnu17", "-w", "-O2", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr[-800:]
    return run_in(directory, [str(directory / "native")]).stdout.split()


def _wrong_cases(directory: Path, text: str) -> set[int]:
    (directory / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(directory, [str(find_cbmc()), "unit.i", "--unwind", "3"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:] + done.stderr[-800:]
    return set(map(int, FAILED_RE.findall(done.stdout)))


def _claims(cases: list[Case], values: list[str]) -> str:
    text = _program(cases, "claim_{index}", f'# 1 "{SOURCE}"\nunsigned nondet_uint(void);\nstatic int first(void) {{ return 1 + (int)(nondet_uint() & 2) * 0; }}\n')
    for index, value in reversed(list(enumerate(values))):
        text = text.replace(f"claim_{index}", f'__CPROVER_assert(quotient_{index}(one) == {value}, "case {index}");')
    return text


def test_every_quotient_has_the_value_of_the_build(tmp_path):
    cases = [*_cases(WRONG), *_cases(RIGHT)]
    text = _claims(cases, _built_values(tmp_path, cases))
    wrong = {index for index, (way, kind, *pair) in enumerate(cases) if tuple(pair) in WRONG[kind]}
    assert _wrong_cases(tmp_path, whole_program(checked_text(tmp_path / "project", text, ()))) == set()
    as_written = _wrong_cases(tmp_path, text)
    assert as_written <= wrong and {cases[index][0] for index in wrong - as_written} <= {"an unknown dividend"}


def test_the_rule_of_cbmc_for_two_constants_is_known(tmp_path):
    numbers = random.Random(5)
    pairs = {"float": [], "double": []}
    for _ in range(ROUNDS):
        small = numbers.choice((numbers.randrange(1, 2 ** numbers.randrange(1, 24)) * 2.0**-149, numbers.uniform(0.5, 8), numbers.randrange(1, 900) / 100))
        pairs["float"].append((_single(small), _single(numbers.choice((-1, 1)) * numbers.uniform(0.5, 1) * 2.0 ** numbers.randrange(-120, 9))))
        pairs["double"].append((numbers.randrange(1, 2 ** numbers.randrange(1, 53)) * 2.0**-1074, numbers.uniform(0.5, 1) * 2.0 ** numbers.randrange(-900, 9)))
    pairs = {kind: [*WRONG[kind], *RIGHT[kind], *chosen] for kind, chosen in pairs.items()}
    cases = [("variables", kind, *pair) for kind, chosen in pairs.items() for pair in chosen]
    values = _built_values(tmp_path, cases)
    assert not any("inf" in value for value in values)
    folded_wrongly = {index for index, (_, kind, a, b) in enumerate(cases) if is_folded_wrongly(a, b, kind)}
    assert _wrong_cases(tmp_path, _claims(cases, values)) == folded_wrongly and len(folded_wrongly) > ROUNDS // 20


def test_only_a_quotient_that_cbmc_folds_wrongly_changes_a_constant(tmp_path):
    text = f'# 1 "{SOURCE}"\nstatic const float right = 1.0f / 3, wrong = 1.29f / 0.33f; enum {{ N = (int)(7.0 / 2) }}; static double none = 0.0 / 5;\n'
    read = checked_text(tmp_path, text, ())
    assert read.text == text.replace("1.29f / 0.33f", "(0 ? 1.29f / 0.33f : 0x1.f45d160000000p+1f)")


def test_a_quotient_in_a_place_that_is_named_once_is_right_too(tmp_path):
    steps = "float t[2] = {1.29f, 2.58f}, *p = t; *p++ /= 2.64f; *p++ /= 5.28f; double d[1] = {0.3}; int n = 0; d[n++] /= 0.7;"
    text = (
        f'# 1 "{SOURCE}"\nint main(void) {{ {steps} __CPROVER_assert(p == t + 2 && t[0] == 0x1.f45d16p-2f && t[1] == t[0], "case 0"); '
        f'__CPROVER_assert(n == 1 && d[0] == {(0.3 / 0.7).hex()}, "case 1"); return 0; }}\n'
    )
    assert _wrong_cases(tmp_path, whole_program(checked_text(tmp_path / "project", text, ()))) == set()
    assert _wrong_cases(tmp_path, text) == {0}
