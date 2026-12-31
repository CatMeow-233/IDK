from __future__ import annotations

import pytest

from leanc.rules.misread_annotations import (
    DOUBLY_ROUNDED_LITERAL,
    DROPPED_BEHAVIOR,
    GUARDED_LOOP_ASSIGNS,
    LONG_AS_A_FLOAT,
    OBJECT_POINTER_RANGE,
    ONE_SIDED_RANGE,
    SIGN_OF_ZERO,
    SUBSET,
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
    "a behavior that promises a NaN": (" behavior bad: assumes x < 0; ensures \\result == -1; ensures \\is_NaN(*out); ",
                                       " behavior bad: assumes x < 0; ensures \\result == -1; ", DROPPED_BEHAVIOR),
    "a behavior that promises no finite number": (" behavior bad: assumes c; ensures sign: !(\\is_finite(\\result)) && c; ",
                                                  " behavior bad: assumes c; ", DROPPED_BEHAVIOR),
    "a later behavior that promises an infinity": (" behavior a: ensures c; behavior b: check ensures \\is_infinite(\\result); ",
                                                   " behavior a: ensures c; behavior b: check ", DROPPED_BEHAVIOR),
    "a range without an end": (" requires \\separated(p + 3 + (0 ..), q); ", " requires \\separated(p + 3 + (0", ONE_SIDED_RANGE),
    "a range without an end behind a digit": (" requires \\separated(&p[3..], q); ", " requires \\separated(&p[3", ONE_SIDED_RANGE),
    "a range without a start": (" assigns p[ .. n]; ", " assigns p", ONE_SIDED_RANGE),
    "a subset": (" requires \\subset(p, a + (0 .. 3)); ", " requires ", SUBSET),
    "an object pointer of a range": (" ensures \\object_pointer(\\result + (0 .. 100)); ", " ensures ", OBJECT_POINTER_RANGE),
}
READ_AS_WRITTEN = {
    "a NaN in every case": " ensures x < 0 ==> \\is_NaN(\\result); behavior a: assumes \\is_NaN(x); ensures \\result == 0; ",
    "a finite result of a behavior": " behavior a: assumes x > 0; ensures \\is_finite(\\result) && \\result != 0; ",
    "ranges with two bounds and with none": " requires \\valid(p + (0..n - 1)) && \\separated(p + (..), q + ( .. )); assigns p[0 .. 1][ 0 .. (n) ]; ",
    "an object pointer": " ensures \\object_pointer(\\result); requires \\valid(p + (0 .. 1)); ",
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
    assert misread_annotations(contents) == [(len(before), problem)]


@pytest.mark.parametrize("contents", READ_AS_WRITTEN.values(), ids=READ_AS_WRITTEN)
def test_a_clause_that_wp_reads_as_written_is_not_reported(contents):
    assert misread_annotations(contents) == []
