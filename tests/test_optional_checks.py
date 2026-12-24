from __future__ import annotations

import pytest
from cbmc_words_support import run_tool

from leanc.repair.code_rules import OPTIONAL_CHECK_ADVICE
from leanc.rules.optional_checks import WAYS_TO_KEEP_AN_INTENDED_RESULT
from leanc.toolchain.tools import find_cbmc

CHECK_FLAGS = ("--conversion-check", "--unsigned-overflow-check", "--signed-overflow-check")
VERIFIED, FAILED = 0, 10
PROGRAM = """#include <stdint.h>
enum level {{ LOW, HIGH }};
{type} nondet_x(void);
uint32_t nondet_uint32(void);
int main(void)
{{
    {type} x = nondet_x();
    uint32_t a = nondet_uint32(), b = nondet_uint32(), n = nondet_uint32() % 3;
    enum level low = LOW, high = HIGH;
    {statement}
    return (int)(x == 0) + (a == b) + (n == 0) + (low == high);
}}
"""
UNSIGNED_CAST = "(uint8_t)(x & 0xff)"
SIGNED_CAST = "(int8_t)((int)((x & 0xff) ^ 0x80) - 0x80)"
WIDER_SUM = "(uint32_t)(((uint64_t)a + b) & 0xffffffff)"
WIDER_DIFFERENCE = "(uint32_t)(((int64_t)a - b) & 0xffffffff)"
EXAMPLES = {"conversion": [UNSIGNED_CAST, SIGNED_CAST], "unsigned-overflow": [WIDER_SUM, WIDER_DIFFERENCE]}


def _cbmc_exit_code(tmp_path, statement: str, x_type: str = "int") -> int:
    (tmp_path / "p.c").write_text(PROGRAM.format(type=x_type, statement=statement), encoding="utf-8")
    return run_tool([find_cbmc(), "p.c", *CHECK_FLAGS, "--unwind", "4", "--unwinding-assertions"], tmp_path).returncode


@pytest.mark.parametrize("check", EXAMPLES)
def test_the_examples_of_the_advice_are_the_measured_ones(check):
    advice = WAYS_TO_KEEP_AN_INTENDED_RESULT[check]
    assert all(example in advice for example in EXAMPLES[check]) and advice.count("for example") == len(EXAMPLES[check])
    assert advice in OPTIONAL_CHECK_ADVICE[check]


@pytest.mark.parametrize("x_type", ["int", "unsigned", "int64_t", "uint64_t"])
def test_the_advised_casts_pass_the_conversion_check_and_keep_the_low_byte(needs_cbmc, tmp_path, x_type):
    kept = f"__CPROVER_assert(({SIGNED_CAST} & 0xff) == {UNSIGNED_CAST}, \"same byte\");"
    assert _cbmc_exit_code(tmp_path, kept, x_type) == VERIFIED


@pytest.mark.parametrize(
    "statement",
    [
        f"uint32_t r = {WIDER_SUM}; (void)r;",
        f"uint32_t r = {WIDER_DIFFERENCE}; (void)r;",
        "int r = (int)low - (int)high; (void)r;",
        "while (n > 0) { n--; }",
    ],
)
def test_the_other_advice_passes_the_optional_checks(needs_cbmc, tmp_path, statement):
    assert _cbmc_exit_code(tmp_path, statement) == VERIFIED


@pytest.mark.parametrize(
    "statement",
    [
        "uint8_t r = (uint8_t)x; (void)r;",
        "int8_t r = (int8_t)(x & 0xff); (void)r;",
        "uint32_t r = a + b; (void)r;",
        "uint64_t r = (uint64_t)a - b; (void)r;",
        "while (n--) { }",
    ],
)
def test_the_form_the_advice_replaces_fails_the_optional_checks(needs_cbmc, tmp_path, statement):
    assert _cbmc_exit_code(tmp_path, statement) == FAILED
