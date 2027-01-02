from __future__ import annotations

import pytest

from leanc.rules.misread_annotations import (
    DOUBLY_ROUNDED_LITERAL,
    GUARDED_LOOP_ASSIGNS,
    LONG_AS_A_FLOAT,
    SIGN_OF_ZERO,
    XOR_WITH_A_CONSTANT,
    misread_annotations,
)

MISREAD = {
    "a frame of one behavior": (" for one: loop assigns i; ", " for one: ", GUARDED_LOOP_ASSIGNS),
    "a clause behind the one with the guard": (
        " loop invariant 0 <= i; for one, two: loop invariant i < 3; loop assigns i; loop variant i; ",
        " loop invariant 0 <= i; for one, two: loop invariant i < 3; ",
        GUARDED_LOOP_ASSIGNS,
    ),
    "a frame of one behavior behind a frame for all": (" loop assigns i, *p; for one: loop assigns i; ", " loop assigns i, *p; for one: ",
                                                       GUARDED_LOOP_ASSIGNS),
    "the sign of a result": (" ensures \\sign(\\result) == \\Positive; ", " ensures ", SIGN_OF_ZERO),
    "an exclusive or with true": (" ensures \\true ^^ (a == 1); ", " ensures \\true ", XOR_WITH_A_CONSTANT),
    "an exclusive or with a negated false": (" ensures !\\false ^^ (a == 1); ", " ensures !\\false ", XOR_WITH_A_CONSTANT),
    "a hexadecimal number with too many digits": (" ensures \\result == 0x1.00000100000001p+0f; ", " ensures \\result == ",
                                                  DOUBLY_ROUNDED_LITERAL.format("0x1.00000100000001p+0f")),
    "a long that becomes a float": (" ensures \\result == (float)0x4000004000000001; ", " ensures \\result == (float)", LONG_AS_A_FLOAT),
    "a long that becomes a float in another clause": (" requires n == 4611686293305294849L; ensures \\result == (float)n; ", " requires n == ",
                                                      LONG_AS_A_FLOAT),
    "a long that is rounded to a float": (" ensures \\result == \\round_float(\\NearestEven, 9007199254740993); ",
                                          " ensures \\result == \\round_float(\\NearestEven, ", LONG_AS_A_FLOAT),
}
RULE_IDS = {
    GUARDED_LOOP_ASSIGNS: "guarded-loop-assigns",
    SIGN_OF_ZERO: "sign-of-zero",
    XOR_WITH_A_CONSTANT: "xor-with-a-constant",
    LONG_AS_A_FLOAT: "long-to-float",
    DOUBLY_ROUNDED_LITERAL.partition("{}")[0]: "doubly-rounded-literal",
}
READ_AS_WRITTEN = {
    "a frame for every behavior": " loop assigns i; for one: loop invariant i < 3; loop variant 3 - i; ",
    "clauses of a behavior": " for one: loop invariant i < 3; for one: assert i == 1; ",
    "a contract with behaviors": " assigns *p; behavior one: assumes c; assigns *p; ensures \\result == 1; ",
    "true beside other operators": " ensures \\true && (a ^ b) == 0; ensures p ^^ q; ",
    "numbers that a float and a double hold": " ensures \\result == (float)9007199254740992 || \\result == 0x1.8p1f || \\result == (float)n; ",
    "a long without a float": " requires n <= 9223372036854775807; ",
    "names": " ensures sign(\\result) == 1; ",
    "a comment": " // for one: loop assigns i;\n loop assigns i, *p; ",
}


@pytest.mark.parametrize(("contents", "before", "problem"), MISREAD.values(), ids=MISREAD)
def test_a_clause_that_wp_reads_differently_is_reported_at_its_place(contents, before, problem):
    assert misread_annotations(contents) == [(len(before), problem, RULE_IDS[problem.partition("0x1.")[0]])]


@pytest.mark.parametrize("contents", READ_AS_WRITTEN.values(), ids=READ_AS_WRITTEN)
def test_a_clause_that_wp_reads_as_written_is_not_reported(contents):
    assert misread_annotations(contents) == []
